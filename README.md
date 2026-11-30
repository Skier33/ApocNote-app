# ApocNote（启示录-课迹）· 比赛提交版（Final Release + 视频模块）

> 原名 KNote（课迹），2026-11-29 起更名为 ApocNote（启示录-课迹）。历史报告与历史压缩包保留原名。

面向大学生的 AI 课堂笔记平台：把一段课堂录音 / 录屏，整理成可复习、可刷题的结构化学习笔记。

第一阶段是**纯前端演示版**：页面里的 AI 结果来自 Mock 服务，但服务层已按真实接口形状抽象好。
第二阶段新增了 `backend/`（FastAPI + 阿里云百炼通义千问 + SQLite），`POST /api/v1/notes/generate`
会用真实大模型把课堂转录文本整理成 `ClassNote` 并存库，详见 [backend/README.md](backend/README.md)。
**第三阶段新增 DeepSeek 接入**：后端通过 `AI_PROVIDER=qwen|deepseek` 选择提供商，两个客户端同构，
默认仍是 `qwen`；填好 `DEEPSEEK_API_KEY` 并切到 `deepseek` 即可用官方 OpenAI 兼容接口生成笔记。
**第四阶段打通真实课堂音频链路**：浏览器先把音频上传到 FastAPI，由后端校验后写入私有 OSS（不是浏览器直传 OSS），再由华北2（北京）百炼 **Paraformer** 异步转写，
转写完成后让 Qwen / DeepSeek 生成笔记、在前端用真实分段抽出课堂题目并回写，整条链路共用一个持久化 `job_id`，
进度按服务端真实状态轮询展示（`POST /api/v1/asr` → `GET /api/v1/jobs/{id}` → `GET /api/v1/jobs/{id}/transcript`）。
前端仍默认走 Mock（`VITE_USE_MOCK` 未显式设为 `false` 时），配置 `VITE_API_BASE` 即可切到真实后端；Mock 的逐字转写与百分比动画保持原样，真实模式不再使用任何假进度。
其中「课堂例题与习题」模块里没有一道题是写死的：`data/transcripts.ts` 只提供模拟 ASR 转录稿，卡片全部由 `services/classQuestionService` 从这些文字现场识别出来（确定性规则引擎 + 真实 API 用的 JSON 校验），换成真实 LLM 后同一套校验继续兜底；后端本阶段没有把这套规则搬到 Python，`classQuestions` 一律返回空数组。

**第五阶段完成真实业务闭环与 MVP 稳定性**：一条真实 3 分 30 秒课堂音频已通过浏览器从前端完整跑通
「上传 → 私有 OSS 临时对象 → 北京 Paraformer 转写（772 字 / 40 段 / 2 个说话人）→ DeepSeek 结构化笔记 →
真实转录题目识别 → PATCH 回写 → 阅读器展示 → 编辑保存 → 刷新 / 清缓存 / 后端重启后恢复 → PDF」。
同时补上了四类稳定性约束：同一 `jobId` 重复生成笔记时服务端直接复用已存笔记（幂等）、上传按钮同步提交锁防连点、
真实任务状态显示到「课堂题目提取中」而不是笼统的生成中、阅读器本地无缓存时会按 `noteId` 从后端 SQLite 回读。
真实 1.m4a 中只有「理解吗 / 是不是」这类设问，没有完整习题，因此真实识别结果为 0、题目模块按规则隐藏；
Mock 转录稿包含真实例题，可在 Mock 演示中看到非空题目模块（两条链路严格隔离）。完整的验收证据见 `PHASE5_REPORT.md`。

**第六阶段完成比赛最终打磨**：真实 / Mock 数据边界进一步收紧（真实模式清理示例笔记与题目、保留真实笔记与待恢复任务；Mock 模式不混入真实笔记），真实模式首页、侧边栏、课程、题库、阅读器文案与功能入口按真实能力调整，题库页不再调用不存在的批量出题接口，并在课堂没有题目时明确展示 0 道而不是编题。新增比赛材料：[DEMO_GUIDE.md](DEMO_GUIDE.md)、[PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md)、[PRESENTATION_SCRIPT.md](PRESENTATION_SCRIPT.md)、[PHASE6_REPORT.md](PHASE6_REPORT.md)。

**第七阶段完成安装兼容性与最终稳定性修复**：修复 `.env.example` 直接启动时的 P0 配置解析错误（CORS / 语言提示支持逗号分隔与 JSON 数组，错误信息指明字段），补充 CORS 局域网策略、Windows PowerShell / CMD 启动步骤与手机同 Wi-Fi 演示说明；侧边栏与首页改为读取 `/api/v1/health`，AI 提供商名称与配置状态不再写死；OSS Endpoint 支持标准域名与 Bucket 三级域名并校验地域一致；`purgeDemoData` / 种子数据保留真实笔记、自定义课程与用户设置；新增顶层 ErrorBoundary；后端提供 `requirements.lock` 固定版本并修正代理测试对 httpx 版本细节的依赖。测试与打包记录见 [PHASE7_REPORT.md](PHASE7_REPORT.md)。

**Final 阶段修复 OSS Bucket 三级域名的双 Bucket URL**：业务上传与自检脚本统一通过 `normalize_oss_endpoint()` 把 `<bucket>.oss-cn-beijing.aliyuncs.com` 还原为地域 Endpoint，再用 oss2 `_make_url()` 集成测试锁定最终 URL host；Bucket 前缀与 `OSS_BUCKET` 不一致时明确报配置错误。同步修正 Windows 命令为 `requirements.lock`、补充 Linux / macOS 标签、清理首页 / 侧边栏的虚构身份文案，并统一 DEMO_GUIDE 的虚拟环境说明。完整记录见 [PHASE_FINAL_REPORT.md](PHASE_FINAL_REPORT.md)。

**视频模块 MVP（Final 后增量）**：上传页新增「课堂视频」入口，支持 MP4 / MOV / M4V / WEBM（≤1GB / 4 小时）。后端用 FFmpeg 以参数数组方式提取第一条音轨为单声道 16kHz PCM WAV，再复用原有 OSS → Paraformer → 笔记 → 课堂题目的同一条任务链；新增任务状态 `extracting_audio`，前端如实展示「视频音轨提取中」。只做音轨提取，**不做画面理解、OCR、PPT 识别或 Bilibili 解析**，原始视频不长期写入 OSS。视频模块**不是播放器**：没有视频播放 / 回放 / 保存功能，笔记里的时间戳按钮仍是预留接口。服务端必须先用 ffprobe 取得有效时长：FFmpeg / ffprobe 缺失分别返回 503 `ffmpeg_not_available` / `ffprobe_not_available`，探测失败或时长非法返回 422 `video_probe_failed`，都不会放行视频任务；音频入口不受影响。Mock 模式仍使用独立模拟数据，UI 明确标注「Mock 演示，不会真实提取视频音轨」。最终验收记录见 [FINAL_ACCEPTANCE_REPORT.md](FINAL_ACCEPTANCE_REPORT.md)，参赛前人工待办见 [PRE_SUBMISSION_CHECKLIST.md](PRE_SUBMISSION_CHECKLIST.md)。

## 项目解决的问题

课堂录音和录屏信息密度低，课后回听、整理重点和找题目都很耗时；现有录音转写工具通常只给一整段文字，缺少章节、公式、例题、易错点和可复习的题目结构。ApocNote 把「课堂音频 / 视频 → 转写 → 结构化笔记 → 课堂题目 → 阅读 / 编辑 / PDF」串成一条可复现的链路，所有笔记内容都来自本次课堂转录，找不到题目时返回空数组，不用示例数据或 AI 自编题冒充结果。

## 核心功能

- 课堂音频上传（MP3 / WAV / M4A / AAC / OGG / FLAC）与课堂视频上传（MP4 / MOV / M4V / WEBM，只提取第一条音轨）。
- 阿里云百炼 Paraformer 真实转写，保留分段、时间戳与说话人；视频任务复用同一条 ASR 链路。
- 通义千问 / DeepSeek 生成结构化课堂笔记：摘要、章节、知识点、公式、例题、易错点、本节总结。
- 基于真实转录的课堂题目识别与回写；没有题目时不渲染模块，不编造题目。
- 笔记阅读器、四种风格切换、详细 / 简洁模式、编辑保存、浏览器打印导出 PDF。
- Mock / Real 双模式：Mock 不依赖任何云端密钥，可完整演示；Real 只从后端环境变量读取密钥。

## 技术栈

| 模块 | 技术 |
| --- | --- |
| 前端 | React 19 + TypeScript + Vite + Tailwind CSS |
| 后端 | Python 3.11+ / FastAPI + Pydantic v2 + SQLAlchemy |
| 数据库 | SQLite（任务与笔记持久化） |
| 对象存储 | 阿里云 OSS 私有桶（短期签名 URL，不长期保存视频原文件） |
| 语音识别 | 阿里云百炼 Paraformer（华北2 北京） |
| AI 笔记 | 通义千问 / DeepSeek（OpenAI 兼容接口） |
| 视频处理 | FFmpeg + ffprobe（系统依赖，只提取音轨） |
| 测试 | pytest + Vitest + TypeScript + Oxlint |

## 处理流程

音频：浏览器上传 → FastAPI 校验格式 / 体积 / 时长 → 私有 OSS 临时对象 → Paraformer 异步转写 → 结构化笔记 → 前端基于真实分段识别课堂题目 → PATCH 回写 → 阅读器 / 编辑 / PDF。

视频：浏览器上传 → 服务端校验扩展名 / 体积 / 声明时长 → ffprobe 读取真实时长（失败即拒绝）→ FFmpeg 提取第一条音轨为单声道 16kHz PCM WAV → 复用上面的 OSS → Paraformer → 笔记 → 题目 → 阅读器链路。视频原文件只写服务器临时目录，成功 / 失败 / 超时 / 取消后删除，不进入 OSS，也不做画面理解、OCR 或字幕识别。

## 运行

### 前端

```bash
npm ci             # 按 package-lock.json 安装（推荐）；需要更新依赖时用 npm install
npm run dev        # 开发服务器，默认 http://localhost:5173（已监听 0.0.0.0，可局域网访问）
npm run build      # 生产构建，输出 dist/
npm run preview    # 预览构建产物
npm run lint       # Oxlint 检查
npm test           # Vitest 单元测试（126 项 / 10 个文件：真实任务编排 17 + ASR 接口 10 + 课堂题目识别 31 + 文件校验 27 + 后端错误处理 11 + Mock/真实切换 4 + 后端健康状态 11 + 存储隔离 8 + ErrorBoundary 5 + PDF 导出 2）
npx tsc -b         # 类型检查
```

`npm run build` 目前会提示单个 chunk 约 555.51 kB 超过 500 kB 建议值：构建本身成功，拆分（manualChunks / 路由懒加载）按阶段安排留到后续处理，本阶段只记录。

### 后端（第三至第七阶段，Linux / macOS）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate   # Python ≥ 3.11
python -m pip install -r requirements.lock   # 固定版本（推荐）；升级依赖时用 requirements.txt
cp .env.example .env        # AI：DASHSCOPE_API_KEY 或 DEEPSEEK_API_KEY；音频：OSS_* 与 BAILIAN_API_KEY / BAILIAN_WORKSPACE_ID
python -m uvicorn app.main:app --reload --port 8000   # Swagger: http://localhost:8000/docs
python -m pytest            # 280 项后端测试（277 passed / 3 skipped：无 FFmpeg 时真实提取用例按环境跳过）
python scripts/live_check_phase4.py --audio /path/to/classroom.m4a  # OSS / Paraformer 真实联通自检；缺配置输出 SKIPPED（退出码 3）
```

视频入口还需要系统安装 **FFmpeg（含 ffprobe）**；这是系统依赖，`pip install` 不会安装。默认 `FFMPEG_PATH=ffmpeg` 从 PATH 查找；填写绝对路径时 ffprobe 取同目录（Windows 支持 `ffmpeg.exe` → `ffprobe.exe`）；含目录分隔符的相对路径相对工作目录。任一工具缺失或 ffprobe 探测失败时，视频接口明确返回 503 / 422，音频链路照常可用。

```bash
# Debian / Ubuntu
sudo apt-get install -y ffmpeg
# macOS（Homebrew）
brew install ffmpeg
ffmpeg -version && ffprobe -version   # 确认两个命令都存在
```

前端切到真实后端：新建 `.env.local` 写入

```bash
VITE_USE_MOCK=false
VITE_API_BASE=http://localhost:8000/api/v1
# 可选：真实任务轮询间隔 / 超时（毫秒 / 秒），默认 2500ms 与 3600s
# VITE_JOB_POLL_INTERVAL_MS=2500
# VITE_JOB_TIMEOUT_SECONDS=3600
```

未配置当前提供商的密钥时，`/health` 返回 `degraded`，生成接口返回 **503 `qwen_not_configured` / `deepseek_not_configured`** 并给出补齐指引——后端不会拿示例数据冒充 AI 结果，也不会用另一家的密钥顶包。未配置 OSS 或百炼北京空间时，ASR 接口返回 **503 `oss_not_configured` / `paraformer_not_configured`**，同样不会伪造上传或转写结果。

**当前真实后端的可用边界**：第五阶段已在真实云端复核「本地音频 → 私有 OSS → Paraformer 异步转写 → 真实分段 → DeepSeek 笔记 → 前端课堂题目抽取 → PATCH 回写 → 阅读器 / 编辑 / 重启恢复」全链路，`REAL_OSS_TEST=PASSED`、`REAL_PARAFORMER_TEST=PASSED`、`REAL_AI_TEST=PASSED`、`REAL_E2E_TEST=PASSED`。交付压缩包不包含任何真实密钥或 `.env`；部署者必须自行填写北京地域的百炼 Key / Workspace ID、OSS 与所选 AI 提供商的密钥，再跑 `scripts/live_check_phase4.py` 与 `scripts/live_check.py` 复核。缺少配置时相关接口返回 503 与补齐指引，不会用示例数据或另一家密钥顶包。

首次以 Mock 模式打开会自动向 LocalStorage 播种演示数据（5 份笔记、6 门课程、题库样例），命名空间 `apocnote.v1.*`（由旧版 `knote.v1.*` 更名，旧命名空间数据不再读取）；**真实模式不会播种示例数据**，启动时会清理本机残留的 Mock 笔记 / 题目 / 任务，只保留真实 `note_*` 笔记与已提交任务。
清空数据：浏览器控制台执行 `Object.keys(localStorage).filter(k => k.startsWith('apocnote.v1')).forEach(k => localStorage.removeItem(k))` 后刷新。

### Windows（PowerShell / CMD）

要求：Python 3.11+（推荐 3.12）、Node.js 20+。先用 `py -0p` 查看本机已安装的 Python，`python --version` / `node --version` 确认版本。如果 `python` 打开 Microsoft Store 或提示找不到 Python，说明它是商店占位符：请改用 `py -3` 创建虚拟环境，激活后用 `python -m pip`；无法激活时直接调用 `.\.venv\Scripts\python.exe -m ...`，不要依赖商店占位符。

PowerShell：

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
# 如果提示「禁止运行脚本」，只对当前窗口临时放行：
# Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
python -m pip install -r requirements.lock
Copy-Item .env.example .env
notepad .env                 # 填密钥；没有密钥也能启动，接口会如实返回 503
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

CMD：

```bat
cd backend
py -3 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.lock
copy .env.example .env
notepad .env
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`requirements.lock` 用于比赛提交和全新安装；`requirements.txt` 只是依赖升级时参考的范围约束文件。激活虚拟环境后使用 `python -m pip` / `python -m uvicorn`，不要依赖全局 `pip` / `uvicorn` 是否在 PATH。

前端（PowerShell；CMD 见下方 `set` 写法）：

```powershell
cd ..
npm ci
@"
VITE_USE_MOCK=false
VITE_API_BASE=http://localhost:8000/api/v1
"@ | Set-Content -Encoding utf8 .env.local
npm run dev
```

CMD 写前端环境变量：`(echo VITE_USE_MOCK=false& echo VITE_API_BASE=http://localhost:8000/api/v1)> .env.local`。

Windows 注意：

- `.env` / `.env.local` 不要提交，仓库已用 `.gitignore` 排除。
- 若 `uvicorn` 提示找不到命令，用 `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`。
- 防火墙弹窗选择「专用网络」允许；公司/学校网络若隔离了设备互访，手机可能仍打不开，改用热点或本机演示。
- 需要固定依赖版本时使用 `python -m pip install -r requirements.lock`（比赛提交 / 全新安装推荐，与 `requirements.txt` 并存）；`requirements.txt` 仅用于依赖升级参考。

### 局域网 / 手机演示

电脑和手机连同一个 Wi-Fi，即可用手机浏览器访问电脑上的 ApocNote。以电脑局域网 IP `192.168.1.100` 为例：

1. **查电脑 IP**：Windows 运行 `ipconfig`，看无线网卡的 IPv4 地址；macOS `ipconfig getifaddr en0`；Linux `hostname -I`。
2. **后端监听所有网卡**（默认就是这样，显式写出来更清楚）：
   `uvicorn app.main:app --host 0.0.0.0 --port 8000`
3. **把手机访问的前端地址加入 CORS**（`backend/.env`，逗号分隔，禁止用 `*`）：
   `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://192.168.1.100:5173`
   保存后重启后端；不配置这一项时，手机页面的请求会被浏览器按 CORS 拦截。
4. **前端 API 地址用电脑的局域网 IP**（项目根目录 `.env.local`）：
   `VITE_USE_MOCK=false`
   `VITE_API_BASE=http://192.168.1.100:8000/api/v1`
   手机上的 `localhost` 指手机自己，不能写 `http://localhost:8000`。改完重启 `npm run dev`。
5. **Vite 已监听 0.0.0.0:5173**，无需额外参数；手机浏览器打开 `http://192.168.1.100:5173`。
6. **防火墙放行 5173 / 8000**：Windows 首次运行 Node / Python 时勾选「专用网络」；若仍打不开，检查安全软件或路由器是否开启「AP 隔离」。
7. **验证状态**：首页侧边栏会显示后端 `/health` 返回的 AI 提供商与 OSS / Paraformer 配置状态；`configured` 只代表字段已填写，不代表云端一定可达。
8. **安全边界**：当前版本没有登录鉴权，只适合可信局域网内的演示；不要把 8000 端口映射到公网，演示结束请停止服务。

## 3–5 分钟演示流程（真实链路 + Mock 备份）

1. **准备**：在 `backend/.env` 填好 OSS、北京百炼与所选 AI 提供商（Qwen 或 DeepSeek，变量名见 `backend/.env.example`），启动后端；前端用 `VITE_USE_MOCK=false VITE_API_BASE=http://localhost:8000/api/v1 npm run dev`。页面右上角应显示真实模式的任务标记，而不是「Mock 演示」。
2. **上传**：上传一段 1–3 分钟课堂音频（真实验收使用 3 分 30 秒的 1.m4a），填写课程名；按钮点击后立即进入 loading 且禁用，连续双击只会创建一个任务（可在 SQLite `jobs` 表核对）。
3. **真实进度**：进度页展示前端任务号；状态依次来自后端（音频上传中 / 语音识别中 / AI 整理笔记中 / 课堂题目提取中），没有精确百分比时显示不确定态，不编数字。Paraformer 完成后可看到真实分段数、字数、时长与说话人数量。
4. **阅读器**：笔记标题、摘要、章节、公式 / 例题 / 易错点、本节总结都来自刚生成的 `ClassNote`；课堂题目模块只在识别到题目时出现。真实 1.m4a 只有设问句，因此此模块隐藏（这是正确结果），不是加载失败。
5. **编辑与持久化**：点「编辑」修改摘要并保存，刷新页面内容仍在；清空 `apocnote.v1.*` 后再次打开同一 `noteId`，阅读器会从后端 SQLite 回读。重启后端后任务仍为 `completed`、笔记仍可打开（在途任务会被如实标记 `failed`，不会假装还在跑）。
6. **PDF**：点「下载 PDF」会调用浏览器打印面板；自动化只验证 `window.print()` 调用与标题恢复，真实分页 / 公式排版需在 Chrome / Edge 人工验收。
7. **Mock 备份（网络不可用时）**：另起 `VITE_USE_MOCK=true npm run dev -- --port 5174`，页面明确标注「Mock 演示」；「载入示例录音」后可完整走五阶段假进度、逐字假转写，并在阅读器看到由 Mock 转录稿识别出的非空课堂题目模块。Mock 不会发出任何 `/api` 请求。

## 限制与已知问题（MVP）

- 真实 ASR 单文件上限 2 GB / 12 小时，后端 30 分钟未完成会超时；前端最长等待 60 分钟，超时不会显示成功。
- 单进程 FastAPI + SQLite，无 Redis / Celery / K8s，适合小规模试用；多实例并发与横向扩展不在本阶段。
- 服务没有取消 ASR 的接口，「取消」只停止前端轮询；服务重启时在途任务无法续跑，会被标记 `server_restarted`。
- 题目识别是前端确定性规则引擎，针对常见课堂表述；真实音频如果没有完整题目就返回空数组，绝不生成占位题。
- PDF 目前复用浏览器打印，不是服务端渲染文件；前端构建单 chunk 约 555.51 kB，有体积警告但构建成功。
- 视频模块的取消、临时文件清理、任务创建竞态、多事件循环信号量、Windows 可执行文件识别与启动清理已有自动化回归，并在 Windows 11（10.0.26200）实机跑通后端全套测试；但该机未安装 FFmpeg / ffprobe，真实提取用例按环境跳过（测试输出会如实标注 skip，不冒充通过），**未执行真实 OSS / Paraformer 视频端到端**；浏览器 PDF 分页排版仍需人工验收，详见 [FINAL_ACCEPTANCE_REPORT.md](FINAL_ACCEPTANCE_REPORT.md)。
- 无登录、支付、多租户隔离；课程 / 笔记列表仍部分依赖浏览器本地存储，后端已提供笔记读 / 改接口，完整远端化留到后续阶段。

## 页面

| 路由 | 页面 | 说明 |
| --- | --- | --- |
| `/` | 学习概览 | 主标语、侧栏导航、笔记生成数量统计、最近学习记录 |
| `/upload` | 上传课堂 | 真实读取本地音频（MP3/WAV/M4A/AAC/OGG/FLAC，2GB / 12h）；Mock 另支持 MP4/MOV。真实模式先由浏览器上传到 FastAPI，后端校验后写入私有 OSS（不是浏览器直传）；Mock 只在浏览器内读取 |
| `/progress` | 生成进度 | Mock：本地五阶段百分比 + 逐字假转写。真实：轮询持久化任务状态，进度来自服务端（无精确百分比时显示不确定态，绝不编造），回填真实 ASR 分段与处理日志 |
| `/notes` | 我的笔记 | 课程分类、关键词搜索、删除（二次确认）、查看、PDF 下载入口 |
| `/notes/:id` | 笔记阅读器 | 课堂摘要 / 章节目录 / 知识点 / 公式 / 例题与解析 / 易错点 / 本节总结 / **课堂例题与习题**（识别到题目才出现）；四种风格实时换肤、详细/简洁切换、`?print=1` 直接出 PDF |
| `/courses` | 我的课程 | 按课程聚合笔记、知识点、题目数量 |
| `/questions` | 智能题库 | Mock：选择 / 填空 / 简答，作答判分、答案与解析、按条件重新生成题目；真实模式：题目随笔记生成，题库不注入示例题、不调用不存在的批量出题接口 |

## 课堂题目自动整理模块

每份笔记生成后，除了笔记正文，还会对**转录原文**单独跑一次题目识别，把老师课上讲解、展示或布置的题目整理成笔记末尾的「课堂例题与习题」。

- 识别范围：课堂例题、板书 / PPT 上被念出来的题、课堂练习、课后作业、要求回答或思考的口头提问；题型覆盖选择、填空、计算、证明、简答、其他。
- 不算题目：「听懂了吗」「对不对」这类引导性反问、学生自己提的问题、AI 自编的练习题（模块里绝不出现）。
- 每道题一张卡片：编号、题型、来源、题干（保留原话里的数字与公式）、选项、课堂答案、老师讲解过程、录音时间戳、核对提醒；答案与讲解默认折叠。
- 答案只在课堂明确给出时展示，没有就显示「课堂未提供答案」；题干被截断时保留可识别部分并提示「题目内容不完整，建议核对原始录音」，绝不擅自补全条件。
- 同一道题重复讲解会合并成一张卡，最早时间戳作为主时间，其余记为「课堂重复讲解于 …」。
- 识别结果为空数组时，整个模块（含标题、目录项、侧栏统计行）都不渲染，不留占位。
- 本项目没有视频播放器，也不支持「点时间戳跳回视频」；时间戳按钮仍是预留接口，现阶段只提示对应时间点。

数据结构见 `src/types/index.ts` 的 `ClassQuestion`（`question_id / question_type / question_source / question_content / options / answer / solution / source_time / confidence / needs_review / evidence`）。
识别逻辑在 `src/services/classQuestionService.ts`：`extractQuestionsFromTranscript()` 是确定性规则引擎（无随机、可单测），`normalizeClassQuestions()` 负责校验真实 LLM 返回的 JSON，`classQuestionPrompt()` 是发给模型的提示词。

## 目录结构

```
src/
├── components/     # layout / ui / reader（含 ClassQuestionList 题目卡片）/ notes / questions 可复用组件
├── pages/          # 八个路由页面，各自独立
├── services/       # aiService（接口与实现切换）、mockAiService、httpAiService、
│                   # audioJobRunner（真实任务编排：提交 → 轮询 → 转写 → 笔记 → 题目 → PATCH）、
│                   # apiError（统一错误与可重试判定）、
│                   # classQuestionService（课堂题目识别 + 返回校验，附 .test.ts 单测）、
│                   # healthService（/health 读取与状态文案）、
│                   # storageService（LocalStorage 仓储）、fileService（本地文件读取 / Mock 与真实两套校验）、exportService（PDF）
├── hooks/          # useGeneration、useNotes、useSettings、useScrollSpy、useToast、useBackendHealth
├── types/          # ClassNote、NoteBlock、Question、ClassQuestion、PendingJob 等领域模型（index.ts）
├── utils/          # noteStyle（四风格令牌）、math（迷你 LaTeX）、richtext、note、format、id、cn
└── data/           # mockNote、seedNotes、transcripts（模拟 ASR 转录稿）、mockQuestions、mockCourses、options

backend/            # Final + 视频模块 MVP：FastAPI + 通义千问 / DeepSeek + OSS + Paraformer + FFmpeg + SQLite（详见 backend/README.md）
├── app/
│   ├── main.py                  # create_app()：CORS、异常处理、路由挂载、启动/关闭生命周期
│   ├── config.py                # pydantic-settings，密钥只从环境变量 / .env 读取；含视频上限与 FFmpeg 路径
│   ├── database.py              # SQLAlchemy 引擎与会话，SQLite 文件自动建目录
│   ├── deps.py                  # 从 app.state 取 settings / db / 当前 AI 客户端
│   ├── models/                  # schemas.py（前后端契约）、db.py（notes + jobs 表）
│   ├── routers/                 # health.py、notes.py、asr.py（音频上传 + 任务）、video.py（视频提取音轨）、jobs.py（状态 / 转写）
│   ├── services/                # ai_client.py、qwen_service.py、deepseek_service.py、
│   │                            # oss_service.py（私有桶 / 签名 URL / 删除）、
│   │                            # asr_service.py（百炼北京 Paraformer REST）、
│   │                            # asr_pipeline.py（OSS → ASR → 转写映射 → job 状态流转）、
│   │                            # video_service.py（FFmpeg 参数数组提取 / ffprobe 时长 / 清理）、
│   │                            # job_repository.py（SQLite 持久化任务）、
│   │                            # llm_common.py、note_service.py、contract.py、proxy_env.py、
│   │                            # quality.py、job_store.py（内存兼容层）、errors.py
│   ├── prompts/note_prompt.py   # 系统提示词、风格 / 模式指南、转录渲染、修复重试提示
│   └── tests/                   # 280 项 pytest（含 test_security.py：全局异常 / health 脱敏；test_phase4_asr.py：OSS / Paraformer / 幂等 / 重启；test_video.py：ffprobe / FFmpeg / 取消 / 上传竞态 / 启动清理 / 多事件循环 / Windows .exe 识别 / 校验 / 清理；test_oss_endpoint.py：SDK URL）
├── scripts/                     # live_check.py（AI 真实自检）、live_check_phase4.py（OSS / Paraformer 真实自检）、fake_bailian.py（本地联调桩）
├── requirements.txt             # 直接依赖的范围约束
├── requirements.lock            # 固定版本（含传递依赖），全新环境按它安装
├── .env.example                 # 只有变量名与占位符，无真实密钥
└── data/                        # SQLite 数据文件（已 gitignore，不提交）
```

## Mock / 真实接口切换

`src/services/aiService.ts` 按环境变量选择实现：

```bash
VITE_USE_MOCK=false        # 关闭模拟
VITE_API_BASE=https://api.example.com/api/v1   # 必须包含 /api/v1 前缀（后端路由前缀）
VITE_API_TOKEN=xxx         # 可选，Bearer
```

业务代码只依赖 `ApocNoteAIService` 接口（`transcribe` / `generateNote` / `extractClassQuestions` / `generateQuestions`）；第四阶段新增的 `submitAudioJob` / `getAudioJob` / `getJobTranscript` / `updateNote` / `getNote` 都是可选方法，Mock 实现不提供，`useGeneration` 按 `usingMockApi` 分流到完全独立的 `runMock` / `runReal`：

- **Mock**：保留第一阶段的 `animate()` + `stageDurations` 假进度与逐字假转写，行为与之前完全一致。
- **真实**：`audioJobRunner` 先 `POST /asr` 上传音频（视频走 `POST /asr/video`，multipart：`file` + `meta` + `hint`），按 2.5s 轮询 `GET /jobs/{id}`；ASR 成功后取 `GET /jobs/{id}/transcript`，再 `POST /notes/generate`（带 `jobId`），随后在前端用真实分段执行 `extractQuestionsFromTranscript()`，`PATCH /notes/{id}` 回写 `classQuestions`，最后继续轮询到后端 `completed` 才显示成功。服务端 `progress=null` 时前端只显示不确定进度，绝不编造百分比。
- 刷新页面会从 LocalStorage 里的 `jobId` 恢复轮询；取消只能停止前端轮询（后端暂未提供取消接口，云端任务会继续），UI 会明确说明；网络瞬时错误（状态 0 / 502 / 503 / 504）最多连续重试 3 次，业务错误立即失败。
- `generateNote` 的入参带上真实转录结果；`httpAiService.extractClassQuestions` 仍可把 `classQuestionPrompt()` 与分段发给后端做兼容调用，但第四阶段真实链路不再依赖它，课堂题目由前端规则引擎基于真实 ASR 分段产出。

## 前端 / 后端后续需要接入的 API

1. **文件上传**：✅ 已实现 `POST /api/v1/asr`（音频）与 `POST /api/v1/asr/video`（视频，后端 FFmpeg 提取音轨后复用同一链路），multipart：`file` + `meta` + `hint`，后端校验类型 / 体积后写入私有 OSS 并创建持久化任务，快速返回 `{ jobId, status: "uploaded", message }`；不向浏览器暴露 OSS 密钥或永久链接。
2. **语音转写 ASR**：✅ 已实现 `GET /api/v1/jobs/{job_id}/transcript`，仅在该任务 ASR 成功后返回 `TranscribeResult`（`text` / `duration` / `segments[{ start, end, speaker, text }]`，毫秒已换算为秒；说话人来自 Paraformer `speaker_id`）。Mock 模式仍由 `mockAiService.transcribe` 逐字推送假转写。
3. **笔记结构化 LLM**：`POST /notes/generate`，入参 `fileId / courseName / chapterLabel / style / mode`，返回 `ClassNote` 结构（章节、知识点、公式、例题、易错点、总结）；建议要求模型输出符合 `src/types/index.ts` 的 JSON 并做服务端校验。
   ✅ 已实现：`POST /api/v1/notes/generate`（同步返回 `ClassNote`），通义千问 / DeepSeek 走各自的 OpenAI 兼容端点与 `response_format=json_object`，输出经 `NoteDraft` → 组装 → `ClassNote` 两级 Pydantic 校验，失败即报错不回退示例数据；提供商由 `AI_PROVIDER` 切换。同时提供 `GET /api/v1/notes/{id}`、`PATCH /api/v1/notes/{id}`、`GET /api/v1/notes`。第四阶段可携带 `jobId` 把生成阶段写回任务表，并把任务推进到 `extracting_questions`。
4. **课堂题目提取**：`POST /questions/class`，入参 `{ noteId, courseName, prompt, segments }`（`prompt` 由 `classQuestionPrompt()` 生成，`segments` 为原始转录分段），返回 `ClassQuestion[]` JSON。后端务必：只依据转录原文、找不到题返回 `[]`、答案与讲解无法从课堂内容得出时填 `null`、题干不完整置 `needs_review=true`。前端已用 `normalizeClassQuestions()` 做字段与枚举校验，缺题干的条目会被直接丢弃。
   ✅ 第四阶段按任务要求仍保留 `classQuestionService.ts` 规则引擎在前端：真实链路把 ASR 分段交给 `extractQuestionsFromTranscript()`，结果经 `PATCH /api/v1/notes/{id}` 的 `classQuestions` 字段回写；没有识别到题目时回写 `[]`，阅读器不渲染该模块。未把规则引擎移植到 Python，也没有让 AI 编造题目。
5. **异步任务与进度**：✅ 已实现 `GET /api/v1/jobs/{job_id}`，任务持久化在 SQLite（`uploaded / extracting_audio / uploading_to_oss / submitting_asr / transcribing / generating_note / extracting_questions / completed / failed`），每次状态迁移都落库，重启后仍可查询；前端按 2–3 秒轮询展示真实阶段，进度字段为空时显示不确定态。SSE、任务取消、队列化仍留到后续阶段。
6. **题目生成**：`POST /questions/generate`，入参 `noteId / types / count / difficulty`，返回带答案与解析的 `Question[]`（这是课后练习题库，与课堂题目模块相互独立）。
7. **PDF 渲染**：当前用浏览器 `window.print()`；服务端渲染可接 `POST /notes/:id/export` 返回 PDF 链接。
8. **账号与同步**：注册登录、多端笔记同步、配额计费；LocalStorage 仓储层（`storageService`）需替换为带鉴权的远端仓储，保留同一套读写接口。
9. **课程 / 笔记 CRUD**：列表、搜索、分类、删除建议改为服务端分页接口，前端保留当前筛选交互。

## 测试

```bash
npm test           # Vitest：10 个文件 126 项（audioJobRunner 17 + httpAiService.phase4 10 + classQuestionService 31 + fileService 27 + httpAiService 11 + aiService 4 + healthService 11 + storageService 8 + ErrorBoundary 5 + exportService 2）
npx tsc -b --force # 类型检查
npm run lint       # Oxlint
npm run build      # 生产构建

cd backend && python -m pytest   # 后端 280 项收集：277 passed / 3 skipped / 1 warning（Windows 11 实机执行；本机无 FFmpeg，真实提取用例按环境跳过，其余全过）。覆盖契约 / 生成 / 失败路径 / DeepSeek / 持久化 / PATCH / health / null 契约 / 代理 / 配置 / CORS / OSS Endpoint 归一化与 SDK URL / 第四阶段 ASR 与任务（含幂等与重启恢复）/ 视频 ffprobe 探测、音轨提取、取消、上传竞态与失败清理
cd backend && python scripts/live_check_phase4.py --audio /path/to/classroom.m4a   # OSS / Paraformer 真实自检；无配置输出 REAL_OSS_TEST=SKIPPED、REAL_PARAFORMER_TEST=SKIPPED（退出码 3）
cd backend && python scripts/live_check.py          # 当前 AI 提供商的真实生成自检；无密钥输出 REAL_AI_TEST=SKIPPED
```

DeepSeek 相关测试（`app/tests/test_deepseek.py`，36 项）覆盖：环境变量 / `.env` / 官方默认值、`AI_PROVIDER` 切换、
两家密钥互不串用、请求形状（Bearer / `response_format=json_object` / `thinking=disabled` / `stream=false`）、
未配置 503、401/403/402/429/5xx/400、超时 / 网络 / 代理、非 JSON / 空白内容 / 截断 / `content_filter` / 缺 `choices`、
schema 违规、成功路径 SQLite 存读 + PATCH、health / root 报告与防泄露。

课堂题目识别的五个必测场景（`classQuestionService.test.ts`）：

| 场景 | 转录内容 | 期望 |
| --- | --- | --- |
| A 有讲解的计算题 | 「例题四，求 f(x)…最小值」+「解：先求导…」+「答案是 -2」 | 1 道题，`solution` 含讲解步骤，`answer = '-2'`，时间戳 00:00:00 |
| B 只有理论讲解 | 边际效用概念阐述、引导性反问、学生提问 | 返回 `[]`，前端不渲染模块 |
| C 提问但没有答案 | 「火箭在真空中加速靠的是什么？下节课提问」 | 保留问题，`answer` 与 `solution` 均为 `null`，不编造答案 |
| D 题干被截断 | 「第二道计算题…条件是……」 | 保留可识别部分，`needs_review = true`、`confidence = low`，不补全条件、不给答案 |
| E 重复讲解同一题 | 例题五讲两遍 +「刚才那道题我们再讲一遍」 | 合并为 1 道，主时间取最早，`repeated_at` 记录其余时间点 |

另外还覆盖了：题型判定（选择 / 填空 / 证明 / 计算）、来源分类（课堂例题 / 课堂练习 / 课后作业 / 课堂提问）、按出现顺序排序、五份演示转录的识别结果，以及 `normalizeClassQuestions()` 对真实 API 返回 JSON 的字段与枚举校验。
