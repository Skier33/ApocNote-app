# ApocNote（启示录-课迹）后端（第三至第七阶段 + 视频模块 MVP）

> 原名 KNote（课迹），2026-11-29 起更名为 ApocNote（启示录-课迹）。

FastAPI + Pydantic v2 + SQLAlchemy + SQLite + 阿里云百炼通义千问 / DeepSeek + 私有 OSS + 百炼 Paraformer（华北2 北京）。
第三阶段完成：后端骨架、统一前后端契约、接入 Qwen、接入 DeepSeek、课堂文本 → 结构化笔记、结果存 SQLite、为前端接入留好接口。
第四阶段完成：浏览器音频上传经 FastAPI 写入私有 OSS（后端中转，不是前端直传）、Paraformer 异步转写、真实 `TranscribeResult` 映射、单一 `job_id` 的持久化任务链、课堂题目回写与真实进度轮询。
第五至第七阶段完成：真实云端闭环与失败恢复、Mock / 真实隔离、配置启动兼容、CORS / 局域网与依赖锁定。Final 阶段修复 OSS Bucket 三级域名归一化，确保 oss2 最终 URL 不出现双 Bucket。
视频模块 MVP（Final 后增量）新增 `POST /api/v1/asr/video`：FFmpeg 只提取第一条音轨为单声道 16kHz PCM WAV，随后完全复用现有 OSS → Paraformer → 笔记链路。

AI 提供商由 `AI_PROVIDER` 选择（`qwen` 默认 / `deepseek`），两个客户端同构，业务层只依赖 `AIClient` 协议。
**不含**：画面理解 / OCR / PPT 识别、Bilibili 解析、登录注册与权限、Redis / Celery、SSE 进度推送、任务取消、付费功能、新的 PDF 导出、把课堂题目规则引擎移植到 Python。

---

## 1. 目录结构

```
backend/
├── .env.example              # 环境变量样例（只有变量名与占位值）
├── .gitignore
├── requirements.txt          # 直接依赖范围
├── requirements.lock         # 完整锁定版本（含传递依赖）
├── pytest.ini
├── data/                     # SQLite 落盘位置（已 gitignore，不提交）
├── scripts/
│   ├── live_check.py         # 真实 Qwen / DeepSeek 验收脚本（无密钥时明确输出 SKIPPED）
│   ├── live_check_phase4.py  # 真实 OSS / Paraformer 验收脚本（无配置输出 SKIPPED）
│   └── fake_bailian.py       # 本地联调桩
└── app/
    ├── main.py               # create_app：CORS、异常处理、路由挂载、lifespan
    ├── config.py             # Settings（env / .env 读取，密钥只在环境里）
    ├── database.py           # Database：engine、sessionmaker、建表、连通性
    ├── deps.py               # 路由依赖：settings / db / 当前 AI 客户端
    ├── models/
    │   ├── db.py             # ORM：notes + jobs 表
    │   └── schemas.py        # 前后端数据契约（Pydantic）
    ├── routers/
    │   ├── health.py         # GET /api/v1/health（含 ai / oss / asr 配置状态）
    │   ├── notes.py          # POST /notes/generate、GET/PATCH /notes/{id}、GET /notes
    │   ├── asr.py            # POST /api/v1/asr（multipart → OSS → 提交 Paraformer）
    │   ├── video.py          # POST /api/v1/asr/video（视频 → FFmpeg 音轨 → 复用 ASR 链路）
    │   └── jobs.py           # GET /api/v1/jobs/{job_id}、GET /api/v1/jobs/{job_id}/transcript
    ├── services/
    │   ├── ai_client.py      # AIClient 协议 + build_ai_client（按 AI_PROVIDER 装配）
    │   ├── qwen_service.py   # 百炼调用（无任何 Mock 分支）
    │   ├── deepseek_service.py # DeepSeek 官方 API 调用（无任何 Mock 分支）
    │   ├── oss_service.py    # 私有桶上传、短期签名 URL、删除；密钥只从 settings 取
    │   ├── asr_service.py    # 百炼北京 Paraformer REST：提交 / 查询 / 结果映射
    │   ├── asr_pipeline.py   # 后台任务：OSS → 提交 ASR → 轮询 → 转写 → 清理临时对象
    │   ├── video_service.py  # FFmpeg 参数数组提取音轨、ffprobe 时长、临时文件清理
    │   ├── job_repository.py # SQLite job 持久化与状态迁移
    │   ├── llm_common.py     # 两个 AI 客户端共用的 JSON 解析
    │   ├── note_service.py   # 编排：生成 → 校验 → 落库；持久化读写
    │   ├── contract.py       # TS 可选字段清单：null → 字段整体不出现
    │   ├── proxy_env.py      # 读 HTTP(S)_PROXY / NO_PROXY，自己判断要不要走代理
    │   ├── quality.py        # id 补齐、公式引用修正、信息密度校验
    │   ├── job_store.py      # 内存任务状态（第三阶段兼容层）
    │   └── errors.py         # 统一异常与错误信封
    ├── prompts/note_prompt.py# 提示词、schema 说明、风格 / 详略指南
    └── tests/                # pytest（含手写中文课堂文本与 httpx 测试替身）
```

## 2. 运行（Linux / macOS）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate   # Python ≥ 3.11
python -m pip install -r requirements.lock            # 固定版本（推荐）
cp .env.example .env                                  # 填 AI Key；跑真实音频再加 OSS_* 与 BAILIAN_*
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- Swagger：<http://localhost:8000/docs>
- 健康检查：<http://localhost:8000/api/v1/health>

### Windows 启动（PowerShell / CMD）

需要 Python 3.11+；先 `py -0p` 确认版本。如果 `python` 打开 Microsoft Store 或提示找不到 Python，说明它是商店占位符：请用 `py -3` 创建虚拟环境，激活后执行 `python -m pip`；无法激活时直接用 `.\.venv\Scripts\python.exe -m ...`。

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
# 提示「禁止运行脚本」时，只对当前窗口放行：
# Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python -m pip install -r requirements.lock
Copy-Item .env.example .env
notepad .env
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```bat
cd backend
py -3 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.lock
copy .env.example .env
notepad .env
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`requirements.lock` 用于比赛提交和全新安装；`requirements.txt` 只作为依赖升级时的范围参考。激活虚拟环境后使用 `python -m pip` / `python -m uvicorn`，不依赖全局命令是否在 PATH。`python -m uvicorn` 不依赖 Scripts 目录是否在 PATH 中，Windows 上更稳。没有密钥也能启动：`/api/v1/health` 返回 `degraded`，生成 / 转写接口返回 503 与补齐指引。

**视频入口额外依赖系统 FFmpeg（含 ffprobe）**，不会由 pip 安装：

```bash
sudo apt-get install -y ffmpeg   # Debian / Ubuntu
brew install ffmpeg              # macOS
ffmpeg -version && ffprobe -version
```

路径规则（代码与文档一致）：默认 `FFMPEG_PATH=ffmpeg` 从 PATH 查找；绝对路径必须是真实可执行文件，ffprobe 取同目录（Windows 下 `ffmpeg.exe` → `ffprobe.exe`）；含目录分隔符的相对路径相对于工作目录，纯命令名才走 PATH。FFmpeg / ffprobe 任一缺失时 `POST /api/v1/asr/video` 分别返回 503 `ffmpeg_not_available` / `ffprobe_not_available`；ffprobe 无法取得有效时长时返回 422 `video_probe_failed`。音频入口完全不依赖这两个工具。

### 局域网 / 手机访问

1. 后端用 `--host 0.0.0.0` 启动（上面的命令已经是），手机才能连到电脑的 8000 端口。
2. 在 `backend/.env` 里把手机访问的**前端**地址加入 CORS，例如：
   `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://192.168.1.100:5173`
   `CORS_ORIGINS` 支持逗号分隔或 JSON 数组，空值回落 `localhost / 127.0.0.1:5173`；不支持 `*`。
3. 前端 `.env.local` 的 `VITE_API_BASE` 必须写电脑的局域网 IP（如 `http://192.168.1.100:8000/api/v1`），不能写 `localhost`。
4. Windows 防火墙需放行 Python 的「专用网络」入站；只建议在可信局域网演示，接口目前没有鉴权，不要暴露到公网。

### 切换 AI 提供商（Qwen / DeepSeek）

```bash
# 默认：通义千问
AI_PROVIDER=qwen
DASHSCOPE_API_KEY=sk-...

# 改用 DeepSeek：只改 provider 并填 DeepSeek 自己的 key
AI_PROVIDER=deepseek
DEEPSEEK_API_KEY=sk-...
```

两个提供商的客户端**互不串用密钥**：`AI_PROVIDER=deepseek` 时只读 `DEEPSEEK_API_KEY`，
即使本机还配着 `DASHSCOPE_API_KEY` 也不会拿它去请求 DeepSeek；反过来同理。
切换后重启服务即可，请求构造、校验、落库、错误信封和前端契约完全一致。

### 环境变量

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `AI_PROVIDER` | 否 | `qwen`（默认）或 `deepseek` |
| `DASHSCOPE_API_KEY` | qwen 时必填 | 百炼 API Key。**只从环境读取**，不进源码、不进日志、不进任何响应 |
| `DEEPSEEK_API_KEY` | deepseek 时必填 | DeepSeek API Key。同样只从环境 / `backend/.env` 读取 |
| `DASHSCOPE_BASE_URL` | 否 | 默认 `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| `DEEPSEEK_BASE_URL` | 否 | 默认 `https://api.deepseek.com`（官方 OpenAI 兼容端点前缀） |
| `QWEN_MODEL` | 否 | 默认 `qwen-plus`，可用 `qwen-max` / `qwen-turbo` 等 |
| `DEEPSEEK_MODEL` | 否 | 默认 `deepseek-flash`，可填 `deepseek-v4-pro`；留空回落默认值。`deepseek-chat` / `deepseek-reasoner` 已于 2026-07-24 下线 |
| `DATABASE_URL` | 否 | 默认 `sqlite:///./data/apocnote.db` |
| `CORS_ORIGINS` | 否 | 默认允许 `http://localhost:5173`、`http://127.0.0.1:5173` |
| `QWEN_TIMEOUT_SECONDS` / `QWEN_MAX_TOKENS` / `QWEN_TEMPERATURE` | 否 | Qwen 调用参数 |
| `DEEPSEEK_TIMEOUT_SECONDS` / `DEEPSEEK_MAX_TOKENS` / `DEEPSEEK_TEMPERATURE` | 否 | DeepSeek 调用参数（默认 120s / 8000 / 0.3） |
| `DEEPSEEK_THINKING` | 否 | `disabled`（默认，快、省 token、temperature 生效）/ `enabled`（思考模式，更慢更贵，建议调大 max_tokens） |
| `QWEN_REPAIR_RETRIES` / `DEEPSEEK_REPAIR_RETRIES` | 否 | 输出未通过校验时的「纠错重试」次数，默认各 1 |
| `MAX_TRANSCRIPT_CHARS` | 否 | 送进模型的转录上限，默认 24000 字 |
| `OSS_ACCESS_KEY_ID` / `OSS_ACCESS_KEY_SECRET` | 跑真实音频时必填 | 只放后端 env；绝不进前端、日志、响应或 Git |
| `OSS_ENDPOINT` | 跑真实音频时必填 | 按 Bucket 实际地域填写，独立于百炼地域。推荐地域域名 `https://oss-cn-beijing.aliyuncs.com`；也接受 Bucket 三级域名 `https://<bucket>.oss-cn-beijing.aliyuncs.com`，此时第一个子域名必须与 `OSS_BUCKET` 完全一致，后端会归一化为地域域名后再交给 OSS SDK，避免双 Bucket |
| `OSS_BUCKET` | 跑真实音频时必填 | 必须是**私有读** Bucket |
| `OSS_REGION` | 否 | 可留空由 Endpoint 推断；填写时必须与 Endpoint 地域一致（如 `cn-beijing`），后端创建 Bucket 与自检脚本都会校验 |
| `OSS_SIGNED_URL_TTL_SECONDS` | 否 | 提交 Paraformer 用的临时 GET URL 有效期，默认 900 秒 |
| `BAILIAN_API_KEY` | 跑真实音频时必填 | **华北2（北京）** 百炼 API Key，与 `DASHSCOPE_API_KEY` / `DEEPSEEK_API_KEY` 完全分开 |
| `BAILIAN_WORKSPACE_ID` | 跑真实音频时必填 | 百炼控制台业务空间 ID，用于专属域名 `https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com`；不提供示例值 |
| `BAILIAN_REGION` | 否 | 只支持 `cn-beijing`，填其他值启动即报错 |
| `PARAFORMER_MODEL` | 否 | 默认 `paraformer-v2` |
| `PARAFORMER_TIMEOUT_SECONDS` | 否 | 等待异步任务的总超时，默认 1800 秒 |
| `PARAFORMER_POLL_INTERVAL_SECONDS` | 否 | 轮询间隔，默认 5 秒（不会高频轰炸） |
| `PARAFORMER_LANGUAGE_HINTS` | 否 | 默认 `zh,en`；仅 `paraformer-v2` 发送该参数 |
| `PARAFORMER_DIARIZATION_ENABLED` | 否 | 默认 `true`，区分教师 / 学生发言（单声道有效） |
| `PARAFORMER_SPEAKER_COUNT` | 否 | 可选 2–100，留空自动判断 |
| `FFMPEG_PATH` | 否 | FFmpeg 可执行文件路径，默认 `ffmpeg`（从 PATH 查找）；绝对路径取同目录 ffprobe，含分隔符的相对路径相对于工作目录 |
| `VIDEO_MAX_FILE_MB` | 否 | 视频上传上限，默认 1024MB，范围 1–4096 |
| `VIDEO_MAX_DURATION_SECONDS` | 否 | 视频时长上限，默认 14400 秒（4 小时），范围 60–43200 |
| `VIDEO_FFMPEG_TIMEOUT_SECONDS` | 否 | 单次 FFmpeg 提取超时，默认 600 秒，范围 30–3600 |

未配置 OSS 时，`POST /api/v1/asr` 返回 **503 `oss_not_configured`**；未配置北京百炼 Key / Workspace ID 时返回 **503 `paraformer_not_configured`**——不会写本地假文件、不会伪造上传成功、也不会把另一地域或另一家的 Key 拿来顶替。音频格式 / 体积 / 时长在服务端重新校验，超限明确返回 413 / 415 / 422。视频入口同样要求 OSS / Paraformer 已配置，并额外要求系统 FFmpeg 与 ffprobe；只接受 MP4 / MOV / M4V / WEBM，默认 ≤1GB / 4 小时，且**只提取第一条音轨**。

未配置当前提供商的密钥时：`/health` 返回 `status=degraded`、`ai.configured=false`；
`POST /notes/generate` 返回 **503 `qwen_not_configured` / `deepseek_not_configured`**，明确提示缺哪个变量，
**绝不返回示例笔记冒充 AI 结果，也不会用另一家的密钥代替**。

### DeepSeek 接入要点（按官方文档核对，2026-11）

- 端点：`POST {DEEPSEEK_BASE_URL}/chat/completions`，请求头 `Authorization: Bearer $DEEPSEEK_API_KEY`；
- 结构化输出：`response_format={"type":"json_object"}`，提示词里本来就有 “JSON” 字样，满足官方要求；
- 思考模式：官方在不传 `thinking` 时**默认开启**；本项目在结构化抽取场景显式发送
  `"thinking": {"type":"disabled"}`（否则 temperature 不生效、token 更贵）。需要更强推理时设 `DEEPSEEK_THINKING=enabled`；
- 错误映射：401/403 → 鉴权，402 → 余额不足，429 → 限流，400/422 → 模型名 / 参数，5xx → 服务端异常；
- 输出异常：`finish_reason=length` 截断、`content_filter`、JSON 模式下内容被替换成空格、缺 `choices`，全部按
  `deepseek_output_invalid` 处理，可触发一次纠错重试；鉴权 / 余额 / 限流 / 网络错误不重试、不降级。

## 3. 前后端数据契约

契约来源是前端 `src/types/index.ts`，后端只是把它翻译成 Pydantic，没有改动前端类型。

命名规则（写死）：

1. **笔记族 JSON 一律 camelCase**：`ClassNote`、`NoteChapter`、`NoteBlock`、`KnowledgeItem`、`Formula`、`SolvedExample`、`Pitfall`、`TranscribeResult`、`GenerateNoteRequest`。
   Python 内部用 snake_case 字段名，靠 `CamelModel(alias_generator=to_camel, populate_by_name=True)` 在进出口转成驼峰，
   因此前端拿到响应可直接当 `ClassNote` 用，不需要任何映射层。请求体同时接受 camelCase 与 snake_case，方便联调。
2. **`ClassQuestion` 家族保持 snake_case**（`question_id` / `question_source` / `source_time` / `needs_review` …），
   与前端 `normalizeClassQuestions()` 的既有透传契约一致，不做驼峰转换；`answer` / `solution` 为 `null` 时原样保留。
3. 枚举字面量与前端完全一致：`style: standard|elegant|book|lively`、`mode: detailed|concise`、`status: idle|running|success|error`。
4. 时间戳 `createdAt` / `updatedAt` 是**毫秒**整数（与前端 `Date.now()` 同单位）；`lessonDate` 是 `YYYY-MM-DD`；`sourceTime` 是 `HH:MM:SS`。
5. 可选字段（TS 里写成 `field?: T` 的一切，如 `homework` / `transcript` / `source` / `detailOnly` / `heading` / `bullets` / `formulaRefs` / `hint` / `caption`）**没值时整体不出现**，
   不会返回 `null`——因为 `null` 不在 `T | undefined` 的类型范围内，`tsc --strict` 会直接报错。
   例外：`ClassQuestion.answer` / `solution` 的契约类型就是 `string | null`，为 `null` 时原样保留（第一阶段定的「课堂没给答案就不编造」）。
   这条规则由 `services/contract.py` 单点实现：`TS_OPTIONAL_FIELDS`（要省略）+ `NULLABLE_BY_CONTRACT`（要保留 null）两张清单，
   清单外的字段出现 null 时**按原样返回并打 warning**——不是「未知就删掉」，以免把真 bug 藏起来。
   入口是 `note_to_payload()`（笔记）与 `GET /jobs/{id}`（任务视图，`error?: string` / `noteId?: string` 同样要省略）；
   入库 JSON 与 HTTP 响应体走同一个 `note_to_payload()`，两者逐字节一致；路由显式返回 `JSONResponse`，
   不让 FastAPI 的 `response_model` 二次序列化把 `null` 补回去（`response_model` 仍保留，只用于 `/docs`）。
   `app/tests/test_null_contract.py` 会用 Pydantic 元数据反查响应模型：谁新加了可选字段却没进清单，测试直接失败。
6. 前端不传 `courseId` 时（当前 `useGeneration` 就是没传），后端用课程名生成**稳定**的 `course-<sha1前12位>`，
   保证同一门课多次生成在「我的课程」里聚到一起。

### 与前端 `httpAiService.ts` 的兼容性

现有骨架的调用路径是 `{VITE_API_BASE}/notes/generate` 等，所以只要：

```bash
# 前端 .env.local
VITE_USE_MOCK=false
VITE_API_BASE=http://localhost:8000/api/v1
# VITE_API_TOKEN= 后端本阶段未启用鉴权，留空即可
```

`generateNote()` 就能直接打到 `POST /api/v1/notes/generate`，**前端代码零改动**：

- `raw?: File` 经 `JSON.stringify` 自然消失，后端显式声明 `raw` 字段并忽略，避免 422；
- 后端响应就是 `ClassNote`，`useGeneration` 里 `storage.upsertNote(saved)` 照旧工作；
- 出错时后端只给统一信封 `{"error":{"code","message",…}}`，`httpAiService` 会把它包成 `ApiError`（同时带 `message` / `code` / `status` / `details`，原始异常留在 `error.cause`），
  页面拿到的是「`/notes/generate` 请求失败（503 qwen_not_configured）：未检测到 DASHSCOPE_API_KEY…」这样的完整提示，不再只剩一个状态码；
  响应不是约定结构（如网关返回 HTML）时保留状态码提示并附响应片段，连不上后端时单独提示检查后端是否启动与 `VITE_API_BASE`；
  错误信息里不出现密钥和请求头，`src/services/httpAiService.test.ts` 有专门的防泄露用例；
- Mock 模式不受影响：`VITE_USE_MOCK !== 'false'` 或没配 `VITE_API_BASE` 时仍走 `mockAiService`；
- `classQuestionService.ts` 的规则引擎、`normalizeClassQuestions()`、`classQuestionPrompt()` 全部保持原样，本阶段没有把它们搬到 Python。

## 4. 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/health` | 服务 / SQLite / AI / OSS / ASR 配置状态；只回密钥指纹，不回密钥、数据库路径或签名 URL |
| POST | `/api/v1/notes/generate` | 同步生成笔记，请求体 = `GenerateNoteRequest`，响应 = `ClassNote`，响应头 `X-ApocNote-Job-Id`；可带 `jobId` 推进任务阶段 |
| GET | `/api/v1/notes/{note_id}` | 从 SQLite 读取笔记 |
| PATCH | `/api/v1/notes/{note_id}` | 保存用户编辑（只覆盖提交字段）；可带 `classQuestions` 与 `jobId`，后者把任务标记为 `completed` |
| POST | `/api/v1/asr` | multipart `file` + `meta` + `hint`；校验后写私有 OSS、创建持久化任务、后台提交 Paraformer，快速返回 `{ jobId, status: "uploaded", message }` |
| POST | `/api/v1/asr/video` | multipart 同上；MP4 / MOV / M4V / WEBM 先由 ffprobe 核实时长、FFmpeg 提取音轨为 16kHz 单声道 WAV，再复用 `/asr` 的 OSS / Paraformer / 笔记链路 |
| GET | `/api/v1/jobs/{job_id}` | 持久化任务状态（阶段、进度、错误、`noteId`），前端每 2–3 秒轮询 |
| GET | `/api/v1/jobs/{job_id}/transcript` | 仅 ASR 成功后返回 `TranscribeResult`；未完成 409，失败按错误信封返回 |
| GET | `/api/v1/notes?limit=20` | 联调辅助：最近笔记摘要，不含正文 |

### 真实音频任务链

1. `POST /api/v1/asr` 校验扩展名 / MIME / 体积 / 时长（MP3、WAV、M4A、AAC、OGG、FLAC；≤2GB、≤12h），用随机安全 object key 写入私有 OSS，创建 `jobs` 记录并立即返回 `jobId`（状态 `uploaded`）。
2. FastAPI `BackgroundTasks` 在后台推进：`uploading_to_oss` → `submitting_asr` → `transcribing`。提交时生成短期签名 GET URL 给 Paraformer，绝不公开 Bucket，也不把签名 URL 写进日志。
3. 轮询百炼北京异步任务（默认 5 秒一次，总超时 1800 秒），校验 `task_status` 与 `subtasks[].subtask_status`，下载 `transcription_url` 的 JSON，按 `sentences[].begin_time/end_time`（毫秒 → 秒）与 `speaker_id` 映射成前端 `TranscribeResult`；不编造时间戳，也不丢弃合法分段。
4. 转写成功后后台删除 OSS 临时对象（删除失败只记日志，不把成功转写改成失败）；任务进入 `transcribing` 完成态，前端取转写后调用 `POST /notes/generate`（带 `jobId`）→ `extracting_questions`，前端抽题后 `PATCH /notes/{id}`（带 `classQuestions` + `jobId`）→ `completed`。
5. 服务重启时读取 `jobs` 表：已完成任务可继续查询；处于中间态且无法续跑的任务标记 `failed` 并写明原因，绝不把未完成任务显示成成功。任务状态全部落 SQLite，不使用 Redis / Celery。

### 视频任务链（MVP）

1. `POST /api/v1/asr/video` 先检查 OSS / 北京百炼 / FFmpeg / ffprobe 是否可用；不可用分别返回 503，不会降级成假任务。
2. 服务端按扩展名 + MIME + `meta` 声明大小 / 时长校验（MP4 / MOV / M4V / WEBM；默认 ≤1GB / ≤4h），把视频流式写入服务器临时目录（不写 OSS），再用 ffprobe 复核实际时长。**只有取得有限且大于 0 的时长才放行**：ffprobe 缺失 / 启动失败 / 超时 / 非零退出 / 空输出 / `NaN` / `Infinity` / 非数字都会明确失败（503 `ffprobe_not_available` 或 422 `video_probe_failed`），并在任何失败 / 超限 / 请求取消路径删除临时视频，绝不把探测失败当成 0 秒放行。
3. 后台任务把状态置为 `extracting_audio`，以参数数组调用 FFmpeg（不使用 `shell=True`）：
   `ffmpeg -hide_banner -loglevel error -nostdin -y -i <video> -map 0:a:0 -vn -ac 1 -ar 16000 -c:a pcm_s16le <temp.wav>`。
   无音轨 / 损坏 / 超时 / 无输出都会把任务明确置为 `failed`，错误码 `video_extract_failed`，不会伪造转写。
4. 提取成功后把 WAV 交给现有 `run_asr_job`，后续 OSS 上传、Paraformer 转写、笔记生成、课堂题目回写与音频任务完全一致；任务 `kind=video_note`。
5. 无论成功、失败、超时、取消还是异常，临时视频与临时 WAV 都会在 `finally` 中删除；原始视频不长期保存在 OSS。FFmpeg 提取按进程内信号量串行，避免多个大视频同时抢占 CPU / 磁盘。
6. FFmpeg 使用 asyncio 子进程执行；请求取消时先 `terminate`，5 秒内未退出再 `kill`，等待进程真正结束后才清理临时文件。POSIX 下临时目录 0700、临时文件 0600；Windows 跳过 chmod，使用系统临时目录的默认 ACL。
7. 若部署在反向代理（Nginx / Caddy 等）之后，代理层也必须设置请求体大小上限（至少不大于 `VIDEO_MAX_FILE_MB`），否则超大请求可能在到达 FastAPI 前就占满代理 / 临时磁盘。本项目不提供公网部署方案。

### 生成请求示例

```bash
curl -s -X POST http://localhost:8000/api/v1/notes/generate \
  -H 'Content-Type: application/json' \
  -d '{
    "courseName": "高中物理·选修 3-5",
    "courseId": "course-physics-3-5",
    "chapterLabel": "动量守恒定律",
    "style": "standard",
    "mode": "detailed",
    "transcript": {
      "text": "同学们好，今天我们讲动量守恒定律……",
      "duration": 500,
      "segments": [
        {"start": 0, "end": 26, "speaker": "教师", "text": "同学们好，今天我们讲动量守恒定律……"}
      ]
    }
  }'
```

`transcript` 是本阶段笔记内容的唯一来源，缺失或为空 → 422。

### 错误信封

```json
{"error": {"code": "qwen_auth_failed", "message": "通义千问鉴权失败：……", "path": "/api/v1/notes/generate", "details": {"upstreamStatus": 401}}}
```

| code | HTTP | 触发条件 |
| --- | --- | --- |
| `invalid_request` | 422 | 请求体不符合契约（缺 transcript、style 非法等） |
| `qwen_not_configured` | 503 | `AI_PROVIDER=qwen` 且没配 `DASHSCOPE_API_KEY` |
| `deepseek_not_configured` | 503 | `AI_PROVIDER=deepseek` 且没配 `DEEPSEEK_API_KEY` |
| `qwen_auth_failed` / `deepseek_auth_failed` | 502 | 上游 401 / 403（密钥无效、无权限、模型名不可用） |
| `deepseek_insufficient_balance` | 402 | DeepSeek 账户余额不足，需充值 |
| `qwen_rate_limited` / `deepseek_rate_limited` | 429 | 上游限流（有 `Retry-After` 时原样带回） |
| `qwen_timeout` / `deepseek_timeout` | 504 | 调用超时 |
| `qwen_proxy_error` / `deepseek_proxy_error` | 502 | 本机代理配置不可用（写法非法、SOCKS 缺 `socksio`），**请求没发出**，与密钥无关 |
| `qwen_upstream_error` / `deepseek_upstream_error` | 502 | 网络不可达、上游 4xx/5xx、服务端未完成生成 |
| `qwen_output_invalid` / `deepseek_output_invalid` | 502 | 输出不是 JSON / 顶层不是对象 / 未通过 Pydantic 校验（含纠错重试后仍失败） |
| `note_quality_rejected` | 502 | JSON 合法但质量不达标（章节过少、信息密度不足或简洁版过长） |
| `note_not_found` | 404 | 笔记不存在 |
| `invalid_note_payload` | 422 | 存储内容损坏，或编辑后的笔记不满足契约 |
| `unsupported_video_format` | 415 | 视频入口收到非 MP4 / MOV / M4V / WEBM，或 MIME 明显不是视频 |
| `video_file_too_large` | 413 | 声明大小或实际写入超过 `VIDEO_MAX_FILE_MB` |
| `video_too_long` | 422 | 声明时长或 ffprobe 实测时长超过 `VIDEO_MAX_DURATION_SECONDS` |
| `ffmpeg_not_available` | 503 | 部署环境没有 FFmpeg；音频入口不受影响 |
| `ffprobe_not_available` | 503 | 部署环境没有 ffprobe，无法核实视频时长；音频入口不受影响 |
| `video_probe_failed` | 422 | ffprobe 超时 / 非零退出 / 空输出 / NaN / Infinity / 非正数，无法取得有效时长 |
| `video_extract_failed` | 502 | 视频无音轨、损坏、FFmpeg 超时、取消或未产出有效 WAV |

上游错误（鉴权 / 余额 / 限流 / 超时 / 网络）**不做静默重试**；只有「输出形状或质量不合格」才会把错误原文退回模型重试一次
（`QWEN_REPAIR_RETRIES` / `DEEPSEEK_REPAIR_RETRIES`）。任何失败都不会写库、不会返回示例笔记。

### 出站代理与 NO_PROXY

Windows 上设过 `NO_PROXY=[::1]`（或本地代理工具写出的同类值）时，不同 httpx 版本对带方括号 IPv6 的处理并不一致。ApocNote 不把系统代理环境的解析权交给第三方库：

现在的做法（`services/proxy_env.py` + `qwen_service.py`）：

- 创建 `httpx.AsyncClient` 时一律 `trust_env=False`，**不让 httpx 去解析系统里的 `NO_PROXY`**；代理改由我们自己按目标地址判断（`resolve_proxy`）。
- 规则：`HTTPS_PROXY` 优先于 `HTTP_PROXY` 优先于 `ALL_PROXY`，同名小写变量优先；`NO_PROXY` 支持 `*`、前导点、域名后缀匹配、带端口的目标（`127.0.0.1:8000` 命中 `127.0.0.1`）；
  方括号 / 裸 IPv6（`[::1]`、`::1`）永不参与字符串比较、也永不导致异常；`localhost` / `127.0.0.1` / `::1` 这类本地目标始终直连。
- 公网目标该走代理时仍然走代理——本实现只接管代理判断，没有关掉用户的代理，也没有改任何系统级环境变量。
- 代理值本身写坏了（端口不是数字、`http://[::1` 括号没闭合、SOCKS 没装 `socksio`）时，归类为 `qwen_proxy_error`（502），
  错误信息明确写「这与 DASHSCOPE_API_KEY 无关」，原始异常留在 `__cause__`；不会伪装成鉴权失败或上游失败，也不会静默忽略代理。
- 测试只锁定 ApocNote 自己的行为（`[::1]` 不导致客户端构造失败、公网目标该走代理仍走、回环地址始终直连），不把任何 httpx 特定版本的异常行为当作契约；升级 httpx 不应导致代理测试失败。
- 排查时看 `/api/v1/health` 的 `qwen.baseUrl` 与日志里的「当前出站方式：直连 / 经代理 127.0.0.1:7890（不含账号口令）」。

## 5. 笔记质量约束

必须出现：课堂摘要 `summary`、关键词 `keywords`、章节划分 `chapters`、知识点 `knowledge`、公式 `formula`、课堂例题 `example`、易错点 `pitfall`、本节总结 `keyTakeaways`、课后作业 `homework`（课堂上没布置则为空 / 缺省）。

- 内容只能来自转录，禁止用常识补定义、补数据、补答案；例题必须同时有题干、≥1 步骤、课堂明确给出的答案，否则整题不收录（`SolvedExample` 校验器直接拒绝空答案）。
- 公式按老师原意写进 `display`，只允许前端 `src/utils/math.tsx` 支持的受限记法：`^{}`、`_{}`、`\frac{a}{b}`、`\sqrt{x}`、`\times \cdot \approx`。
- `style` 决定行文气质（standard 平实 / elegant 雅致 / book 教材化 / lively 口语化），`mode` 决定信息密度：
  - `detailed`：正文 ≥500 字、≥2 章节；`concise`：正文 ≥150 字且 ≤1500 字、≥1 章节；
  - **短时讲解例外**：字数下限 = `min(模式基准, max(绝对底线 120/60, 转录字数 × 0.6))`，转录不足 400 字时章节下限降到 1。
    这样一段 146 字的课堂文本可以只写出约 380 字的忠实笔记而过审，不必为了凑 500 字去编造——
    「不编造」的优先级高于字数下限。正常长度的一节课（≥1500 字）仍然要求完整的 500 / 150 字标准，标准没有降低。
  - 提示词里的长度说明与后端校验取自同一套常量（`density_floor()`），不会出现「模型按 600 字硬凑、后端按 500 字卡」的错位。
  不达标即 `note_quality_rejected`，不允许「两种模式产出同一份东西」，也不允许只交两句话。
- **课堂题目**：规则引擎仍保留在前端 `classQuestionService.ts`（按任务要求不移植到 Python）。第四阶段真实链路把 Paraformer 的真实分段交给前端 `extractQuestionsFromTranscript()`，结果经 `PATCH /notes/{id}` 的 `classQuestions` 回写；无题时回写 `[]`，阅读器不渲染模块。后端不根据摘要反推题目，也不生成 AI 自编题。

## 6. SQLite

`notes` 表：`id`(PK) / `course_id` / `course_name` / `title` / `style` / `mode` / `lesson_date` / `note_json` / `created_at` / `updated_at`，
笔记整体以 camelCase JSON 存 `note_json`，按 `course` 与 `updated_at` 建索引。服务重启后数据仍在，`GET /notes/{id}` 可读回。

`jobs` 表（第四阶段）：`job_id`(PK) / `status` / `current_stage` / `progress` / `stage_percent` / `original_filename` / `file_size` / `file_type` /
`oss_object_key` / `asr_task_id` / `transcript` / `note_id` / `error_code` / `error_message` / `created_at` / `updated_at`。
状态限定为 `uploaded / extracting_audio / uploading_to_oss / submitting_asr / transcribing / generating_note / extracting_questions / completed / failed`，
每次迁移都落库；转写全文只在成功后写入，原音频不落本地磁盘。视频任务的原始视频只写服务器临时目录，提取完成后立即删除，不进入 `jobs` 表也不进 OSS。建表复用 `database.py` 的既有初始化流程。

数据库文件（`*.db`、`backend/data/`）已在 `.gitignore` 中，不会进 Git。

## 7. 测试

```bash
cd backend && python -m pytest        # 280 collected / 277 passed / 3 skipped（3 项为本机无 FFmpeg 的真实提取用例）
```

- `app/tests/conftest.py` 里有一段**手写的中文课堂转录**（动量守恒定律，15 个分段）与结构完整的模型输出替身；
  另有一段 146 字的「高等数学 · 函数的极限」短时转录样本（`test_generate.py::SHORT_GAOSHU_BODY`），
  专门盯住「课堂只讲这么点，模型不许编到 500 字」这条；
- 替身是 `httpx.MockTransport`，**只在 pytest 进程内生效**，用来在没有密钥的环境下验证
  「请求构造 → JSON 解析 → Pydantic 校验 → 密度校验 → 落库 / 重启读取 / PATCH」整条链路；
- `test_config.py` 直接以 `.env.example` 加载配置，覆盖 CORS / 语言提示的逗号分隔、JSON 数组、空值默认、去重、进程环境优先与错误提示；
  `test_cors.py` 覆盖本机来源放行、未配置局域网来源拒绝、预检返回与禁止 `*`；`test_oss_endpoint.py` 覆盖标准 Endpoint、Bucket 三级域名归一化、内网域名、上海误配拒绝、自定义域名跳过，并用 oss2 `_make_url()` 断言最终 URL host 不存在双 Bucket；
- `test_deepseek.py`（36 个）：环境变量 / `.env` / 默认值（`deepseek-flash`、官方 base URL、`thinking=disabled`）、
  `AI_PROVIDER` 切换与两家密钥互不串用、官方请求形状（Bearer / `response_format` / `thinking` / `stream`）、
  未配置 503 + 零请求零写入、401/403/402/429/500/400/422 映射、超时 / 网络 / 代理错误、
  非 JSON / 空白内容 / 截断 / `content_filter` / 缺 `choices` / schema 违规、成功路径 SQLite 存读 + PATCH、health / root；
- 契约结构测试 `test_generate.py::test_http_json_never_puts_null_into_ts_optional_fields` 会递归扫响应体，
  确保 TS 可选字段不会收到 `null`（等价于 `tsc --strict` 的结构探针，0 报错）；
- `test_null_contract.py`（8 个）：从 Pydantic 元数据反查响应模型的可选项，新加可选字段没进 `contract.py` 清单就失败；
  另覆盖 null vs 缺失、深层嵌套、契约内 null 保留、清单外 null 原样返回、`/notes` 主字段仍在、`/jobs` 省略 `noteId`；
- `test_proxy_env.py`（28 个）：钉住 httpx 0.28.1 的 `[::1]` 解析缺陷，覆盖 `NO_PROXY` 缺失 / 空 / `localhost` / `127.0.0.1` / `::1` / `[::1]` / 大小写并存，
  以及坏代理写法必须归类为 `qwen_proxy_error`（不是鉴权错误）；DeepSeek 复用同一套代理解析；
- `test_config.py`（14 个）：`进程 env > .env > 默认值` 的优先级、`.env.example` 里没有真实密钥、`/health` 只出指纹、
  生产装配的客户端没有测试 transport、以及无密钥时 `live_check.py` 在 qwen / deepseek 两种 provider 下都必须输出 `SKIPPED`；
- `test_phase4_asr.py`（25 个）：OSS 未配置 / 上传失败 / 签名 URL、Paraformer 提交请求形状（专属域名、Bearer、`X-DashScope-Async`、`timestamp_alignment_enabled`、`language_hints` 仅 v2）、
  查询状态 `PENDING/RUNNING/SUCCEEDED/FAILED`、`subtask_status` 失败、超时 / 限流 / 畸形响应、毫秒→秒与 `speaker_id` 映射、任务状态迁移与落库、重启恢复、
  `/asr` 格式 / 体积 / 时长 / 空文件校验、`/jobs/{id}/transcript` 未完成 409、`PATCH` 回写 `classQuestions` 完成链路、错误信封与密钥 / 签名 URL 防泄露；
- `test_video.py`（53 collected / 50 passed / 3 skipped）：视频扩展名 / MIME / kind / 声明大小 / 声明时长校验，`video_content_type` 回退；真实 FFmpeg 提取（本机缺失自动 skip）验证单声道 16kHz 16-bit WAV，且能覆盖 0600 占位文件，无音轨视频明确失败；
  ffprobe 缺失 / 启动失败 / 超时 / 非零退出 / 空输出 / NaN / Infinity / 0 / 非数字全部失败关闭，Windows `ffmpeg.exe` → `ffprobe.exe` 路径推导；FFmpeg 缺失 / 超时 / 非零退出 / 无输出分别映射为 `ffmpeg_not_available` / `video_extract_failed`，错误信息不含 stderr；
  `POST /asr/video` 成功时 OSS 只收到 WAV、任务进入 `generating_note` 且可读回真实转写；探测失败不创建任务、不上传 OSS、临时视频清理；
  非法格式 415、声明 / 实际超限 413、ffprobe 实测时长超限 422、空文件 422、OSS / Paraformer 未配置 503；提取失败与超时后任务 `failed` 且临时视频 / WAV 全部清理；
  通用异常不泄露 `/tmp` 或 Windows 路径；取消时先终止 FFmpeg 子进程并等待退出，任务标记 `job_cancelled`；重启后 `extracting_audio` 任务明确 `failed`；
- `test_security.py`（4 个）：全局未处理异常只返回固定中文（不含异常类型 / 原文 / 路径 / 密钥），ASR 流水线与笔记生成的兜底异常同样脱敏，`GET /health` 不返回数据库绝对路径；
- 生产代码 `qwen_service.py` / `deepseek_service.py` 里都没有任何 Mock 分支，`create_app()` 不传 transport 就走真实网络；OSS / ASR 同理，测试通过注入替身而不是改生产分支；
- 真实密钥下的验证请用：

```bash
cd backend
cp .env.example .env        # 填入 DASHSCOPE_API_KEY 或 DEEPSEEK_API_KEY
AI_PROVIDER=qwen            # 或 deepseek
python scripts/live_check.py
```

脚本按「先最小真实请求，再跑一遍业务链路」的顺序输出，退出码即结论：

| 退出码 | 输出 | 含义 |
| --- | --- | --- |
| 0 | `REAL_AI_TEST=PASSED` | 真实密钥被上游接受，生成链路 + 契约 + SQLite + PATCH + 404 + 任务状态全部通过 |
| 1 | `REAL_AI_TEST=FAILED` | 某一步失败，会打印后端给的具体原因（`code` / HTTP / message） |
| 3 | `REAL_AI_TEST=SKIPPED`<br>`PROVIDER=qwen\|deepseek`<br>`REASON=..._NOT_CONFIGURED` | 没配当前提供商的密钥，**什么都没验证**，不是通过 |

- 脚本不生成、不猜测、不从别处搜索密钥；打印的密钥信息只有 `sha256:` 前 12 位指纹；
- 与正式接口同一套配置（`get_settings()`）与同一套服务逻辑（`build_ai_client()` / `create_app`，不注入测试 transport）；
- 笔记链路只写隔离库 `backend/data/live_check.db`，跑完（含失败中途退出）默认删除，绝不读写正式的 `data/apocnote.db`；
- `--skip-note-flow` 只发一次最小请求（省额度），`--keep-db` 保留隔离库便于排查；
- 没有真实 key 时，可用 `scripts/fake_bailian.py` 本地桩验证「生产代码路径能跑通」（Qwen / DeepSeek 两个端点都提供），
  但脚本会打印 `[warn] 请求地址指向本机`：**这只代表链路通，不代表真实模型可用，不能当作真实调用成功**。

### 第四阶段真实云服务自检

```bash
cd backend
cp .env.example .env        # 填 OSS_* / BAILIAN_API_KEY / BAILIAN_WORKSPACE_ID
python scripts/live_check_phase4.py                  # OSS 用合成 0.2s WAV 验证上传 / 签名 GET / 删除
python scripts/live_check_phase4.py --audio 课堂.mp3  # 额外跑真实 Paraformer 提交 / 轮询 / 下载 / 映射
```

输出两行独立结论：

| 输出 | 含义 |
| --- | --- |
| `REAL_OSS_TEST=PASSED` / `FAILED` / `SKIPPED` | 私有桶上传、短期签名 URL 读取、删除是否通过；缺 `OSS_ACCESS_KEY_ID` 等配置时为 `SKIPPED` |
| `REAL_PARAFORMER_TEST=PASSED` / `FAILED` / `SKIPPED` | 北京 Paraformer 真实任务是否成功并映射出转写；缺 `BAILIAN_API_KEY` / `BAILIAN_WORKSPACE_ID` 或没给 `--audio` 时为 `SKIPPED` |

退出码 0 表示两项都 PASSED，1 表示有 FAILED，3 表示至少一项 SKIPPED。脚本只打印配置是否存在与 `sha256` 指纹，不打印 Key、不打印完整签名 URL；查询方法以官方 DashScope SDK 2.1.2 为准（REST 文档与 SDK 在查询动词上存在差异，代码注释已记录）。
**SKIPPED 不是 PASSED**：没有真实凭据时不会伪造成功结果，也不会上传任何内置示例音频。

## 8. 安全

- 密钥只来自环境变量 / `backend/.env`（已 gitignore），代码里没有任何真实密钥；
- `DASHSCOPE_API_KEY` / `DEEPSEEK_API_KEY` / `BAILIAN_API_KEY` / `OSS_ACCESS_KEY_SECRET` 彼此隔离，切换提供商或音频链路不会误用另一套凭据；
- 响应体、日志、`/health` 都不出现密钥原文，只给 `sha256:` 前 12 位指纹便于确认「读到了哪把 key」；
- OSS Bucket 私有读：音频只通过短期签名 GET URL 交给 Paraformer，签名 URL 不落日志、不返回前端；转写成功后删除临时对象，删除失败只记日志；
- 上传文件用随机安全 object key，不信任客户端文件名；服务端重新校验扩展名 / MIME / 体积 / 时长；原音频不写本地磁盘、不进 Git；转写只保存任务所需的文本与时间戳；
- 视频文件使用随机临时文件名，路径不出现在响应里；FFmpeg 以参数数组调用（不使用 `shell=True`），失败只记录截断后的 stderr，返回给前端的是固定可操作提示；原始视频不进 OSS、不长期落盘，成功 / 失败 / 超时都会删除；
- CORS 只放行配置里的来源，默认开发地址 5173；本阶段没有鉴权，所以生产部署前必须加反代 / Token 校验；
- 转录内容只进入模型请求，不落盘到日志（日志只记 token 数、章节数、字数）；
- 代理配置**只读不写**：后端不修改任何系统级环境变量、不替用户关闭代理，`describe_proxy()` 输出前会剥掉代理里的 `user:pass@`。

## 9. 后续阶段预留

1. `POST /api/v1/questions/class`：目前规则引擎按任务要求保留在前端，若后续要服务端化，需把 `extractQuestionsFromTranscript()` 同等校验迁到 Python；
2. SSE 任务推送、任务取消接口、Redis / Celery 队列化（当前是 SQLite 持久化 + BackgroundTasks，单机足够）；
3. OSS 生命周期规则自动清理更长时间的历史对象、直传预签名 `PUT`（当前是后端中转上传）；
4. `VITE_API_TOKEN` 鉴权、账号体系、生产部署的密钥托管（KMS / Secrets Manager）、配额与限流、结构化日志脱敏；
5. 视频画面理解 / OCR / PPT 识别、Bilibili 等视频网站解析——本阶段明确不做；当前 MVP 只提取音轨，音频质量与时长仍受 Paraformer 2GB / 12 小时限制（视频入口更早限制为 1GB / 4 小时）。
