# ApocNote（启示录-课迹）Final 集成验收报告

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现更名为 ApocNote（启示录-课迹）。文中历史基线压缩包名与历史证据保持原名。

- 项目：ApocNote 启示录-课迹（Team Apocalypse）
- 版本：Final Release（以历史包 `KNote-视频模块MVP-安全收尾-r2-2026-11-29.zip` 为基础）
- 验收日期：2026-11-29（初版）；2026-11-30 在 Windows 11 实机完成视频模块稳定性修复轮（取消清理、上传竞态、多事件循环信号量、Windows `.exe` 识别、启动清理、下游错误码），并全量回归
- 比赛截止：2026-11-30 18:00
- 结论：**无 P0；2026-11-29 发现的 4 项 P1 信息泄露问题已修复；2026-11-30 修复 1 项 P1（探测取消泄漏临时文件）与 5 项 P2 / P3 问题；后端 277 passed / 3 skipped、前端 126 passed，Windows 实机全绿。3 项 skip 是本机未安装 FFmpeg 的真实提取用例（环境跳过，非掩盖失败）。真实云端视频 E2E 与浏览器 PDF 排版仍需人工验收，未在本环境宣称通过。**

---

## 1. 代码复查结论

本次复查没有新增功能，没有改变音频 `/api/v1/asr` 的主流程，没有改 Paraformer / OSS / DeepSeek / 千问 / SQLite 语义，也没有改变 Mock 模式的默认行为。

### 1.1 前端

- 音频入口与视频入口分离：上传页用「课堂音频 / 课堂视频」切换，文件类型不匹配会明确拒绝。
- 视频支持 `.mp4`、`.mov`、`.m4v`、`.webm`；前端校验扩展名、MIME、声明大小与声明时长，后端再次校验，不能只依赖浏览器。
- 上传过程有 loading / 禁用提交锁；视频任务状态包含 `extracting_audio`，进度页如实展示「视频音轨提取中」。
- 任务失败时展示后端稳定错误文案；已知错误（格式、超限、无音轨、超时、FFmpeg / ffprobe 缺失）有明确提示。
- 阅读器、课堂题目、编辑保存、PDF 导出入口均存在；Mock 视频文案明确写「不会真实提取视频音轨」。
- Real 模式视频真实调用 `POST /api/v1/asr/video`；Mock 视频只走本地模拟数据，不发出 `/api` 请求。

### 1.2 后端

- `POST /api/v1/asr` 与 `POST /api/v1/asr/video` 独立路由；视频只提取第一条音轨，提取出的 WAV 复用 `run_asr_job()` 的 OSS → Paraformer → 转写链路。
- 视频原文件只写服务器临时目录，不写 OSS、不写 `jobs` 表；成功 / 失败 / 超时 / 取消后删除。
- ffprobe 探测失败关闭：缺失、启动失败、超时、非零退出、空输出、`NaN` / `Infinity` / 0 / 负数 / 非数字都明确失败，不会把 0 秒当成未超限。
- FFmpeg 命令使用参数数组，无 `shell=True`；取消时先 `terminate`，5 秒后 `kill` 并等待退出。
- 任务状态落 SQLite；重启后未完成任务如实标记 `failed`（`server_restarted`），不伪造成功。
- OSS 上传、签名 URL、删除沿用原实现；签名 URL 不写日志、不进响应。

### 1.3 Mock / Real

- Mock：不需要 API Key / OSS / Paraformer，可完整演示上传、进度、笔记、课堂题目、编辑保存；默认 `VITE_USE_MOCK` 行为未改。
- Real：API Key 只从后端环境变量 / `backend/.env` 读取；前端只配置 `VITE_API_BASE`（以及可选的客户端 Bearer token），不包含云端密钥。
- 本环境无云端凭据：`ai_configured=False`、`oss_configured=False`、`bailian_configured=False`；因此没有执行真实云端链路，详见第 4 节。

---

## 2. 问题分级与修复记录

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| P1-1 | P1 | 全局未处理异常处理器把 `type(exc).__name__: exc` 返回给前端，可能泄露服务器路径、命令或上游响应 | 已修复：只返回「服务内部错误，请稍后重试。」，异常只写服务端日志；新增 `test_unexpected_error_response_is_sanitized` |
| P1-2 | P1 | ASR 后台流水线兜底异常把异常原文写入任务 `error_message`，会经 `GET /jobs/{id}` 回传 | 已修复：任务只存固定中文提示，日志保留堆栈；新增 `test_asr_pipeline_generic_error_is_sanitized` |
| P1-3 | P1 | 笔记生成兜底异常把异常原文写入任务 / 内存任务状态 | 已修复：任务只存固定中文提示，日志保留堆栈；新增 `test_note_generic_error_is_sanitized` |
| P1-4 | P1 | `GET /api/v1/health` 返回数据库绝对路径 | 已修复：只返回 `ready / dialect / notes`，不返回 `path`；新增 `test_health_does_not_expose_database_path` |
| P2-1 | P2 | ffprobe 通过 `asyncio.to_thread(subprocess.run)` 执行，协程取消后线程最多继续到 20 秒超时 | 2026-11-30 已修复取消泄漏：探测线程未结束时绝不 unlink 临时视频（宽限 5 秒，超时则挂 done-callback 延后删除）；线程仍可能继续到 20 秒，但 `subprocess.run(timeout=20)` 会杀子进程，资源有界 |
| P2-2 | P2 | `_EXTRACT_SEMAPHORE` 只限制单进程并发 | 2026-11-30 改为按事件循环惰性创建的 `_LoopSemaphore`（修复 Python 3.13 跨循环 `RuntimeError`）；仍只限单进程，部署时用单 worker / 反向代理 / 平台并发配置控制 |
| P2-3 | P2 | 无登录鉴权、无任务取消 API、单进程 SQLite | 原有设计边界，未扩展；仅适合可信局域网 / 演示环境 |
| P2-4 | P2 | 前端单 chunk 约 555 kB，构建有体积提示 | 记录，不在截止前拆分 |

### 2.1 2026-11-30 视频稳定性修复轮

| 编号 | 级别 | 问题 | 处理 |
| --- | --- | --- | --- |
| V-P1-1 | P1 | 探测阶段取消请求：ffprobe 线程可能仍持有临时视频，Windows 下立即删除抛 `PermissionError [WinError 32]`，文件残留，异常还可能变成 500 | 已修复：shield + `_settle_then()` 等线程结束后再删，线程未结束则延后删除；`CancelledError` 原样上抛，不建任务 / 不写 OSS / 不提交 ASR。新增 2 项取消测试 |
| V-P2-1 | P2 | 创建任务与 `background_tasks.add_task` 之间的取消竞态，会留下 `uploaded` 且无 worker 的孤儿任务 | 已修复：任务已落库则标记 `failed`（`job_cancelled` / `job_creation_failed`）并清理临时文件；`add_task` 前为纯同步代码。新增 1 项竞态测试 |
| V-P2-2 | P2 | 模块级 `asyncio.Semaphore` 在 Python 3.13 绑定事件循环，第二个循环（TestClient 重启 / 多线程启动）抛 `RuntimeError` | 已修复：`_LoopSemaphore` 按循环惰性创建，清理已关闭循环；并发峰值仍为 1。新增 1 项多循环测试 |
| V-P2-3 | P2 | Windows 可执行文件识别过宽，`.bat` / `.cmd` / 文本文件会被当成 FFmpeg | 已修复：Windows 下只接受 `.exe`（含 PATH 结果与同目录 ffprobe 推导）；Linux / macOS 不变。新增 3 项测试 |
| V-P2-4 | P2 | 进程被强杀后视频临时文件残留 | 已修复：启动 lifespan 清理 mtime 超过 24 小时的文件（失败只记日志）；`remove_temp_file` 对 `PermissionError` 有界重试。新增 2 项测试 |
| V-P3-1 | P3 | 音轨提取成功后的下游失败仍写 `video_extract_failed` | 已修复：下游兜底改用 `video_pipeline_failed`，文案与异常均脱敏。新增 2 项测试 |
| V-P2-5 | P2（可选） | 上传并发 / 请求体上限 | 评估后不改代码：Starlette 在进入路由前已解析并落盘 multipart，路由内 `Content-Length` 预检无效；真正前置限制需中间件且影响音频 `/api/v1/asr`，超出约束。现状：`_LoopSemaphore(1)` 串行提取 + 逐块大小检查；部署层需在反向代理限制请求体与并发（已写入文档） |

**P0：无。**

修复文件：

- `backend/app/services/errors.py`：全局异常响应脱敏。
- `backend/app/services/asr_pipeline.py`：ASR 兜底异常任务文案脱敏。
- `backend/app/routers/notes.py`：笔记兜底异常任务文案脱敏。
- `backend/app/routers/health.py`：移除数据库绝对路径。
- `backend/app/tests/test_security.py`（新增）：4 项安全回归。
- 文档：`README.md`、`backend/README.md`、`PROJECT_OVERVIEW.md`、`PHASE_VIDEO_MVP_REPORT.md`、本报告、`PRE_SUBMISSION_CHECKLIST.md`。

2026-11-30 修复轮文件：

- `backend/app/routers/video.py`：探测 / 建任务的取消安全收尾（`_settle_then`、`_reap_unstarted_job`、`_wait_thread_future`）。
- `backend/app/services/video_service.py`：`_LoopSemaphore`、Windows `.exe` 识别、`remove_temp_file` 有界重试、`cleanup_stale_temp_files`、`video_pipeline_failed` 错误码。
- `backend/app/main.py`：启动清理超过 24 小时的视频临时文件（失败不影响启动）。
- `backend/app/tests/test_video.py`：修复 2 项硬编码 POSIX 分隔符的 Windows 失败用例；新增 11 项回归（取消 ×2、建任务竞态、下游错误码 ×2、多事件循环信号量、Windows `.exe` 识别 ×3、临时清理 ×2）。
- 文档：`README.md`、`PHASE_VIDEO_MVP_REPORT.md`、本报告。

---

## 3. 自动化测试结果（2026-11-30，Windows 11 实机真实执行）

> 2026-11-29 的 Linux 沙箱结果为 269 passed（含 42 项视频测试）；下表为 2026-11-30 修复轮后的最新结果，取代旧数字。

| 项目 | 结果 |
| --- | --- |
| 执行环境 | Windows 11（10.0.26200，x64）、Python 3.13.17、Node v26.13.1、npm 11.20.0；**本机未安装 FFmpeg / ffprobe** |
| 测试执行命令 | `cd backend && python -m pytest app/tests -q` |
| 后端测试总数（收集） | 280 |
| 通过 | 277 |
| 失败 | 0 |
| 跳过 | 3（真实 FFmpeg 提取用例，因本机无 FFmpeg 按环境跳过，输出如实标注；不是掩盖失败） |
| 警告 | 1（既有 pytest 警告，不影响结果） |
| 视频专项 | `python -m pytest app/tests/test_video.py -q`：50 passed, 3 skipped |
| 安全专项 | `python -m pytest app/tests/test_security.py`：4 passed |
| 前端命令 | `npm test -- --run` |
| 前端测试文件 | 10 passed |
| 前端测试总数 | 126 passed |
| 前端失败 / 跳过 | 0 / 0 |
| 类型检查 | `npx tsc -b` 通过 |
| Lint | `npm run lint`：0 warnings / 0 errors |
| 构建 | `npm run build` 通过（仅既有 chunk 体积提示，产物约 555 kB） |

修复前 Windows 基线为 267 passed / 2 failed（`test_ffprobe_candidate_maps_windows_ffmpeg_exe`、`test_relative_ffmpeg_path_uses_sibling_ffprobe` 硬编码 POSIX 分隔符）；现已改为 `Path` / `ntpath` 平台无关断言，未放宽被测逻辑，未使用 skip。

后端覆盖重点：音频接口、视频上传、格式 / 大小 / 时长校验、ffprobe 缺失 / 启动失败 / 超时 / 非零退出 / 空输出 / 无效时长、FFmpeg 缺失 / 超时 / 无音轨 / 输出异常、临时文件清理、任务取消、重启恢复、错误信息脱敏、health / 全局异常脱敏；2026-11-30 新增：探测 / 建任务取消清理、无孤儿任务、多事件循环信号量、Windows `.exe` 识别、启动清理过期临时文件、下游失败错误码。

前端覆盖重点：音频与视频文件校验、上传状态、真实任务轮询、错误状态、Mock / Real 切换、笔记阅读器相关服务、课堂题目、存储隔离、ErrorBoundary、PDF 导出调用逻辑。

**未执行：真实云端视频 E2E。** 原因：本环境没有 OSS / Paraformer / DeepSeek 凭据。  
**未执行（部分）：Windows 实机的人工项目。** 2026-11-30 后端全部自动化测试已在 Windows 11 实机跑通（277 passed / 3 skipped）；但该机未安装 FFmpeg / ffprobe，真实音轨提取用例按环境跳过，真实长视频人工取消、安装 FFmpeg 后的实机提取仍未在本机演练。  
**未执行：浏览器人工打印验收。** 原因：无图形浏览器；`window.print()` 单测不能替代真实分页检查。

---

## 4. 真实云端链路状态

**状态：未验证（环境无云端凭据）。**

本环境检测结果：`ai_configured=False`、`oss_configured=False`、`bailian_configured=False`；没有创建、修改或调用任何云端资源。没有把历史 Phase 5 的音频验收结果当作本次视频验收结果。

用户可手动执行的最小验收步骤：

1. 在 `backend/.env` 填入 OSS、北京百炼、所选 AI 提供商密钥；启动后端与前端 Real 模式。
2. 准备 30–90 秒、含语音的 MP4（H.264 + AAC）和一段 MOV，分别上传；记录 `POST /api/v1/asr/video` 返回的 `jobId`。
3. 轮询 `GET /api/v1/jobs/{jobId}`，记录每个状态与耗时：`uploaded → extracting_audio → uploading_to_oss → submitting_asr → transcribing → generating_note → extracting_questions → completed`。
4. 检查 `GET /api/v1/jobs/{jobId}/transcript` 是否有真实分段；阅读器是否展示摘要、章节、重点、公式 / 例题 / 易错点；课堂题目是否为 0 或真实识别结果（不得出现编造题）。
5. 编辑摘要并保存，刷新后确认仍在；打开 PDF 打印，确认标题、正文、重点、题目、答案、分页、公式、列表与空白页。
6. 记录失败环节、错误码、耗时与截图；若失败，保留服务端日志（不要提交密钥）。

预期边界：真实视频只提取第一条音轨；视频原文件不长期进 OSS；云端无凭据时接口返回 503，不会用 Mock 数据冒充成功。

---

## 5. Windows 实机兼容性

**状态：自动化测试已在 Windows 11（10.0.26200）/ Python 3.13.17 实机全绿（277 passed / 3 skipped）；真机 FFmpeg 实机演练仍待补。**

- 2026-11-30 在本机 Windows 上执行后端全套测试：修复前 267 passed / 2 failed（2 项测试硬编码 POSIX 分隔符），修复后 277 passed / 3 skipped，无失败。
- 本机**未安装 FFmpeg / ffprobe**，3 项真实提取用例按环境跳过（测试输出明确标注 skip）；路径推导、`.exe` 识别、取消清理、竞态等均由测试替身覆盖。
- 取消安全：新增「ffprobe 线程仍持有文件时不删除、线程结束后兜底删除」的回归测试（含宽限期外延后清理），这是 Windows `WinError 32` 场景的根因修复；但真实长视频人工取消仍未演练。

仍需在装有 FFmpeg 的 Windows 机器上人工确认：

```bash
ffmpeg -version
ffprobe -version
```

- PATH 中能直接找到两个命令；或设置 `FFMPEG_PATH=C:\ffmpeg\bin\ffmpeg.exe`，确认同目录 `ffprobe.exe` 被自动推导（自动化已覆盖 `.exe` 识别，但未用真实二进制跑提取）。
- 上传 MP4、MOV、损坏视频、无音轨视频、超过 1GB、超过 4 小时视频，确认分别得到成功 / 明确失败。
- 视频处理中取消前端轮询或关闭页面，确认服务器 FFmpeg 进程退出、临时 WAV / 视频被清理（查看 `%TEMP%\apocnote-video`）。
- 观察 Windows 下 `terminate / kill` 是否按预期结束进程；若失败，记录现象，不改代码硬扛。

---

## 6. PDF 浏览器验收

**状态：待浏览器人工验收。**

`exportService.test.ts` 只验证标题设置、`window.print()` 调用与 `afterprint` 标题恢复，**不能证明**真实打印排版正确。

请在 Chrome / Edge 中逐项检查：

- 标题、课程名、正文、课堂重点、课堂题目、答案是否完整。
- 长笔记是否分页正常，答案是否被截断，是否出现异常空白页。
- 数学公式、列表、代码块是否重叠或溢出。
- 四种风格切换后打印区域是否仍然完整。
- 页眉页脚是否包含不需要的 URL / 日期（由浏览器打印设置决定）。

---

## 7. 安全检查结果

- 交付包不包含 `.env`、真实 API Key、OSS AccessKey / Secret、签名 URL、用户音视频、临时 WAV、数据库、日志、`node_modules`、`dist`、`.venv`、`__pycache__`、`.pytest_cache`。
- `backend/.env.example` 只有变量名、空值和说明，没有真实凭据。
- 前端源码与构建产物不包含云端密钥；`VITE_API_TOKEN` 只是可选的客户端 Bearer token，不是云端 Key。
- 全局未处理异常、ASR / 笔记后台兜底异常均只回固定中文；`/health` 不再回数据库路径。
- 视频错误不包含 ffprobe / FFmpeg stderr、本地路径、命令行或签名 URL。
- 交付前对 ZIP 做密钥模式扫描，只命中测试文件中的假 Key（`sk-...ForTests...`）与文档占位符 `sk-...`。
- CORS 不使用 `*`；生产密钥只从服务端环境变量读取。

---

## 8. 已知问题与未完成事项

- 真实 OSS / Paraformer / DeepSeek 视频 E2E 未执行；当前只能证明本地 FFmpeg 提取与测试替身链路。
- Windows 自动化测试已在实机全绿；但真机未装 FFmpeg，真实提取用例环境跳过，真实长视频人工取消、临时目录人工核对仍未演练。
- 浏览器 PDF 分页 / 公式 / 答案截断未人工验收。
- `_EXTRACT_SEMAPHORE` 仅单进程有效（2026-11-30 已改为按事件循环惰性创建，修复多循环 `RuntimeError`）；多 worker 需部署层限制并发与请求体大小。
- ffprobe 使用 `to_thread(subprocess.run)`，取消后线程可能继续到 20 秒超时（`subprocess.run` 超时会杀子进程，资源有界）；2026-11-30 已保证线程仍持有临时视频时绝不 unlink，线程结束后兜底删除。
- 无登录、无任务取消 API、单进程 SQLite；不适合直接暴露公网。
- 前端构建单 chunk 约 555 kB，有体积提示。

---

## 9. 更名记录与最终交付包（2026-11-29）

- 品牌：KNote（课迹）→ **ApocNote（启示录-课迹）**。历史阶段报告与历史 ZIP 文件名保留原名，并在文首加更名说明；历史哈希与验收证据未改写。
- 同步修改：前端标题 / Logo / 侧边栏头像、`index.html`、`package.json`、后端应用标题、任务响应头 `X-ApocNote-Job-Id`、SQLite 默认文件名 `apocnote.db`、LocalStorage 命名空间 `apocnote.v1.*`、OSS 对象前缀 `apocnote/asr`、临时目录 `apocnote-video` / `apocnote-asr`、测试夹具与断言。
- 数据兼容：旧 `knote.v1.*` 本地缓存不自动迁移、不再读取；真实笔记仍可从后端 SQLite 按 `noteId` 回读。旧 `knote.db` 不会自动改名为 `apocnote.db`，如需沿用旧任务请保留原 `DATABASE_URL` 或在部署时迁移。
- 更名后全量回归：后端 **269 passed**；前端 **126 passed**（10 files）；`npx tsc -b --force` 通过；`npm run lint` 0 warnings / 0 errors；`npm run build` 通过（单 chunk 555.51 kB，既有体积提示）。
- 2026-11-30 修复轮回归（Windows 11 实机）：后端 **277 passed / 3 skipped**（真实 FFmpeg 提取用例环境跳过）、视频专项 **50 passed / 3 skipped**；前端 **126 passed**；`npx tsc -b` / `npm run lint` / `npm run build` 均通过。
- 最终提交包（2026-11-30 修复轮重新打包）：`ApocNote-Final-Release-Team-Apocalypse-2026-11-30-fixed.zip`（SHA-256 见包外同名 `.sha256`，以该文件为准）。该包从修复后的工作副本生成，排除 `node_modules` / `dist` / `.pytest_cache` / `__pycache__` / `.venv` / `backend/data` / `.env` / 数据库 / 音视频 / 日志 / 旧 ZIP；旧 Final 包与旧 KNote 包保持不动，未被覆盖。

---

## 10. 最终交付结论

- 音频链路未被视频模块破坏；Mock 模式可独立演示。
- 视频是「上传 → 提取音轨 → 笔记」，不是播放器；没有视频播放 / 回放 / 保存功能，时间戳按钮仍是预留接口。
- 视频核心流程、异常处理、临时文件清理、错误脱敏均有自动化测试覆盖；2026-11-30 补齐探测 / 建任务取消竞态、多事件循环信号量、Windows `.exe` 识别、启动清理与下游错误码回归。
- 后端 277 passed / 3 skipped（Windows 11 实机；skip 为本机无 FFmpeg 的真实提取用例）、前端 126 passed，类型检查 / Lint / 构建通过。
- 发现的 P1 信息泄露问题与 P1 取消泄漏问题已全部修复；无未处理的 P0。
- 真实云端视频 E2E、浏览器 PDF 分页两项仍待人工验收；Windows 自动化已实机全绿，但真机 FFmpeg 提取与人工取消演练仍待补，均已如实标注，未虚报。

**结论：可以进入参赛提交准备；提交前请完成 `PRE_SUBMISSION_CHECKLIST.md` 中的人工事项。**
