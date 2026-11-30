# ApocNote（启示录-课迹）项目概览

> 原名 KNote（课迹），2026-11-29 起更名为 ApocNote（启示录-课迹）。历史报告与历史压缩包保留原名。

> 比赛提交版 · 2026-11  
> 一句话：ApocNote 把课堂录音变成可信、可编辑、可打印的结构化笔记，并在真实云端链路上完成转写、整理、课堂题目识别与持久化。

---

## 1. 项目定位

ApocNote（启示录-课迹）是一个面向大学生的课堂笔记工具。用户上传一段课堂录音，系统完成：

```
音频 → 私有 OSS → Paraformer 转写 → 大模型结构化整理 → 课堂题目识别 → 阅读 / 编辑 / 导出 PDF
```

与常见的「录音转文字」不同，ApocNote 的目标不是堆一段逐字稿，而是输出**能复习的知识结构**：摘要、章节、知识点、公式、例题、易错点，以及带时间点与原文依据的课堂题目。

---

## 2. 背景与问题

课堂录音有三个现实问题：

1. **信息密度低**：一节课 90 分钟，真正有用的内容可能只有 20 分钟；逐字稿不方便复习。
2. **结构缺失**：转写文本没有章节、公式、例题的层次，学生很难定位重点。
3. **可信度不足**：如果 AI 为了「好看」补写内容或编造题目，笔记会误导复习。

ApocNote 的取舍是：**宁可少，不可假**。没有识别到明确内容时，界面展示空状态；课堂没有讲题时，题目数量就是 0，并解释原因。

---

## 3. 目标用户与使用场景

- **大学生**：课后把录音整理成复习笔记，按章节与知识点回顾。
- **课程多、录音长的学生**：用结构化目录代替拖动进度条。
- **需要打印/归档的学生**：一键导出 PDF，按课程归档。
- **比赛评委/开发者**：通过真实任务号、状态机、测试报告核对链路真实性。

当前版本是单用户、本地部署的 MVP，不包含登录、支付、多租户与团队协作。

---

## 4. 核心功能

| 模块 | 能力 |
| --- | --- |
| 上传 | 音频 / 视频双入口、格式与大小校验、时长探测、课程/风格/详略设置、提交锁防重复 |
| 真实任务 | 上传私有 OSS、提交 Paraformer、轮询状态、失败重试、刷新恢复 |
| 笔记 | 摘要、章节、知识点、公式、例题、易错点、目录跳转、四种样式/两种详略 |
| 课堂题目 | 从真实转录识别、时间点、原文依据、置信度与「需核对」标记、0 题诚实展示 |
| 编辑 | 标题/摘要/要点编辑，`PATCH` 写回后端，刷新与重启后保留 |
| 课程 | 按 `courseId` 聚合真实笔记，空课程在真实模式不展示 |
| 题库 | Mock 模式本地练习题库；真实模式题目随笔记生成，不注入示例题 |
| 导出 | 浏览器打印为 PDF，打印样式隐藏交互控件 |
| 恢复 | jobId 持久化、页面刷新续轮询、后端重启后笔记仍可读取 |

---

## 5. 完整用户流程

```
① 首页 / 选择上传
        ↓
② 选择音频 / 视频 + 课程 + 风格
        ↓
③ POST /api/v1/asr（视频走 /api/v1/asr/video，FFmpeg 提取音轨）→ 返回 job_id
        ↓
④ 进度页轮询 GET /api/v1/jobs/{job_id}（2.5s）
        ↓
⑤ 转写完成 → POST /api/v1/notes/generate
        ↓
⑥ 前端本地从转录识别课堂题目（规则 + 校验）
        ↓
⑦ PATCH /api/v1/notes/{id} 回写课堂题目
        ↓
⑧ 完成 → 笔记阅读页 → 编辑 / 导出 / 课程聚合
```

关键设计：

- **单一 job_id** 贯穿 OSS → ASR → 笔记 → 题目，刷新页面后仍能恢复同一条任务。
- 视频只提取音轨（FFmpeg → 16kHz 单声道 WAV），复用音频链路；服务端先用 ffprobe 取得有效时长，探测失败 / 超时 / NaN / 非正数一律拒绝，绝不以 0 秒放行；不做画面理解 / OCR / PPT 识别，也不解析 Bilibili。
- **笔记生成幂等**：同一 job 重复请求会复用已生成笔记，不重复消耗模型额度。
- **题目只从转录来**：前端识别器以 `TranscribeResult` 为唯一输入，模型或规则都不能脱离原文补题。

---

## 6. 技术架构

### 前端

- React 19 + TypeScript + Vite 8
- React Router 7
- Tailwind CSS 4
- Vitest 5 + oxlint
- LocalStorage 命名空间：`apocnote.v1.*`
- 侧边栏 / 首页读取 `/api/v1/health` 动态显示当前 AI 提供商与配置状态；Mock 模式不请求 `/health`

### 后端

- Python ≥ 3.11
- FastAPI + Pydantic v2
- SQLAlchemy 2 + SQLite
- httpx（模型与云端 REST 调用）
- oss2（私有 OSS）
- FFmpeg / ffprobe（系统依赖，仅视频音轨提取；缺失时视频入口明确 503，音频不受影响）
- OSS Bucket 三级域名统一归一化为地域 Endpoint，避免 oss2 双 Bucket URL
- pytest

### 云端

| 能力 | 服务 | 说明 |
| --- | --- | --- |
| 音频临时存储 | 阿里云 OSS（私有桶） | 上传后生成短期签名 URL，任务结束清理临时对象 |
| 语音转写 | 阿里云百炼 Paraformer（华北2 北京） | `paraformer-v2`，支持中英文与说话人分离 |
| 笔记整理 | 通义千问（默认，`qwen-plus`）或 DeepSeek 官方 API | `AI_PROVIDER=qwen|deepseek` 切换，业务层只依赖统一协议 |

### 目录结构（核心）

```
ApocNote/
├── src/                     # React 前端
│   ├── pages/               # 首页 / 上传 / 进度 / 阅读 / 课程 / 题库
│   ├── services/            # AI 服务、任务轮询、存储、题目识别、导出
│   ├── components/          # 布局、笔记卡片、阅读器、题库卡片
│   └── data/                # Mock 示例数据与演示转录
├── backend/
│   ├── app/
│   │   ├── routers/         # health / asr / jobs / notes
│   │   ├── services/        # AI 客户端、OSS、Paraformer、任务、质量校验
│   │   ├── models/          # Pydantic 契约 + SQLAlchemy 表
│   │   └── tests/           # 280 项 pytest（277 passed / 3 skipped）
│   └── scripts/             # 真实云端验收脚本
├── DEMO_GUIDE.md
├── PROJECT_OVERVIEW.md
├── PRESENTATION_SCRIPT.md
├── PHASE4_REPORT.md
├── PHASE5_REPORT.md
├── PHASE6_REPORT.md
├── PHASE7_REPORT.md
└── PHASE_FINAL_REPORT.md
```

---

## 7. 真实云端链路

### 任务状态机

| 状态 | 含义 |
| --- | --- |
| `uploaded` | 任务已入库，等待上传音频 |
| `uploading_to_oss` | 后端把音频写入私有 OSS |
| `submitting_asr` | 提交 Paraformer 异步任务 |
| `transcribing` | Paraformer 识别中 |
| `generating_note` | 大模型整理结构化笔记 |
| `extracting_questions` | 从真实转录识别课堂题目 |
| `completed` | 笔记与课堂题目均已保存 |
| `failed` | 失败，返回结构化错误 |

### 真实性证据

- 每次真实任务有 `job_*` 任务号；Paraformer 有独立任务号；笔记有 `note_*` 编号。
- 进度百分比来自后端；没有精确百分比时前端显示不确定进度，不伪造数字。
- 失败路径有明确错误码（配置错误、格式不支持、OSS 失败、ASR 超时、模型输出未通过校验等）。
- Phase 5 真实验收记录：`REAL_OSS_TEST=PASSED`、`REAL_PARAFORMER_TEST=PASSED`、`REAL_AI_TEST=PASSED`、`REAL_E2E_TEST=PASSED`；任务号 `job_f4f582cb`、笔记 `note_613f11ed`、Paraformer 任务 `8c341ae1-3d7c-4313-82da-3b1e449777fe`。

> Phase 6 / Phase 7 / Final 没有重新运行真实云端测试，以上为 Phase 5 已交付证据，详见 `PHASE5_REPORT.md`。

---

## 8. AI 整理与质量校验

- **统一契约**：前端 / 后端共用同一份字段定义；可选字段为 `null` 时整体省略，避免前端渲染 `null`。
- **结构化输出**：模型必须返回章节、知识块、公式、例题、易错点等结构，而不是自由文本。
- **质量校验**：信息密度、章节覆盖、公式引用、ID 完整性检查；不合格时触发一次纠错重试。
- **失败可见**：模型输出不合格会明确报错，不把半成品静默保存为成功。
- **幂等**：同一 job 已有笔记时直接复用，避免重复调用模型。

---

## 9. 课堂题目识别原则

课堂题目是本项目最容易「为了演示而造假」的部分，ApocNote 的规则是：

1. **唯一依据是转录**：`extractQuestionsFromTranscript` 只接受真实 `TranscribeResult`。
2. **必须有原文依据**：每道题保留 `evidence` 与 `source_time`，方便回听核对。
3. **不补题**：老师没有明确讲题，就返回 0 道；界面显示「本节课没有识别到老师明确讲到的题目，不会凭空补题。」
4. **低置信度标记**：识别不确定的题目标记 `needs_review` 与原因，不伪装成确定结果。
5. **真实 / Mock 隔离**：真实模式不读取 Mock 题库；示例题目不会写进真实笔记。

---

## 10. 数据与持久化

### 后端 SQLite

- `notes` 表：完整笔记 JSON、课程、标题、更新时间等。
- `jobs` 表：任务状态、阶段、进度、转写结果、笔记关联、错误信息。
- 默认路径：`backend/data/apocnote.db`（不随提交包分发）。

### 前端 LocalStorage

- `apocnote.v1.notes`：本机笔记缓存（用于阅读与刷新恢复）。
- `apocnote.v1.questions`：Mock 练习题库。
- `apocnote.v1.job`：待恢复任务（含真实 `jobId`）。
- `apocnote.v1.settings`：风格 / 详略偏好。

### 恢复能力

- 刷新进度页：保留 `jobId`，继续轮询同一任务。
- 刷新阅读页：优先本机缓存，缺失时 `GET /notes/{id}` 从后端读取。
- 后端重启：SQLite 中的笔记仍可读取，编辑结果不丢失。

---

## 11. 真实 / Mock 隔离与安全

### 隔离

- 真实模式启动时清理 Mock 笔记、Mock 题目与 Mock 任务；真实笔记（`note_*`）保留。
- Mock 模式只展示本地模拟笔记（`note-*`），真实笔记保留在存储中但不混入演示。
- 真实模式不加载示例转录，不向真实笔记注入示例题目；题库页不调用不存在的后端接口。
- 课程页在真实模式只展示有笔记的课程。

### 安全

- 所有密钥只存在于后端环境变量 / `backend/.env`，前端不接触。
- OSS 桶为私有读；Paraformer 使用短期签名 URL；任务结束删除临时对象。
- 日志与接口响应不返回 AccessKey、API Key、签名 URL。
- 提交包排除 `.env`、数据库、真实音视频、日志、`node_modules`、构建产物等。

---

## 12. 测试与验收

| 层级 | 内容 | 结果 |
| --- | --- | --- |
| 后端单元 / 集成 | 契约、生成、失败路径、DeepSeek、持久化、PATCH、health、配置 / CORS、OSS Endpoint 归一化与 SDK URL、ASR、幂等、重启恢复、视频 ffprobe 探测、音轨提取、取消与清理、全局异常 / health 脱敏 | 277 passed / 3 skipped |
| 前端单元 | AI 服务、HTTP 服务、文件校验、任务轮询、题目识别、状态标签、后端健康状态、存储隔离、ErrorBoundary、PDF 导出 | 126 passed |
| 类型检查 | `npx tsc -b` | 通过 |
| Lint | `npm run lint` | 0 warnings / 0 errors |
| 构建 | `npm run build` | 通过（单 chunk 555.51 kB，有体积提示） |
| 真实云端 | OSS / Paraformer / DeepSeek / 真实 E2E | Phase 5 历史记录为 PASSED；Final 环境无云端凭据，未重新执行 |
| 失败路径 | 格式错误、上传失败、ASR 失败、模型失败、停止轮询 | Phase 5 历史记录 PASSED |
| Mock E2E | 浏览器全流程 | Phase 5 历史记录 PASSED；Final 阶段以自动化测试复核 |

Final 阶段的最终回归结果见 `FINAL_ACCEPTANCE_REPORT.md`；更早的 OSS / SDK 修复记录见 `PHASE_FINAL_REPORT.md`。

---

## 13. 当前边界与后续规划

### 当前不做

- 登录、注册、权限与多租户
- 支付、订阅、额度计费
- Redis / Celery / 消息队列
- SSE / WebSocket 进度推送
- 视频画面理解、OCR、PPT 识别、Bilibili 解析（当前只做音轨提取）
- 课堂题目规则引擎的 Python 移植
- 云端删除笔记（当前删除仅移除本机列表）

### 已知限制

- 真实任务依赖外部云服务，现场演示受网络与额度影响；Mock 仅作为明确标注的备用演示。
- 前端笔记列表以本机缓存为主；跨浏览器查看后端已有笔记需要直接访问笔记 URL，列表同步留待后续版本。
- 大模型的整理质量与音频清晰度、课程结构相关；低质量输入会触发校验失败或产出较少内容。
- 音频单文件上限 2GB / 12 小时；视频入口默认 1GB / 4 小时，且只提取第一条音轨。无音轨视频会明确失败，不会伪造转写。
- 视频需要部署环境安装 FFmpeg / ffprobe；缺失时视频入口分别返回 503 `ffmpeg_not_available` / `ffprobe_not_available`，探测失败返回 422 `video_probe_failed`，音频入口不受影响。

### 下一步

1. 增加用户体系与云端笔记列表同步。
2. 任务队列化，支持并发与取消。
3. 笔记版本历史与多端编辑冲突处理。
4. 课堂题目与错题本、复习计划联动。
5. 在不牺牲真实性的前提下，增加更多学科模板与导出格式。

---

## 附：本地运行

```bash
# 后端（Linux / macOS）
cd backend
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.lock   # 固定版本（推荐）；升级时用 requirements.txt
cp .env.example .env          # 填密钥；不填也能启动，接口会返回 503
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 前端（真实模式，Linux / macOS）
cd ..
npm ci
printf 'VITE_API_BASE=http://127.0.0.1:8000/api/v1\nVITE_USE_MOCK=false\n' > .env.local
npm run dev

# 前端（Mock 模式）
# 删除 .env.local 或设置 VITE_USE_MOCK=true
npm run dev
```

Windows（PowerShell / CMD）：

> 先运行 `py -0p` 确认 Python 3.11+。如果 `python` 打开 Microsoft Store 或提示找不到 Python，说明它是商店占位符，请用 `py -3` 创建虚拟环境；无法激活时直接用 `.\.venv\Scripts\python.exe -m ...`。

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1       # 被策略拦截时先 Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python -m pip install -r requirements.lock
Copy-Item .env.example .env
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

cd ..
npm ci
@"
VITE_API_BASE=http://127.0.0.1:8000/api/v1
VITE_USE_MOCK=false
"@ | Set-Content -Encoding utf8 .env.local
npm run dev
```

CMD 下创建 `.env.local`：`(echo VITE_API_BASE=http://127.0.0.1:8000/api/v1& echo VITE_USE_MOCK=false)> .env.local`；
激活虚拟环境用 `.venv\Scripts\activate.bat`。

局域网 / 手机演示：后端保持 `--host 0.0.0.0`，`backend/.env` 的 `CORS_ORIGINS` 加入 `http://<电脑局域网IP>:5173`，
前端 `.env.local` 的 `VITE_API_BASE` 改成 `http://<电脑局域网IP>:8000/api/v1`（不能写 localhost），
手机访问 `http://<电脑局域网IP>:5173`。没有鉴权，仅限可信局域网。

- 前端：<http://localhost:5173>
- 后端健康检查：<http://localhost:8000/api/v1/health>
- Swagger：<http://localhost:8000/docs>