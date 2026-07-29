# AI-server

AI-server 是本仓库中的 Python AI 服务，负责两类核心能力：

- 知识库文件入库、切块、向量化、写入 Chroma
- 基于知识库检索结果的流式聊天生成

当前实现基于 FastAPI，对外提供摄取任务接口、向量删除接口和聊天流式接口，作为 Node backend 的 AI 执行层。

## 技术栈

- FastAPI
- LangChain + LangChain-Chroma
- Chroma（向量数据库，持久化到本地）
- Zhipu Embeddings / 本地 Embedding 模型
- OpenAI 兼容聊天模型接口（支持阿里百炼等）
- rank_bm25 + jieba（中文 BM25 关键词检索）
- BAAI/bge-reranker-v2-m3（Cross-Encoder 重排序）
- Redis（可选，L2 检索缓存）

## 目录结构

```text
AI-server/
├─ main.py
├─ requirements.txt
├─ .env.example
├─ ai_chroma/          ← Chroma 持久化目录（gitignore）
├─ .bm25_cache/        ← BM25 pickle 索引缓存（gitignore）
└─ app/
   ├─ config.py
   ├─ chat/
   │  ├─ llm.py
   │  ├─ prompts.py
   │  ├─ retriever.py
   │  ├─ schemas.py
   │  ├─ service.py
   │  ├─ hybrid_search.py     ← 混合检索 + BM25 持久化
   │  ├─ retrieval_cache.py   ← 两级检索缓存
   │  ├─ query_rewriter.py    ← Query Rewriting（HyDE / Decompose / Step-back）
   │  └─ self_rag.py          ← Self-RAG 生成质量控制
   └─ knowledge_base/
      ├─ document_loader.py
      ├─ embedding_model.py
      ├─ ingestion_callback_client.py
      ├─ ingestion_service.py
      ├─ schemas.py
      └─ vector_store.py
```

## 主要接口

- `GET /health`: 健康检查
- `POST /ingestion/jobs`: 接收 Node 服务提交的入库任务
- `DELETE /vectors/files/{file_id}`: 删除某个文件在向量库中的所有 chunk
- `POST /chat/stream`: 执行一次基于知识库的流式聊天

## 文档切块策略

入库时自动检测文档类型，选用对应切分器。

### 法律文档（自动识别）

通过正则检测"第X条"出现频率自动识别法律文档，使用法律专用切分器：

- **层级结构解析**：提取 章 > 条 > 款 > 项 四级结构，元数据携带 `chapter`、`section`、`article_number`、`items`（款列表）
- **语义合并**：条文按款/段为最小单元，短条贪心合并至 ~chunk_size，长条内部拆分后再合并
- **元数据丰富**：检索时可直接过滤特定章节/条款，召回更精准

### 普通文档（合同、报告、说明书等）

使用结构化切分器：

- **标题边界优先**：Markdown 标题（`#`）、数字多级编号（`1.2.3`）、全大写独立行识别为章节标题，作为语义分割边界
- **段落/句子递归切块**：优先按段落切分；段落过碎时回退到句子级切分，再贪心合并至 ~chunk_size
- **元数据携带**：每个 chunk 携带 `section_title`，便于来源标注和调试

### chunk 参数

| 变量 | 默认值 | 说明 |
|---|---|---|
| `INGEST_CHUNK_SIZE` | `800` | 每块最大字符数 |
| `INGEST_CHUNK_OVERLAP` | `120` | 相邻块重叠字符数 |

## 检索与生成技术

### 混合检索 + 重排序（Advanced RAG）

检索链路分四层：

1. **向量检索（Dense）**：Embedding 模型将 query 转为向量，在 Chroma 中做近似最近邻（ANN）检索。适合语义相近但措辞不同的问题。
2. **BM25 关键词检索（Sparse）**：基于词频的稀疏检索，对精确法律条款名、条文编号匹配效果极佳。使用 jieba 中文分词 + rank_bm25 算法。
3. **RRF 融合**：将向量检索和 BM25 的排名结果用 Reciprocal Rank Fusion 合并，不依赖分数归一化，生成 Top-20 候选集。
4. **Cross-Encoder 重排序**：用 BAAI/bge-reranker-v2-m3 将 query 与候选 doc 配对输入 Cross-Encoder，直接预测相关性分数，输出最终 Top-5。

```
用户问题
   │
   ├─► Embedding ──► Chroma ANN ──► 向量 Top-20
   │                                      │
   ├─► jieba 分词 ──► BM25 ──────────────► BM25 Top-20
   │                                      │
   └────────────► RRF 融合 ◄──────────────┘
                    │
                    ▼
            Cross-Encoder 重排
                    │
                    ▼
              最终 Top-5 返回
```

**配置项（环境变量）：**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `HYBRID_SEARCH_ENABLED` | `true` | 开启混合检索 |
| `HYBRID_BM25_ENABLED` | `true` | 开启 BM25 分支 |
| `HYBRID_DENSE_TOP_K` | `20` | 向量检索候选数 |
| `HYBRID_BM25_TOP_K` | `20` | BM25 候选数 |
| `HYBRID_RRF_TOP_K` | `20` | RRF 融合后候选数 |
| `RERANK_ENABLED` | `true` | 开启 Cross-Encoder 重排 |
| `RERANK_MODEL` | `BAAI/bge-reranker-v2-m3` | 重排模型 |
| `RERANK_TOP_N` | `5` | 最终返回数 |

### BM25 持久化索引（解决冷启动）

BM25 索引以 pickle 文件持久化到 `.bm25_cache/bm25_index.pkl`（与 Chroma 持久化目录同级）：

- **服务启动**：若 pickle 存在，直接 `pickle.load()` 加载，跳过全量分词建索引（冷启动秒级响应）
- **首次启动或 pickle 不存在**：从 Chroma 加载全量 chunks，分词建索引，完成后自动保存 pickle
- **入库后**：入库成功时删除 pickle，下次请求触发 lazy rebuild 并重新持久化
- **脏检测**：通过对比 Chroma chunk 总数判断索引是否过期，自动触发 rebuild

### Query Rewriting（查询改写）

在向量检索前对用户问题进行改写，增强检索质量。开启后由聊天模型生成改写后的 query，再执行混合检索。

支持三种策略：

| 策略 | 说明 |
|---|---|
| `hyde`（默认） | HyDE 范式：用 LLM 生成一个假设性回答，再用该回答去检索 |
| `decompose` | 将复杂问题拆解为多个子问题，分别检索后合并 |
| `step_back` | 先抽象为高层次原则性问题检索，再结合原问题结果 |

**配置项：**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `QUERY_REWRITE_ENABLED` | `true` | 开启查询改写 |
| `QUERY_REWRITE_STRATEGY` | `hyde` | 改写策略 |

### Self-RAG（生成层质量控制）

在 LLM 生成答案后，额外调用 LLM 判断每个 chunk 是否相关、是否 hallucinating，必要时要求 LLM 重新生成。可配置最大重生成次数。

**配置项：**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `SELF_RAG_ENABLED` | `true` | 开启 Self-RAG |
| `SELF_RAG_MAX_REGEN` | `2` | 最大重生成次数 |
| `SELF_RAG_TEMPERATURE` | `0.3` | 重生成采样温度 |

### 检索结果两级缓存

命中缓存时直接跳过 embedding + 混合检索 + 重排序全链路：

- **L1（内存 LRU）**：固定容量线程安全缓存，默认最多 500 条
- **L2（Redis，可选）**：跨进程共享，需配置 `REDIS_URL`，默认 TTL 300 秒
- 缓存键包含 query、user_id、doc_type、file_id、rewrite 策略，防止策略切换后缓存污染

**配置项：**

| 变量 | 默认值 | 说明 |
|---|---|---|
| `RETRIEVAL_CACHE_ENABLED` | `true` | 开启检索缓存 |
| `RETRIEVAL_CACHE_TTL_SECONDS` | `300` | 缓存有效期（秒） |
| `RETRIEVAL_CACHE_L1_MAX_SIZE` | `500` | L1 最大条目数 |
| `REDIS_URL` |（空） | Redis 连接地址，不填则只用 L1 |

## 环境变量

建议从 `.env.example` 复制一份到 `.env` 后再填写。不是所有配置都必须填写，按功能分组如下。

- 必填，知识库入库功能需要：`ZHIPUAI_API_KEY`
- 必填，聊天功能需要：`OPENAI_API_KEY`
- 建议显式填写，聊天功能通常需要：`OPENAI_CHAT_MODEL`
- 可选，有默认值：`NODE_BASE_URL`、`CHROMA_PERSIST_DIRECTORY`、`CHROMA_COLLECTION_NAME`、`INGEST_CHUNK_SIZE`、`INGEST_CHUNK_OVERLAP`、`EMBEDDING_BATCH_SIZE`、`NODE_CALLBACK_TIMEOUT_SECONDS`、`CHAT_RETRIEVAL_TOP_K`、`CHAT_RETRIEVAL_SCORE_THRESHOLD`、`CHAT_CONTEXT_MESSAGE_LIMIT`、`HOST`、`PORT`
- 可选，按部署情况填写：`AI_SERVICE_SHARED_SECRET`、`OPENAI_BASE_URL`

如果你只验证知识库入库，不跑聊天，可以先不填 `OPENAI_API_KEY`。

如果你只验证聊天，不跑新的向量入库，可以先不填 `ZHIPUAI_API_KEY`。

`CHAT_RETRIEVAL_TOP_K` 控制最多返回多少个候选 chunk；`CHAT_RETRIEVAL_SCORE_THRESHOLD` 控制最低相关性阈值，范围是 `0` 到 `1`，越高越严格。若问题与知识库无关，命中结果可能少于 `top_k`，甚至为 `0`。

## 安装依赖

```powershell
cd AI-server
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## 启动服务

```powershell
cd AI-server
.\.venv\Scripts\Activate.ps1
python main.py
```

服务默认地址：`http://127.0.0.1:8000`

`main.py` 会读取 `.env` 中的 `HOST` 和 `PORT`；未配置时默认使用 `127.0.0.1:8000`。

## 运行流程

### 知识库入库

1. backend-server 接收上传文件并写入文件元数据
2. backend-server 调用 `POST /ingestion/jobs`
3. AI-server 后台解析文件并切块
4. 生成向量并写入 Chroma
5. 回调 backend-server 更新任务状态与 chunk 元数据

### 聊天问答

1. client 调用 backend-server 的聊天接口
2. backend-server 转发请求到 AI-server 的聊天流接口
3. AI-server 检索知识库相关内容
4. 组装 prompt 并调用聊天模型流式生成
5. 以 SSE 事件形式返回增量内容与引用来源

## 注意事项

- 当前知识库默认支持 `pdf`、`docx`、`txt`
- `langchain-openai` 负责调用 OpenAI 兼容聊天模型，所以 `OPENAI_BASE_URL` 可接入阿里百炼等兼容接口
- 本地开发默认使用持久化 Chroma，目录位于 `AI-server/ai_chroma`
- BM25 索引缓存位于 `AI-server/.bm25_cache/bm25_index.pkl`，是惰性持久化，首次入库后自动生成；若 Chroma 数据有变动会自动 rebuild
- 若配置了 `AI_SERVICE_SHARED_SECRET`，Node 侧回调和调用都必须携带相同密钥
- `QUERY_REWRITE_STRATEGY` 切换后检索缓存会自动失效（按策略维度隔离 key），但建议入库新文件后清理 L1 内存缓存以确保 BM25 索引同步
