# Law Agent

基于本地知识库的智能问答系统 | Local RAG Application for Document Q&A

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)
[![React](https://img.shields.io/badge/React-18-61dafb?style=flat-square&logo=react)](https://reactjs.org/)
[![Node.js](https://img.shields.io/badge/Node.js-Express-green?style=flat-square&logo=node.js)](https://nodejs.org/)
[![Python](https://img.shields.io/badge/Python-FastAPI-009688?style=flat-square&logo=python)](https://fastapi.tiangolo.com/)

> 🚀 一个开箱即用的本地 RAG 应用，支持知识库文件上传、向量化入库、文件分块查看、聊天会话管理，以及基于知识库的流式问答。

[English](#english) | [中文](#中文)

---

## ✨ 功能特性

### 📚 知识库管理
- 文件上传：支持普通上传和分片上传
- 入库管理：文件入库、出库、删除与状态跟踪
- 分块查看：查看文件向量分段详情

### 💬 智能问答
- 基于知识库的流式 AI 对话
- 聊天会话创建、切换与删除
- 实时流式响应

### 🏗️ 系统架构
- 前后端与 AI 服务分层清晰
- 便于二次开发和功能扩展

---

## 🛠️ 技术栈

| 模块 | 技术 | 说明 |
|------|------|------|
| 前端 | React 18 + Vite | 用户界面 |
| 后端 | Node.js + Express + Prisma | 业务服务 |
| AI 服务 | FastAPI + LangChain | AI 能力 |
| 向量库 | Chroma | 向量存储 |
| 数据库 | SQLite | 关系型数据 |

---

## 🚀 快速开始

### 前置要求

- Node.js >= 18
- Python >= 3.10
- npm 或 yarn

### 安装依赖

```bash
# 安装 client 依赖
cd client
npm install
cd ..

# 安装 backend-server 依赖
cd backend-server
npm install
npm run prisma:generate
npm run prisma:migrate
cd ..

# 安装 AI-server 依赖
cd AI-server
python -m venv .venv
# Windows
.\.venv\Scripts\Activate.ps1
# Linux/Mac
# source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cd ..
```

### 配置环境变量

```bash
# backend-server
cp backend-server/.env.example backend-server/.env

# AI-server
cp AI-server/.env.example AI-server/.env

# client
cp client/.env.example client/.env
```

编辑各 `.env` 文件，填写必要的配置。

### 启动服务

**推荐启动顺序：**

```bash
# 1. 启动 backend-server (端口 3001)
cd backend-server
npm run dev

# 2. 启动 AI-server (端口 8000)
cd AI-server
.\.venv\Scripts\Activate.ps1
python main.py

# 3. 启动 client (端口 5173)
cd client
npm run dev
```

### 访问地址

- 前端界面：http://127.0.0.1:5173
- Backend API：http://127.0.0.1:3001
- AI 服务：http://127.0.0.1:8000

---

## 📁 项目结构

```
law-agent/                          # 项目根目录
│
├── .github/                        # GitHub 配置
│   └── ISSUE_TEMPLATE/
│       ├── bug_report.md          # Bug 反馈模板
│       └── feature_request.md     # 功能请求模板
│   └── pull_request_template.md   # PR 模板
│
├── client/                         # React 前端应用
│   ├── src/
│   │   ├── api/                   # API 请求模块
│   │   │   ├── auth.api.ts       # 认证相关 API
│   │   │   ├── chat.api.ts       # 聊天相关 API
│   │   │   ├── favorite.api.ts    # 收藏相关 API
│   │   │   ├── httpClient.ts      # HTTP 客户端封装
│   │   │   ├── index.ts           # API 导出
│   │   │   └── upload.api.ts      # 上传相关 API
│   │   │
│   │   ├── components/            # UI 组件库
│   │   │   ├── chat/              # 聊天相关组件
│   │   │   ├── common/            # 通用组件
│   │   │   ├── knowledge-base/    # 知识库组件
│   │   │   └── layout/            # 布局组件
│   │   │
│   │   ├── hooks/                 # 自定义 Hooks
│   │   │   ├── useAuth.tsx        # 认证 Hook
│   │   │   ├── useChatSubmit.ts   # 聊天提交 Hook
│   │   │   └── useKnowledgeBasePage.ts  # 知识库页面 Hook
│   │   │
│   │   ├── routes/                # 页面路由
│   │   │   ├── ChatPage.tsx               # 聊天页面
│   │   │   ├── ContractsPage.tsx           # 合同页面
│   │   │   ├── KnowledgeBasePage.tsx       # 知识库页面
│   │   │   ├── KnowledgeFileDetailPage.tsx # 文件详情页
│   │   │   └── UserProfilePage.tsx         # 用户资料页
│   │   │
│   │   ├── services/              # 业务服务层
│   │   ├── store/                 # 状态管理
│   │   ├── data/                  # 静态数据
│   │   │   └── mockData.ts        # Mock 数据
│   │   │
│   │   ├── workservice/           # Worker 服务
│   │   │   ├── chatWorkservice.ts      # 聊天 Worker
│   │   │   ├── uploadConfig.ts          # 上传配置
│   │   │   └── uploadWorkservice.ts     # 上传 Worker
│   │   │
│   │   ├── App.tsx               # 根组件
│   │   ├── main.tsx              # 入口文件
│   │   └── index.css             # 全局样式
│   │
│   ├── .env.example              # 环境变量示例
│   ├── index.html                # HTML 入口
│   ├── package.json
│   ├── vite.config.ts            # Vite 配置
│   ├── tailwind.config.cjs       # Tailwind 配置
│   └── tsconfig.json
│
├── backend-server/                # Node.js 后端服务
│   ├── src/
│   │   ├── common/               # 公共模块
│   │   │   ├── errors.ts         # 错误处理
│   │   │   └── validation.ts     # 数据验证
│   │   │
│   │   ├── controllers/           # 控制器层
│   │   │
│   │   ├── lib/                  # 第三方库封装
│   │   │   └── prisma.ts         # Prisma 客户端
│   │   │
│   │   ├── middleware/           # 中间件
│   │   │   └── upload.ts         # 上传中间件
│   │   │
│   │   ├── repositories/         # 数据访问层
│   │   │   ├── chat.repository.ts      # 聊天仓储
│   │   │   ├── favorite.repository.ts  # 收藏仓储
│   │   │   ├── file.repository.ts      # 文件仓储
│   │   │   ├── task.repository.ts      # 任务仓储
│   │   │   └── user.repository.ts      # 用户仓储
│   │   │
│   │   ├── routes/               # 路由定义
│   │   │   └── index.ts
│   │   │
│   │   ├── services/             # 业务逻辑层
│   │   │   ├── ai.service.ts          # AI 服务
│   │   │   ├── chat.service.ts        # 聊天服务
│   │   │   ├── favorite.service.ts    # 收藏服务
│   │   │   ├── file.service.ts        # 文件服务
│   │   │   └── ingestionEvents.ts     # 入库事件
│   │   │
│   │   ├── app.ts                # Express 应用
│   │   └── server.ts             # 服务器入口
│   │
│   ├── prisma/                   # 数据库相关
│   │   ├── migrations/           # 数据库迁移
│   │   ├── schema.prisma         # 数据模型
│   │   └── dev.db                # SQLite 数据库
│   │
│   ├── docs/                     # 文档
│   │   ├── api-spec.md           # API 规范
│   │   └── node-service-functional-guide.md  # 功能指南
│   │
│   ├── upload/                   # 上传文件目录
│   │   ├── tmp/                  # 临时文件
│   │   └── [file-id]/            # 按文件 ID 存储
│   │
│   ├── .env.example              # 环境变量示例
│   ├── package.json
│   └── tsconfig.json
│
├── AI-server/                    # Python AI 服务
│   ├── app/
│   │   ├── agent/                # Agent 模块
│   │   │   ├── plan_agent.py     # 计划代理
│   │   │   ├── schemas.py        # 数据模型
│   │   │   ├── service.py        # Agent 服务
│   │   │   ├── tools.py          # 工具函数
│   │   │   └── __init__.py
│   │   │
│   │   ├── chat/                 # 聊天模块
│   │   │   ├── hybrid_search.py  # 混合搜索
│   │   │   ├── llm.py            # LLM 调用
│   │   │   ├── prompts.py       # Prompt 模板
│   │   │   ├── query_rewriter.py # 查询改写
│   │   │   ├── retrieval_cache.py      # 检索缓存
│   │   │   ├── retriever.py      # 检索器
│   │   │   ├── schemas.py        # 数据模型
│   │   │   ├── self_rag.py       # Self-RAG
│   │   │   ├── service.py        # 聊天服务
│   │   │   └── __init__.py
│   │   │
│   │   ├── knowledge_base/      # 知识库模块
│   │   │   ├── document_loader.py    # 文档加载
│   │   │   ├── embedding_model.py    # Embedding 模型
│   │   │   ├── ingestion_callback_client.py  # 回调客户端
│   │   │   ├── ingestion_service.py # 入库服务
│   │   │   ├── legal_text_splitter.py  # 法律文本分割
│   │   │   ├── schemas.py        # 数据模型
│   │   │   ├── vector_store.py   # 向量存储
│   │   │   └── __init__.py
│   │   │
│   │   ├── utils/                # 工具函数
│   │   ├── config.py             # 配置管理
│   │   └── __init__.py
│   │
│   ├── ai_chroma/               # Chroma 向量数据库
│   │   └── [collection-id]/      # 集合数据
│   │
│   ├── .bm25_cache/             # BM25 缓存
│   │   └── bm25_index.pkl
│   │
│   ├── .env.example             # 环境变量示例
│   ├── main.py                  # 服务入口
│   ├── requirements.txt         # Python 依赖
│   └── README.md
│
├── .gitignore                   # Git 忽略文件
├── LICENSE                      # MIT 许可证
├── main.py                      # 根目录入口 (预留)
├── package.json                 # 根目录 npm 配置
├── pyproject.toml               # Python 项目配置
└── README.md                    # 项目说明文档
```

### 目录职责说明

| 目录 | 职责 | 技术栈 |
|------|------|--------|
| `client/` | 用户界面、数据可视化 | React + TailwindCSS |
| `backend-server/` | 业务逻辑、API、数据库操作 | Express + Prisma |
| `AI-server/` | AI 能力：文档解析、Embedding、聊天生成 | FastAPI + LangChain |
| `ai_chroma/` | 向量数据持久化存储 | ChromaDB |

---

## 🔧 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                        Client (React)                       │
│                   http://127.0.0.1:5173                     │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                   Backend Server (Node.js)                  │
│                   http://127.0.0.1:3001                      │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────────┐   │
│  │ 文件管理     │  │ 会话管理      │  │ 任务调度           │   │
│  └─────────────┘  └──────────────┘  └──────────────────────┘│
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                    AI Server (Python)                       │
│                   http://127.0.0.1:8000                      │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────────┐   │
│  │ 文档解析     │  │ Embedding    │  │ 聊天生成           │   │
│  └─────────────┘  └──────────────┘  └───────────────────┘   │
│                              │                              │
│                              ▼                              │
│                      ┌─────────────┐                        │
│                      │   Chroma     │                        │
│                      └─────────────┘                        │
└─────────────────────────────────────────────────────────────┘
```

---

## 📖 核心流程

### 知识库入库流程

```
上传文件 → 元数据落库 → 派发任务 → 解析文件 → 切块 → 向量化 → 写入 Chroma → 更新状态
```

### 聊天问答流程

```
发送问题 → 检索知识库 → 构造 Prompt → 流式生成回答 → 实时展示
```

---

## 📝 环境变量说明

### backend-server (.env)

```env
DATABASE_URL="file:./dev.db"
PORT=3001
AI_SERVICE_BASE_URL=http://127.0.0.1:8000
```

### AI-server (.env)

```env
# 知识库入库 (必填)
ZHIPUAI_API_KEY=your_api_key

# 聊天功能 (必填)
OPENAI_API_KEY=your_api_key
OPENAI_CHAT_MODEL=gpt-3.5-turbo

# 可选配置
CHROMA_PERSIST_DIRECTORY=./chroma_db
CHROMA_COLLECTION_NAME=knowledge_chunks
INGEST_CHUNK_SIZE=800
INGEST_CHUNK_OVERLAP=120
```

### client (.env)

```env
VITE_API_BASE_URL=http://localhost:3001/v1
VITE_UPLOAD_CHUNK_SIZE_BYTES=4194304
```

---

## 🔍 健康检查

启动后可以访问以下地址确认服务状态：

- Backend：`http://127.0.0.1:3001/health`
- AI Server：`http://127.0.0.1:8000/health`

---

## 🐛 常见问题

**Q: 知识库上传失败？**
A: 检查 backend-server 和 AI-server 之间的共享密钥配置。

**Q: 聊天无回答？**
A: 检查 AI-server 的模型配置，以及知识库是否已完成向量化。

**Q: 服务启动失败？**
A: 确保所有依赖已正确安装，并检查端口占用情况。

---

## 📄 License

本项目采用 [MIT License](LICENSE)。

---

## 🙏 致谢

本项目参考了以下优秀的开源项目：

- [LangChain](https://github.com/langchain-ai/langchain)
- [Chroma](https://github.com/chroma-core/chroma)
- [Prisma](https://github.com/prisma/prisma)

---

## 📬 联系方式

如果您有任何问题或建议，欢迎提交 Issue 或 Pull Request。

---

<p align="center">
  <strong>如果这个项目对您有帮助，请点个 Star ⭐ 支持一下！</strong>
</p>
