"""检索结果缓存模块：两级缓存（L1 内存 LRU + L2 Redis）。

缓存粒度为 (query, user_id, doc_type, file_id, strategy) 五元组，
命中后直接跳过 embedding + 混合检索 + 重排序全链路。

命中示意：
  查询请求
       │
       ▼
  L1（内存 LRU）  ──命中──► 直接返回检索结果
       │ 未命中
       ▼
  L2（Redis）     ──命中──► 写入 L1，返回结果
       │ 未命中
       ▼
  全链路检索 ──结果写入 L1 + L2──► 返回

可通过 .env 配置：
- RETRIEVAL_CACHE_ENABLED:     默认开启
- RETRIEVAL_CACHE_TTL_SECONDS: 缓存有效期，默认 300s
- REDIS_URL:                   可选，不填则只用 L1 内存缓存
- RETRIEVAL_CACHE_L1_MAX_SIZE: L1 最大条目，默认 500
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import OrderedDict
from threading import Lock
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# L1 缓存：线程安全 LRU（内存）
# ─────────────────────────────────────────────────────────────────


class _L1Cache:
    """线程安全的固定容量 LRU 内存缓存。"""

    def __init__(self, max_size: int = 500) -> None:
        self._max_size = max_size
        self._cache: OrderedDict[str, Any] = OrderedDict()
        self._lock = Lock()

    def get(self, key: str) -> Any | None:
        with self._lock:
            if key not in self._cache:
                return None
            self._cache.move_to_end(key)
            return self._cache[key]

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            else:
                if len(self._cache) >= self._max_size:
                    self._cache.popitem(last=False)
                self._cache[key] = value

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


# ─────────────────────────────────────────────────────────────────
# L2 缓存：Redis（可选）
# ─────────────────────────────────────────────────────────────────


class _RedisCache:
    """轻量 Redis 缓存封装，连接失败时静默降级。"""

    def __init__(self, url: str, ttl_seconds: int) -> None:
        self._url = url
        self._ttl = ttl_seconds
        self._client: Any | None = None

    def _ensure_client(self) -> Any | None:
        if self._client is not None:
            return self._client
        try:
            import redis
            self._client = redis.Redis.from_url(self._url, decode_responses=True, socket_connect_timeout=2)
            self._client.ping()
            logger.info("Redis L2 cache connected: %s", self._url)
            return self._client
        except Exception as e:
            logger.warning("Redis 连接失败，L2 缓存不可用: %s", e)
            self._client = None
            return None

    def get(self, key: str) -> Any | None:
        client = self._ensure_client()
        if client is None:
            return None
        try:
            raw = client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception as e:
            logger.warning("Redis GET 失败: %s", e)
            return None

    def set(self, key: str, value: Any) -> None:
        client = self._ensure_client()
        if client is None:
            return
        try:
            client.setex(key, self._ttl, json.dumps(value, ensure_ascii=False))
        except Exception as e:
            logger.warning("Redis SET 失败: %s", e)


# ─────────────────────────────────────────────────────────────────
# 缓存键生成
# ─────────────────────────────────────────────────────────────────


def _make_cache_key(
    query: str,
    user_id: str,
    doc_type: str | None,
    file_id: str | None,
    strategy: str,
) -> str:
    """生成缓存键：对 query 做 SHA256，防止超长 key 和特殊字符问题。"""

    payload = json.dumps(
        {
            "q": query,
            "uid": user_id,
            "dt": doc_type,
            "fid": file_id,
            "s": strategy,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return "rag_cache:" + hashlib.sha256(payload.encode()).hexdigest()[:32]


# ─────────────────────────────────────────────────────────────────
# 两级缓存管理器
# ─────────────────────────────────────────────────────────────────


class RetrievalCache:
    """检索结果缓存，按 (query × user × doc_type) 缓存整条检索链路。"""

    def __init__(self) -> None:
        self._enabled = settings.retrieval_cache_enabled
        self._l1 = _L1Cache(max_size=settings.retrieval_cache_l1_max_size)
        self._l2: _RedisCache | None = None

        if settings.redis_url:
            self._l2 = _RedisCache(
                url=settings.redis_url,
                ttl_seconds=settings.retrieval_cache_ttl_seconds,
            )

        if self._enabled:
            logger.info(
                "RetrievalCache initialized | L1 size=%d, TTL=%ds, L2=%s",
                settings.retrieval_cache_l1_max_size,
                settings.retrieval_cache_ttl_seconds,
                "Redis@" + settings.redis_url if settings.redis_url else "disabled",
            )

    def get(
        self,
        query: str,
        user_id: str,
        doc_type: str | None,
        file_id: str | None,
        strategy: str,
    ) -> list[dict] | None:
        """尝试从缓存读取检索结果。返回 None 表示未命中。"""
        if not self._enabled:
            return None

        key = _make_cache_key(query, user_id, doc_type, file_id, strategy)

        # L1 优先
        result = self._l1.get(key)
        if result is not None:
            logger.debug("RetrievalCache hit (L1) | key=%s", key)
            return result

        # L2 其次
        if self._l2 is not None:
            result = self._l2.get(key)
            if result is not None:
                logger.debug("RetrievalCache hit (L2→L1) | key=%s", key)
                self._l1.set(key, result)
                return result

        return None

    def set(
        self,
        query: str,
        user_id: str,
        doc_type: str | None,
        file_id: str | None,
        strategy: str,
        value: list[dict],
    ) -> None:
        """写入缓存（L1 + L2）。"""
        if not self._enabled or not value:
            return

        key = _make_cache_key(query, user_id, doc_type, file_id, strategy)
        self._l1.set(key, value)
        if self._l2 is not None:
            self._l2.set(key, value)
        logger.debug("RetrievalCache written | key=%s", key)

    def clear(self) -> None:
        """清空 L1（Redis L2 由外部管理）。"""
        self._l1.clear()


# ─────────────────────────────────────────────────────────────────
# 全局单例
# ─────────────────────────────────────────────────────────────────

_cache_instance: RetrievalCache | None = None


def get_retrieval_cache() -> RetrievalCache:
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = RetrievalCache()
    return _cache_instance
