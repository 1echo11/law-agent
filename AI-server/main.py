"""FastAPI 应用入口，定义所有对外 API 路由。"""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse


from app.agent import stream_agent_chat_events
from app.agent.schemas import AgentChatRequest
from app.chat.service import stream_chat_events
from app.chat.schemas import ChatRequest
from app.config import settings
from app.knowledge_base.ingestion_service import process_knowledge_ingestion_job
from app.knowledge_base.schemas import IngestionJob

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# 抑制第三方库冗余日志
for _lib in ("httpx", "langchain", "langchain_openai", "sentence_transformers", "jieba",
             "chromadb", "opentelemetry", "urllib3"):
    logging.getLogger(_lib).setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────
# Lifespan（启动/关闭钩子）
# ─────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理：启动时初始化资源，关闭时清理。"""

    logger.info("=" * 50)
    logger.info("AI Server 启动中...")
    logger.info("  模型: %s", settings.chat_model)
    logger.info("  Embedding: %s", settings.embedding_provider)
    logger.info("  Query Rewriting: %s (strategy=%s)", settings.query_rewrite_enabled, settings.query_rewrite_strategy)
    logger.info("  Chroma 持久化目录: %s", settings.chroma_persist_directory)
    logger.info("=" * 50)

    # 提前初始化 embedding 模型，避免第一个请求时才冷加载
    _warmup_embedding()

    yield

    logger.info("AI Server 关闭中...")


def _warmup_embedding() -> None:
    """在服务启动时预热 embedding 模型。"""

    try:
        from app.knowledge_base.embedding_model import create_embedding_model
        model = create_embedding_model()
        # 简单 warm-up
        model.embed_query("warm-up test")
        logger.info("Embedding 模型预热完成")
    except Exception as e:
        logger.warning("Embedding 模型预热失败（不影响服务启动）: %s", e)


# ─────────────────────────────────────────────────────────────────
# FastAPI App
# ─────────────────────────────────────────────────────────────────

app = FastAPI(
    title="AI RAG Server",
    description="法律知识库 RAG 聊天服务，支持 Advanced RAG（Query Rewriting）",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────────
# 健康检查
# ─────────────────────────────────────────────────────────────────

@app.get("/health")
async def health_check() -> dict:
    """服务健康检查接口。"""
    return {
        "status": "ok",
        "model": settings.chat_model,
        "embedding": settings.embedding_provider,
        "query_rewrite_enabled": settings.query_rewrite_enabled,
        "query_rewrite_strategy": settings.query_rewrite_strategy,
    }


# ─────────────────────────────────────────────────────────────────
# 知识库入库
# ─────────────────────────────────────────────────────────────────

@app.post("/ingestion/jobs")
async def create_ingestion_job(job: IngestionJob, background: BackgroundTasks) -> dict:
    """接收知识库文件入库任务，后台异步执行。

    Node 服务调用此接口提交文件入库请求，AI-server 后台完成解析、切块、
    向量化后回调 Node 侧更新状态。
    """

    if not Path(job.absoluteFilePath).exists():
        raise HTTPException(status_code=400, detail=f"文件不存在: {job.absoluteFilePath}")

    # 启动后台任务
    task_id_for_bg = f"ingest-{uuid.uuid4().hex[:8]}"
    background.add_task(_run_ingestion, job)

    logger.info(
        "接收入库任务 | task_id=%s | file_id=%s | file_name=%s",
        job.taskId,
        job.fileId,
        job.fileName,
    )

    return {
        "taskId": job.taskId,
        "status": "queued",
        "message": "入库任务已加入队列，后台处理中",
    }


async def _run_ingestion(job: IngestionJob) -> None:
    """后台执行入库任务的包装函数。"""

    try:
        await process_knowledge_ingestion_job(job)
    except Exception as e:
        logger.error("后台入库任务失败 | task_id=%s | error=%s", job.taskId, e)


# ─────────────────────────────────────────────────────────────────
# 删除向量
# ─────────────────────────────────────────────────────────────────

@app.delete("/vectors/files/{file_id}")
async def delete_file_vectors(file_id: str) -> dict:
    """删除指定文件在向量库中的所有 chunk。"""

    try:
        from app.knowledge_base.vector_store import get_vector_store
        store = get_vector_store()
        store.delete_file_chunks(file_id)
        logger.info("删除向量 | file_id=%s", file_id)
        return {"file_id": file_id, "status": "deleted"}
    except Exception as e:
        logger.error("删除向量失败 | file_id=%s | error=%s", file_id, e)
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────────────────────────
# 知识库搜索
# ─────────────────────────────────────────────────────────────────

@app.get("/search")
async def search_knowledge_base(
    q: str,
    limit: int = 10,
    user_id: str | None = None,
) -> dict:
    """知识库搜索接口，被 Node 后端调用。

    直接返回检索结果（不经过 LLM），用于前端搜索法条。
    """

    if not q.strip():
        raise HTTPException(status_code=400, detail="q 参数不能为空")

    try:
        from app.chat.hybrid_search import hybrid_search
        from app.chat.retriever import _documents_to_sources

        raw_matches = hybrid_search(query=q, doc_type="law", score_threshold=0.0)
        sources = _documents_to_sources(raw_matches[:limit])

        logger.info(
            "知识库搜索 | q='%s' | user_id=%s | results=%d",
            q[:60],
            user_id,
            len(sources),
        )

        return {"results": [s.model_dump() for s in sources]}
    except Exception as e:
        logger.error("搜索失败 | q='%s' | error=%s", q[:60], e)
        raise HTTPException(status_code=500, detail=str(e))


# ─────────────────────────────────────────────────────────────────
# 流式聊天
# ─────────────────────────────────────────────────────────────────

@app.post("/chat/stream")
async def chat_stream(request: ChatRequest) -> StreamingResponse:
    """流式 RAG 聊天接口。

    流程：
    1. [可选] Query Rewriting：用 HyDE / Decompose 改写原始问题
    2. ChromaDB 检索：基于改写后 query 检索相关文档
    3. LLM 生成：基于检索结果流式生成回答

    返回 SSE 事件流，包含：
    - message.started：开始
    - message.delta：增量文本
    - message.sources：检索来源
    - message.completed / message.failed：结束
    """

    if not request.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    logger.info("收到聊天请求 | user_id=%s | query_rewrite=%s", request.userId, settings.query_rewrite_enabled)

    return StreamingResponse(
        stream_chat_events(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ─────────────────────────────────────────────────────────────────
# Agent 模式流式聊天
# ─────────────────────────────────────────────────────────────────


@app.post("/agent/chat/stream")
async def agent_chat_stream(request: AgentChatRequest) -> StreamingResponse:
    """Agent 模式流式聊天接口（基于 LangChain Plan-and-Execute Agent）。

    与 /chat/stream 的区别：
    - 原有接口：检索 → 生成（固定流程）
    - Agent 接口：Thought → Action → Observation 循环 → 生成（动态决策）

    Agent 会自主决定：
    - 先查法律库还是先查合同？
    - 查一次够不够，要不要多次检索？
    - 什么时候生成最终答案？

    适用于需要多步推理、复杂检索策略的法律问答场景。

    返回 SSE 事件流，包含：
    - agent.thought：Agent 思考过程
    - agent.action：调用的工具
    - agent.observation：工具返回结果
    - agent.answer.started / delta / completed：最终答案流式输出
    - agent.sources：检索来源
    """

    if not request.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    logger.info(
        "[Agent Route] 收到请求 | user_id=%s | query='%s'",
        request.userId,
        request.query[:80],
    )

    return StreamingResponse(
        stream_agent_chat_events(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ─────────────────────────────────────────────────────────────────
# 直接启动（开发用）
# ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="info",
    )
