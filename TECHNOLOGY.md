# law-agent 技术栈文档

## 项目概述

**law-agent** 是一个基于检索增强生成（RAG）的法律 AI 助手应用，包含三个独立服务：

| 服务 | 语言 | 路径 | 职责 |
|------|------|------|------|
| AI-server | Python | `AI-server/` | AI 推理、RAG 流水线、向量化 |
| backend-server | Node.js | `backend-server/` | REST API、数据库、文件处理、认证 |
| client | React | `client/` | 单页应用（SPA）前端 |

---

## 1. AI-server — Python 后端 AI 服务

### 1.1 Web 框架

| 技术 | 版本 | 用途 |
|------|------|------|
| **FastAPI** | 0.116.x | ASGI Web 框架，提供 REST API 端点 |
| **Uvicorn** | 0.35.x | ASGI 服务器（带 standard 组件） |

### 1.2 LLM / AI

| 技术 | 版本 | 用途 |
|------|------|------|
| **LangChain** | >=0.3.0 | Agent 框架，聊天流水线，工具编排 |
| **langchain-community** | >=0.3.0 | LangChain 第三方集成 |
| **langchain-core** | >=0.3.0 | 核心抽象（Callbacks、Messages、Documents） |
| **langchain-openai** | >=1.0.0 | OpenAI ChatModel 封装 |
| **langchain-text-splitters** | >=1.0.0 | 文档分块工具 |
| **openai** | >=1.109.1 | OpenAI API 直连客户端 |
| **zhipuai** | 2.1.5.20250825 | 智谱 AI（GLM）集成 |

### 1.3 向量数据库与 Embedding

| 技术 | 版本 | 用途 |
|------|------|------|
| **ChromaDB** | >=0.4.0 | 向量数据库，存储与检索 Embedding |
| **langchain-chroma** | >=0.2.0 | LangChain × ChromaDB 集成 |
| **sentence-transformers** | >=3.0.0 | 本地 Embedding 模型（BGE / text2vec 等） |

### 1.4 检索（RAG）

| 技术 | 版本 | 用途 |
|------|------|------|
| **rank-bm25** | >=0.2.0 | BM25 关键词稀疏检索 |
| **jieba** | >=0.42.1 | 中文分词（供 BM25 使用） |
| **sse-starlette** | >=2.0.0 | SSE（Server-Sent Events）流式响应支持 |

### 1.5 文档解析

| 技术 | 版本 | 用途 |
|------|------|------|
| **pypdf** | 6.9.2 | PDF 文本提取 |
| **docx2txt** | 0.9 | DOCX 文本提取 |

### 1.6 缓存 / 性能

| 技术 | 版本 | 用途 |
|------|------|------|
| **redis** | >=5.0.0 | 检索结果缓存（L1/L2 两级） |
| **httpx** | 0.28.1 | 异步 HTTP 客户端（回调 Node 服务） |
| **sniffio** | 1.3.1 | 异步库检测 |

### 1.7 配置与验证

| 技术 | 版本 | 用途 |
|------|------|------|
| **Pydantic** | 2.11.x | 数据验证与 Settings 管理 |
| **python-dotenv** | 1.2.2 | `.env` 文件加载 |

### 1.8 测试

| 技术 | 版本 | 用途 |
|------|------|------|
| **pytest** | >=8.3.0 | 单元测试与集成测试 |
| **pytest-asyncio** | >=0.24.0 | 异步测试支持 |

### 1.9 AI-server 目录结构

```
AI-server/
├── main.py                      # FastAPI 入口
├── requirements.txt
├── .env                         # 环境变量配置
└── app/
    ├── config.py               # Settings 类（集中管理所有 env）
    ├── agent/                  # Plan-and-Execute Agent
    │   ├── service.py          # Agent 事件流（Plan/Step/Observation → SSE）
    │   ├── plan_agent.py       # LangGraph StateGraph 实现
    │   ├── schemas.py          # 请求/事件数据结构
    │   └── tools.py           # Agent 工具（search_legal_kb / search_user_contract / generate_answer）
    ├── chat/                   # RAG 聊天流水线
    │   ├── service.py         # 流式聊天事件（SSE）
    │   ├── llm.py             # LLM 工厂函数
    │   ├── retriever.py       # 检索器（含 HyDE / Decompose / Step-back）
    │   ├── hybrid_search.py   # 稠密向量 + BM25 + RRF 融合
    │   ├── query_rewriter.py  # 查询重写策略
    │   ├── self_rag.py       # Self-RAG 答案质量控制
    │   ├── retrieval_cache.py # Redis L1/L2 缓存层
    │   ├── prompts.py
    │   └── schemas.py
    └── knowledge_base/         # 文档入库流水线
        ├── ingestion_service.py
        ├── document_loader.py  # pypdf / docx2txt
        ├── legal_text_splitter.py  # 法律条文分块策略
        ├── embedding_model.py # 本地或 API Embedding
        ├── vector_store.py     # ChromaDB 操作
        ├── ingestion_callback_client.py  # 回调 backend-server
        └── schemas.py
```

---

## 2. backend-server — Node.js / TypeScript API 服务

### 2.1 运行时与语言

| 技术 | 版本 | 用途 |
|------|------|------|
| **TypeScript** | 5.9.x | 类型安全的 JavaScript |
| **tsx** | 4.20.x | TypeScript 执行引擎（替代 ts-node） |

### 2.2 Web 框架

| 技术 | 版本 | 用途 |
|------|------|------|
| **Express** | 5.2.x | REST API 框架 |
| **cors** | 2.8.x | 跨域资源共享（CORS） |
| **multer** | 2.0.x | Multipart 文件上传处理 |

### 2.3 数据库与 ORM

| 技术 | 版本 | 用途 |
|------|------|------|
| **Prisma** | 6.6.x | ORM 与数据库迁移 |
| **@prisma/client** | 6.6.x | Prisma 运行时客户端 |
| **SQLite** | （通过 Prisma） | 关系型数据库（开发友好） |

### 2.4 认证

| 技术 | 版本 | 用途 |
|------|------|------|
| **bcryptjs** | 3.0.x | 密码哈希 |
| **jsonwebtoken** | 9.0.x | JWT 签名与验证 |

### 2.5 验证

| 技术 | 版本 | 用途 |
|------|------|------|
| **Zod** | 4.3.x | TypeScript 优先的 schema 验证 |

### 2.6 backend-server 目录结构

```
backend-server/
├── package.json
├── tsconfig.json
├── .env / .env.example
├── prisma/
│   ├── schema.prisma           # 数据模型（6 张表）
│   └── migrations/             # SQL 迁移脚本
└── src/
    ├── server.ts               # HTTP 入口
    ├── app.ts                 # Express 应用配置
    ├── routes/index.ts         # API 路由聚合
    ├── services/
    │   ├── chat.service.ts     # 聊天会话 / 消息 CRUD
    │   ├── ai.service.ts      # 调用 AI-server
    │   ├── file.service.ts    # 文件上传 / 分片上传
    │   ├── favorite.service.ts
    │   └── ingestionEvents.ts  # SSE 入库事件流
    ├── repositories/
    │   ├── chat.repository.ts
    │   ├── user.repository.ts
    │   ├── file.repository.ts
    │   ├── favorite.repository.ts
    │   └── task.repository.ts
    ├── middleware/upload.ts   # Multer 配置
    ├── lib/prisma.ts          # Prisma 单例
    └── common/
        ├── errors.ts          # 错误处理中间件
        └── validation.ts      # Zod 验证 schema
```

### 2.7 Prisma 数据模型（SQLite）

| 模型 | 说明 |
|------|------|
| `AppUser` | 用户（browser fingerprint 或 username） |
| `KnowledgeFile` | 上传的文档元数据 |
| `IngestionTask` | 入库任务状态 |
| `FileChunk` | 文档分块存储 |
| `ChatSession` | 聊天会话 |
| `ChatMessage` | 消息（含 content、sourcesJson、agentThinkingJson） |
| `FavoriteArticle` | 收藏法条 |

---

## 3. client — React 前端

### 3.1 框架与构建

| 技术 | 版本 | 用途 |
|------|------|------|
| **React** | 18.3.x | UI 组件库 |
| **react-dom** | 18.3.x | React DOM 渲染 |
| **TypeScript** | 5.5.x | 类型安全 |
| **Vite** | 5.4.x | 构建工具与开发服务器 |
| **@vitejs/plugin-react** | 4.3.x | Vite React 插件 |

### 3.2 路由

| 技术 | 版本 | 用途 |
|------|------|------|
| **react-router-dom** | 6.26.x | 客户端路由 |

### 3.3 样式

| 技术 | 版本 | 用途 |
|------|------|------|
| **Tailwind CSS** | 3.4.x | 工具类 CSS 框架 |
| **PostCSS** | 8.4.x | CSS 转换管道 |
| **autoprefixer** | 10.4.x | 供应商前缀自动注入 |

### 3.4 字体与图标

| 技术 | 版本 | 用途 |
|------|------|------|
| **@fontsource/inter** | 5.2.x | 自托管 Inter 字体 |
| **@fontsource/material-symbols-outlined** | 5.2.x | Material Symbols 图标字体 |

### 3.5 Markdown 内容渲染

| 技术 | 版本 | 用途 |
|------|------|------|
| **react-markdown** | 10.1.x | React 中渲染 Markdown |
| **remark-gfm** | 4.0.x | GitHub Flavored Markdown 语法支持 |

### 3.6 工具库

| 技术 | 版本 | 用途 |
|------|------|------|
| **spark-md5** | 3.0.x | MD5 哈希（文件去重） |

### 3.7 client 目录结构

```
client/
├── package.json
├── vite.config.ts
├── tailwind.config.cjs
├── tsconfig.json
├── index.html
└── src/
    ├── main.tsx               # React 入口（含 StrictMode）
    ├── App.tsx                # 路由配置
    ├── index.css              # Tailwind 入口
    ├── api/                   # 后端 API 客户端
    │   ├── httpClient.ts      # axios 实例配置
    │   ├── chat.api.ts       # 聊天 SSE 流调用
    │   ├── auth.api.ts
    │   ├── upload.api.ts
    │   ├── favorite.api.ts
    │   └── index.ts
    ├── routes/                # 页面组件
    │   ├── ChatPage.tsx              # 聊天主页面
    │   ├── KnowledgeBasePage.tsx      # 知识库页面
    │   ├── KnowledgeFileDetailPage.tsx
    │   ├── UserProfilePage.tsx
    │   └── ContractsPage.tsx
    ├── components/
    │   ├── chat/              # 聊天 UI 组件
    │   │   ├── ChatComposer.tsx        # 输入框
    │   │   ├── ChatMessageBubble.tsx   # 消息气泡（含 Agent 思考过程）
    │   │   ├── ChatMessageList.tsx     # 消息列表
    │   │   ├── ChatMarkdown.tsx        # Markdown 渲染
    │   │   ├── CitationChips.tsx      # 引用来源标签
    │   │   └── ChatHistoryDrawer.tsx   # 历史会话抽屉
    │   ├── knowledge-base/   # 知识库 UI 组件
    │   │   ├── KnowledgeBaseContent.tsx
    │   │   ├── KnowledgeUploadPanel.tsx
    │   │   ├── KnowledgeTable.tsx
    │   │   ├── IngestionEventProvider.tsx
    │   │   └── IngestionToastStack.tsx
    │   ├── layout/           # 布局组件
    │   │   ├── AppShellLayout.tsx
    │   │   ├── LeftSidebar.tsx
    │   │   └── TopHeader.tsx
    │   └── common/
    │       └── MaterialIcon.tsx       # Material Icons 封装
    ├── hooks/                 # 自定义 React Hooks
    │   ├── useAuth.tsx
    │   ├── useChatSubmit.ts   # 聊天提交 + SSE 事件处理
    │   └── useKnowledgeBasePage.ts
    ├── workservice/          # 业务逻辑服务层
    │   ├── chatWorkservice.ts
    │   ├── uploadWorkservice.ts
    │   └── uploadConfig.ts
    └── data/mockData.ts     # 模拟数据
```

---

## 4. 系统架构图

```
┌─────────────────────────────────────────────────────────────┐
│                        Browser                              │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────┐  │
│  │  React SPA   │  │  Vite Dev Server  │  │  React 18    │  │
│  │  (client/)   │──│  localhost:5173   │  │  TailwindCSS │  │
│  └──────┬───────┘  └──────────────────┘  └──────────────┘  │
│         │ HTTP / SSE                                              │
└─────────┼───────────────────────────────────────────────────────┘
          │
          │ 3001 (REST API)
          ▼
┌─────────────────────────────────────────────────────────────┐
│                  backend-server                              │
│  Node.js / Express / TypeScript / Prisma / SQLite           │
│  ┌──────────┐  ┌──────────┐  ┌──────────────┐  ┌────────┐ │
│  │ Auth     │  │ Chat API │  │ File Upload  │  │  SSE   │ │
│  │ JWT/BC   │  │ Sessions │  │ Chunk Upload │  │ Events │ │
│  └──────────┘  └────┬─────┘  └──────┬───────┘  └────────┘ │
│                     │ HTTP           │ Callback              │
└─────────────────────┼───────────────┼───────────────────────┘
                      │               │
                      │ 3002           │ 3002
                      ▼               ▼
┌─────────────────────────────────────────────────────────────┐
│                    AI-server                                │
│  Python / FastAPI / Uvicorn / LangChain                     │
│  ┌─────────────────────────────────────────────────────┐    │
│  │                  RAG Pipeline                         │    │
│  │  Query Rewriting (HyDE / Decompose / Step-back)       │    │
│  │  ──────────────────────────────────────────────────   │    │
│  │  Retrieval:  Dense (ChromaDB) + BM25 + RRF Fusion     │    │
│  │  ──────────────────────────────────────────────────   │    │
│  │  Self-RAG Answer Quality Control                      │    │
│  │  ──────────────────────────────────────────────────   │    │
│  │  Plan-and-Execute Agent (LangGraph)                    │    │
│  │    Tools: search_legal_kb / search_user_contract /    │    │
│  │            generate_answer                             │    │
│  └─────────────────────────────────────────────────────┘    │
│  ┌──────────┐  ┌──────────────┐  ┌────────────────────┐   │
│  │ ChromaDB │  │ Redis Cache   │  │ sentence-transform  │   │
│  │ VectorDB │  │ L1 + L2 Cache │  │ Local Embedding     │   │
│  └──────────┘  └──────────────┘  └────────────────────┘   │
│  ┌──────────────────────────────────────────────────────┐    │
│  │ LLM: OpenAI GPT / Zhipu GLM (via langchain-openai)   │    │
│  └──────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

---

## 5. 核心流程

### 5.1 聊天流程（普通模式）

```
用户输入 → Query Rewriting → Hybrid Search (Dense + BM25 + RRF)
         → Source Building → LLM 生成答案 → SSE 流式返回
         → Self-RAG 质量评估 → 保存到 SQLite
```

### 5.2 聊天流程（Agent 模式）

```
用户输入 → Plan-and-Execute Agent
         ├─ Planner: LLM 一次性规划 N 个步骤
         ├─ Executor: 循环执行每个步骤
         │   └─ Tool: search_legal_kb / search_user_contract
         └─ Answer: 基于所有步骤结果生成最终答案
         → SSE 事件流: plan → action → observation × N → done
         → Tokenize 流式输出 → 保存到 SQLite
```

### 5.3 文档入库流程

```
上传文件 → backend-server (分片上传)
        → AI-server 解析 (pypdf/docx2txt)
        → 文本分块 (legal_text_splitter)
        → Embedding 生成 (sentence-transformers)
        → ChromaDB 向量存储
        → 回调 backend-server 更新状态
```

---

## 6. 关键配置文件

| 文件 | 用途 |
|------|------|
| `AI-server/.env` | LLM API Key、Embedding 模型、ChromaDB 路径、Redis URL |
| `backend-server/.env` | 数据库 URL（SQLite）、服务端口、AI Server 地址 |
| `backend-server/prisma/schema.prisma` | 所有数据模型定义 |
| `client/.env` / `vite.config.ts` | Vite 配置、API 代理地址 |
| `client/tailwind.config.cjs` | Tailwind CSS 配置 |

---

## 7. 第三方服务依赖

| 服务 | 用途 | 配置位置 |
|------|------|---------|
| **OpenAI API** | GPT 系列 LLM | `AI-server/.env` |
| **智谱 AI (Zhipu)** | GLM 系列 LLM | `AI-server/.env` |
| **sentence-transformers** | 本地 Embedding（离线） | `AI-server/app/knowledge_base/embedding_model.py` |
| **Redis** | 检索缓存 | `AI-server/.env`（`REDIS_URL`） |
| **ChromaDB** | 向量数据库 | `AI-server/.env`（`CHROMA_HOST`） |
