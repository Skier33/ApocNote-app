# ApocNote（启示录-课迹）视频模块 MVP 阶段报告

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现更名为 ApocNote（启示录-课迹）。文中历史 ZIP 文件名与基线哈希保持原样。

日期：2026-11-29
基线：`KNote-比赛提交版-Final.zip`（SHA-256 `fc551fd0201ae133a3a92be49ade05c30b12be7a33efe3d2e2d432d6d507563d`）
工作副本：`/data/knote-video`（目录名为历史遗留；未修改 `/data/knote` 与 Final ZIP）

## 1. 本次交付内容

在现有音频链路之上新增“课堂视频 → 提取音轨 → 原有 ASR / AI 笔记 / 课堂问题 / Reader / PDF”入口，复用原有 OSS、Paraformer、千问、任务状态与前端展示逻辑，不复制 ASR 或笔记生成代码。

### 后端

- 新增 `POST /api/v1/asr/video`：接收 MP4 / MOV / M4V / WEBM，校验扩展名、MIME、文件大小、声明时长与实际时长。
- 新增 `VideoService`：
  - 使用 `ffprobe` 读取真实时长；
  - 使用 FFmpeg 参数数组（asyncio 子进程，禁止 `shell=True`）提取 PCM WAV 单声道 16 kHz 16-bit；
  - 单进程 `asyncio.Semaphore(1)` 串行执行提取，避免并发拖垮容器；
  - 成功、失败、超时、取消都会删除临时视频与临时 WAV。
- 新增任务状态 `extracting_audio`（“视频音轨提取中”）；服务重启恢复逻辑同步识别该状态。
- 提取成功后直接调用原有 `run_asr_job(..., object_suffix=".wav", content_type="audio/wav")`，继续原有 OSS → Paraformer → 笔记 → 问题链路。
- 新增错误码：
  - `unsupported_video_format`（415）
  - `video_file_too_large`（413）
  - `video_too_long`（422）
  - `ffmpeg_not_available`（503）
  - `ffprobe_not_available`（503）
  - `video_probe_failed`（422）
  - `video_extract_failed`（502）
- FFmpeg / ffprobe 不可用或 ffprobe 无法取得有效时长时，视频 Real 模式明确返回 503 / 422，不伪造成功；音频入口不受影响。
- 临时文件名随机生成，错误响应不包含 stderr、服务器路径、密钥或签名 URL。
- 原始视频只落本地临时目录，不上传 OSS、不长期保存。

### 前端

- 上传页新增“课堂音频 / 课堂视频”切换；视频入口独立展示格式、1 GB、4 小时限制与“仅提取音轨”说明。
- 文件校验按媒体类型区分：视频校验后缀、`video/*`（及允许的 application MIME）、大小与时长；音频仍拒绝视频文件。
- 进度页按媒体类型显示“正在处理课堂视频 / 音频”、状态文案与“重新上传视频 / 音频”。
- Mock 模式保持独立可运行，视频入口不提供示例文件，避免伪造真实视频解析。
- 状态映射新增 `extracting_audio`，日志明确“仅提取声音，不解析画面”。

### 文档与配置

- `README.md`、`backend/README.md`、`PROJECT_OVERVIEW.md`、`DEMO_GUIDE.md` 已同步视频能力、FFmpeg 依赖、格式与限制。
- `.env.example` 新增 `FFMPEG_PATH`、`VIDEO_MAX_FILE_MB`、`VIDEO_MAX_DURATION_SECONDS`、`VIDEO_FFMPEG_TIMEOUT_SECONDS`。

## 2. 验证结果

> 本节数字为 2026-11-29 阶段结果，保留作历史证据；2026-11-30 Windows 稳定性修复轮后的最新结果见第 7 节。**对外引用测试数字一律以 `FINAL_ACCEPTANCE_REPORT.md` / `README.md` 的最新数字为准**（后端 280 collected / 277 passed / 3 skipped，视频专项 53 collected / 50 passed / 3 skipped，前端 126）。

| 项目 | 结果 |
| --- | --- |
| 后端 pytest | 269 passed（收尾后 + Final 4 项全局脱敏测试） |
| 其中视频专项 | 42 passed（ffprobe 失败关闭 / 成功 / 无音轨 / 非法格式 / 超限 / 超时长 / 超时 / FFmpeg 缺失 / 取消 / 路径不泄露 / 清理 / 重启恢复） |
| 前端 Vitest | 126 passed（10 个测试文件，新增 PDF 导出 2 项） |
| TypeScript | `npx tsc -b` 通过 |
| Oxlint | 0 warnings / 0 errors |
| 前端构建 | `npm run build` 通过（仅既有 chunk 体积提示） |
| 本地 FFmpeg | 4.4.2 真实提取验证通过（mono / 16 kHz / 16-bit WAV） |

回归覆盖原音频上传、Mock 流程、PDF / 笔记相关逻辑；视频测试在 FFmpeg 缺失环境下会跳过真实提取用例，其余校验与路由用例仍执行。

## 3. 边界与未包含项

本 MVP 明确不做：

- 视频画面理解、OCR、PPT / 板书识别；
- B 站等链接解析；
- 视频长期存储或 OSS 视频对象；
- 新增 AI 模型；
- 字幕文件解析、说话人分离、多轨混音选择。

## 4. 真实调用说明

本次验证全部为本地测试与本地 FFmpeg 提取，未调用真实阿里云 OSS、Paraformer、千问 API，也未执行真实云端端到端上传。Real 模式部署前需配置有效密钥与可访问的 OSS Bucket，并确保运行环境安装 FFmpeg。

## 5. 打包

新包：`KNote-视频模块MVP-2026-11-29.zip`（不覆盖 Final ZIP；本阶段收尾后生成新的候选包，不覆盖该包）。
排除项：`.env` / `.env.local`、数据库、日志、上传与临时媒体、`node_modules`、`dist`、`.venv`、`__pycache__`、`.pytest_cache`、ZIP 自身。

## 6. 安全与稳定性收尾（2026-11-29）

复查确认并修复了以下问题，未扩展视频功能，未改动音频路由、`run_asr_job()`、OSS / Paraformer / 笔记 / 题目 / PDF 模块。

### P0：ffprobe 探测失败不得放行

- 原行为：`probe_video_duration()` 在 ffprobe 缺失、启动失败、超时、非零退出、空输出或解析失败时返回 `0.0`，路由只在 `duration > 上限` 时拒绝，导致 0 秒被当成“未超限”，客户端 `meta.duration` 成为唯一安全边界。
- 现行为：只有取得有限且大于 0 的秒数才返回；否则抛出 `ffprobe_not_available`（503）或 `video_probe_failed`（422），路由删除已落盘临时视频，不创建任务、不写 OSS、不提交 ASR。
- 路径解析统一：默认命令名走 PATH；绝对路径检查可执行文件并取同目录 ffprobe；含分隔符的相对路径相对于工作目录；Windows 下 `ffmpeg.exe` 正确推导 `ffprobe.exe`。
- 新增 `ffprobe_available()`、`video_tools_available()`；音频 `/asr` 不调用这些检查。

### P1：任务错误信息不泄露服务器路径

- 原行为：`run_video_job()` 通用异常分支把 `f"{type(exc).__name__}: {exc}"` 写入任务 `error_message`，可能带出 `/tmp`、Windows 路径或命令行。
- 现行为：异常原文只通过 `logger.exception()` 写服务端日志；前端只收到稳定的中文提示“视频处理失败，请稍后重试……”。已知错误（无音轨 / 超时 / FFmpeg 缺失 / 时长超限）保留原有明确提示。
- 新增测试注入含 `/tmp/apocnote-video/private-test.mp4` 与 Windows 路径的 `OSError`，查询 `GET /jobs/{id}` 断言响应不含路径、异常类型或命令参数。

### P2：临时文件权限

- `_audio_temp_path()` 不再先删除 `mkstemp()` 文件，保留 0600 权限；FFmpeg 以 `-y` 覆盖该文件。
- 临时目录 POSIX 强制 0700，文件 0600；Windows 跳过 chmod，使用平台默认 ACL。
- 测试覆盖占位文件在提取期间存在、0600 / 0700 权限，以及真实 FFmpeg 覆盖预创建文件。

### P2：取消任务时终止 FFmpeg

- `extract_audio()` 改为 `asyncio.create_subprocess_exec`（仍是参数数组，无 `shell=True`）；取消或超时时先 `terminate`，5 秒未退出再 `kill`，并等待进程退出后才由 `run_video_job()` 的 `finally` 清理文件。
- 新增确定性取消测试与任务状态测试：取消后任务为 `failed` / `job_cancelled`，临时视频与 WAV 均删除，不产生 OSS 上传或 ASR 提交。

### 本次新增 / 修改文件

- `backend/app/services/video_service.py`：ffprobe 失败关闭、路径解析、asyncio 子进程取消、临时权限、通用错误脱敏。
- `backend/app/services/errors.py`：新增 `FFprobeNotAvailableError`、`VideoProbeError`。
- `backend/app/routers/video.py`：ffprobe 预检、探测失败清理、使用统一临时目录。
- `backend/app/config.py`：`video_tools_available` 配置属性。
- `backend/app/tests/test_video.py`：42 项视频测试。
- 文档：根 `README.md`、`backend/README.md`、`backend/.env.example`、`PROJECT_OVERVIEW.md`、`DEMO_GUIDE.md`、本报告。
- 前端：`src/components/upload/Dropzone.tsx`、`src/pages/UploadPage.tsx` 明确 Mock 视频“不真实提取音轨”；新增 `src/services/exportService.test.ts` 覆盖 PDF 导出标题设置、`print()` 调用与标题恢复（不替代浏览器真机排版验证）。

### 测试结果（真实执行）

```text
cd backend && python -m pytest
269 passed, 1 warning

npm test
126 passed (10 files)

npx tsc -b
通过

npm run lint
0 warnings / 0 errors

npm run build
通过（仅既有 chunk 体积提示）
```

本地 FFmpeg 4.4.2 / ffprobe 真实提取验证通过；ffprobe 的缺失、超时、非零退出、空输出、NaN / Infinity / 0 / 非数字路径均由测试替身覆盖，未调用真实云服务。

前端新增 2 项 PDF 导出单元测试，只验证 `exportNoteAsPdf()` 的标题设置、`print()` 调用与 `afterprint` 恢复逻辑，**未验证**真实浏览器打印对话框中的分页与排版效果。

Final 阶段在本报告基础上补充 `test_security.py` 4 项（全局未处理异常、ASR / 笔记后台兜底异常、`/health` 数据库路径脱敏），后端总数为 269；视频专项仍为 42 项。（以上为 2026-11-29 历史数字；2026-11-30 修复轮新增取消 / 竞态 / 跨循环 / Windows .exe / 崩溃清理 / 下游错误码等回归后，最新为后端 280 collected / 277 passed / 3 skipped、视频 53 collected / 50 passed / 3 skipped，见第 7 节与 `FINAL_ACCEPTANCE_REPORT.md`。）

### 尚存限制

- 本阶段仍**没有**执行真实 OSS / Paraformer / 千问端到端视频上传；“本地 FFmpeg 提取成功”不等于“真实云端视频笔记流程已验证”。
- 进程内信号量只限制单进程并发；多 worker / 多实例部署时需在反向代理或部署层另做并发与请求体限制。
- 取消测试使用可控的假子进程验证终止与等待逻辑；未在真实 Windows 主机上执行端到端取消测试，Windows 进程终止依赖 asyncio 默认 Proactor 事件循环。
- ffprobe 只读取容器 `format.duration`；极少数损坏文件可能仍能读出时长，最终由 FFmpeg 提取阶段再次失败关闭。
- 若反向代理未设置请求体上限，超大请求仍可能在到达 FastAPI 前占用代理磁盘；部署文档已注明，但本项目不提供公网部署方案。

## 7. Windows 稳定性修复（2026-11-30）

本轮只修 bug、补回归测试、同步文档；未改音频 `POST /api/v1/asr` 主流程，未改 OSS / Paraformer / 笔记 / 题目 / PDF 语义，未新增视频播放 / 回放功能（视频仍是「上传 → 提取音轨 → 笔记」）。

### 7.1 修复清单

1. **P1 探测阶段取消泄漏临时视频**（`backend/app/routers/video.py`）
   - 原行为：ffprobe 在线程池执行；协程取消后线程可能仍持有临时视频，Windows 下立即 `unlink` 会 `PermissionError [WinError 32]`，文件残留，异常还可能被吞成 500。
   - 现行为：探测 future 用 `asyncio.shield` 等待；取消时 `_settle_then()` 先等线程结束（宽限 5 秒），确认结束才删文件；线程仍未结束则挂 done-callback 延后删除，绝不先删被打开的文件。原始 `CancelledError` 原样上抛，不创建任务、不写 OSS、不提交 ASR。
   - 新增测试：`test_cancel_during_probe_cleans_temp_without_job_and_keeps_cancelled_error`、`test_cancel_with_probe_outliving_grace_never_unlinks_held_file`。
2. **P2 创建任务与后台调度的取消竞态**
   - 原行为：`await asyncio.to_thread(_create)` 期间取消，线程可能已把任务写库，但 `background_tasks.add_task` 永不执行 → 留下 `uploaded` 且无 worker 的孤儿任务，同时临时文件被删。
   - 现行为：创建任务同样走 shield + 取消收尾；任务已落库则标记 `failed`（`job_cancelled` / `job_creation_failed`）再删临时视频；`add_task` 前是纯同步代码，取消只在 await 点投递，不存在「任务建好但永不调度」窗口。
   - 新增测试：`test_cancel_while_creating_job_marks_it_failed_and_cleans_temp`（恰好 1 个任务、`failed`、`job_cancelled`、临时文件已删、无 OSS / ASR / 后台任务）。
3. **P2 模块级 `asyncio.Semaphore` 跨事件循环 RuntimeError（Python 3.13）**
   - 原行为：模块导入时创建信号量，事件循环绑定使第二个循环抛 `RuntimeError: ... is bound to a different event loop`。
   - 现行为：`_LoopSemaphore` 按事件循环惰性创建并清理已关闭循环条目；单循环内仍严格串行（并发峰值 1）。
   - 新增测试：`test_extract_semaphore_reusable_across_event_loops`（两次 `asyncio.run` 各 3 个竞争 worker，峰值均为 1）。
4. **P2 Windows 可执行文件识别过宽**
   - 原行为：Windows 下只检查「存在 + 可读」，`.bat` / `.cmd` / 无扩展名文本文件会被当成 FFmpeg。
   - 现行为：Windows 下只接受 `.exe`（PATH 结果同样校验），同目录 ffprobe 推导也只尝试 `.exe`；Linux / macOS 行为不变。
   - 新增测试：`test_windows_only_accepts_exe_as_ffmpeg`、`test_windows_ffprobe_must_be_exe`、`test_windows_path_lookup_rejects_cmd_and_bat`。
5. **P2 进程崩溃后的临时文件残留**
   - 原行为：服务被强杀时 `apocnote-video` 临时目录里的视频 / WAV 无人清理。
   - 现行为：启动 lifespan 调用 `cleanup_stale_temp_files()`，只删除 mtime 超过 24 小时的文件，失败只记日志不影响启动；`remove_temp_file()` 对 Windows `PermissionError` 有界重试（5 次 × 0.1 秒）后记日志。
   - 新增测试：`test_cleanup_stale_temp_files_removes_only_old_files`、`test_startup_cleans_stale_temp_files`。
6. **P3 音轨提取成功后的下游失败错误码混用**
   - 原行为：提取成功后转写 / 笔记 / 数据库异常也被写成 `video_extract_failed`，误导排查方向。
   - 现行为：提取阶段异常仍为 `video_extract_failed`；提取成功后下游兜底异常改用 `video_pipeline_failed`（文案「音轨已提取，但后续转写 / 笔记生成失败…」），异常原文只进服务端日志。
   - 新增测试：`test_downstream_failure_after_extract_uses_pipeline_error_code`、`test_extract_stage_unexpected_error_keeps_video_extract_failed_code`。
7. **上传并发 / 请求体上限（P2 可选，本轮只做文档说明，不改代码）**
   - 原因：Starlette 在进入路由函数前就把 multipart 请求体完整解析落盘，路由内 `Content-Length` 预检已无法阻止磁盘占用；真正的前置限制需要中间件并影响音频 `/api/v1/asr`，超出「不改音频主流程」约束。现状依靠单进程 `_LoopSemaphore(1)` 串行提取 + 路由内逐块大小检查（超限中止并删除半截文件）；生产部署须在反向代理设置请求体与并发上限（见「尚存限制」）。

### 7.2 Windows 实机测试（2026-11-30，本机真实执行）

- 环境：Windows 11（10.0.26200，x64）、Python 3.13.17、Node v26.13.1、npm 11.20.0；**未安装 FFmpeg / ffprobe**。
- 修复前基线：`test_ffprobe_candidate_maps_windows_ffmpeg_exe`、`test_relative_ffmpeg_path_uses_sibling_ffprobe` 因测试硬编码 POSIX 分隔符失败（267 passed / 2 failed）；已改为 `Path` / `ntpath` 平台无关断言，不放宽被测逻辑。
- 修复后：后端 `python -m pytest app/tests -q` → **277 passed, 3 skipped, 1 warning**（3 项为真实 FFmpeg 提取用例，因本机无 FFmpeg 按环境跳过，输出如实标注）；视频专项 `python -m pytest app/tests/test_video.py -q` → **50 passed, 3 skipped**。
- 前端：`npm test -- --run` → **126 passed（10 files）**；`npx tsc -b` 通过；`npm run lint` 0 warnings / 0 errors；`npm run build` 通过（单 chunk 555.51 kB 既有体积提示）。

### 7.3 本轮仍未验证

- 真实 OSS / Paraformer / DeepSeek 云端视频 E2E：本机无云端凭据，未执行，结论仍为「未验证」。
- 本机无 FFmpeg，真实音轨提取（mono / 16 kHz / 16-bit WAV）未在 Windows 实机复跑；该结论仍以 2026-11-29 Linux FFmpeg 4.4.2 验证为准。
- 浏览器 PDF 分页 / 公式排版仍需人工验收。
- 取消时的 Windows 进程终止依赖 asyncio Proactor 默认行为；自动化覆盖了「线程仍持有文件时不删除」的竞态，但未做真实长视频人工取消演练。

### 7.4 干净副本全量挂起排查与回归（2026-11-30）

- 现象：排除 `node_modules` / `dist` / `.pytest_cache` / `backend/data` / `.env` 的干净副本里，全量 pytest 在视频段（约第 38 项 `test_video_extract_failure_marks_job_failed_and_cleans_files` 附近）挂起；该用例单独跑约 1 秒通过。
- 复现结论（如实记录）：在本机现有测试环境（Python 3.13、pytest 9.2.0、pytest-asyncio 1.5.0、starlette 1.10.0）对干净副本做了多轮全量 / 视频专项 / 前 38 项子集 / 串行与并行压力运行，**未稳定复现原始挂起**；修复后干净副本全量两轮均正常结束且全绿（277 passed / 3 skipped，约 63s 与 40s）。原始挂起更可能来自环境差异（如依赖漂移：本机 httpx 0.29.0 vs `requirements.lock` 0.28.1）与下述隔离 / 清理缺陷的叠加，而非单一确定根因。
- 根因候选修复（不靠 timeout / skip / xfail 掩盖）：
  1. `run_video_job` 的 `finally` 清理改为 `await asyncio.to_thread(_cleanup)`：`remove_temp_file` 在 Windows 句柄占用时会 `time.sleep` 重试，原先同步调用会阻塞事件循环，可能拖住后续后台任务 / 测试 teardown。
  2. `_save_video` 失败 / 取消清理统一改用带重试的 `remove_temp_file`（含 `BaseException`，覆盖请求取消），不再直接 `Path.unlink`。
  3. `_settle_then` 的收尾 action 加 `threading.Lock` 幂等保护，二次取消不会重复投递清理。
- 回归：`test_video.py` 新增 autouse fixture `_extract_semaphore_released`，每个视频测试 teardown 断言 `_EXTRACT_SEMAPHORE` 在所有事件循环上的信号量都已回到满额；若上一个后台任务仍持有信号量 / 未真正结束（干净副本挂起的根因候选），会在测试内暴露成失败而不是拖死整轮全量。该 fixture 不新增测试函数，计数仍为视频 53 collected / 50 passed / 3 skipped、后端 280 collected / 277 passed / 3 skipped。
- 验证（干净副本与工作副本各跑全量 + 视频专项，均用 `-o addopts=""` 避免 `-qq` 吞掉汇总行）：
  - 工作副本：全量 `277 passed, 3 skipped, 1 warning in 107.79s`；视频 `50 passed, 3 skipped, 1 warning in 12.80s`。
  - 干净副本：视频 `50 passed, 3 skipped, 1 warning in 15.80s`；全量第一轮 `277 passed, 3 skipped, 1 warning in 62.98s`、第二轮 `277 passed, 3 skipped, 1 warning in 39.76s`，均正常结束。
