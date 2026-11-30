# KNote 第四阶段验收报告（A–N）

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现已更名为 ApocNote（启示录-课迹）。本报告为历史记录，正文与交付物文件名保留当时的名称，未改写历史哈希与验收证据。


> 生成时间：2026-11-27。真实云服务凭据未随仓库提供；所有真实云测试结果为 **SKIPPED**，不是 PASSED。

## A. 已实现功能

- 课堂音频上传统一走 `POST /api/v1/asr`（multipart：`file` + `meta` + `hint`），服务端重新校验扩展名 / MIME / 体积 / 时长，使用随机安全 object key 写入**私有 OSS**，快速返回 `{ jobId, status: "uploaded", message }`。
- 后台由 FastAPI `BackgroundTasks` 推进 `uploading_to_oss → submitting_asr → transcribing`，提交 Paraformer 时使用短期签名 GET URL，不公开 Bucket、不向浏览器暴露 OSS 凭据。
- 接入华北2（北京）百炼 Paraformer 异步录音文件识别：提交、查询、检查 `task_status` 与 `results[].subtask_status`、下载 `transcription_url`、按官方结果映射为前端 `TranscribeResult`。
- 严格映射：`properties.original_duration_in_milliseconds` → `duration`（毫秒→秒）；`transcripts[].sentences[].begin_time/end_time` → `segments[].start/end`（毫秒→秒，不使用 0/1 猜测）；`speaker_id` → `speaker_N`；不编造时间戳，不丢弃合法分段。
- 单个 `job_id` 贯穿上传、ASR、笔记生成、题目回写：`uploaded / uploading_to_oss / submitting_asr / transcribing / generating_note / extracting_questions / completed / failed`，每次迁移均持久化；失败保存 `error_code` / `error_message`。
- 新增 `GET /api/v1/jobs/{job_id}` 与 `GET /api/v1/jobs/{job_id}/transcript`（仅 ASR 成功后可读，未完成返回 409 `transcript_not_ready`）。
- 保留第三阶段双提供商 AI：`AI_PROVIDER=qwen|deepseek` 与 `AIClient` 协议未改；`POST /notes/generate`、`GET/PATCH /notes/{id}`、`GET /notes` 保留，生成与 PATCH 可携带 `jobId` 推进任务阶段。
- 前端保留 `classQuestionService.ts` 规则引擎，用真实 ASR 分段调用 `extractQuestionsFromTranscript()`，结果经 `PATCH /notes/{id}` 的 `classQuestions` 回写；无题时回写 `[]`。
- 前端真实模式不再使用假进度：按 2.5s 轮询真实任务，`progress === null` 时显示不确定态，不编造百分比；支持刷新后按 `jobId` 恢复、停止轮询式取消、瞬时网络错误最多 3 次重试，任务未到 `completed` 绝不显示成功。
- Mock 模式保留原有逐字假转写与 `animate()` / `stageDurations` 假进度，行为与之前一致，与真实模式完全分流。
- 音频限制：真实模式仅 MP3 / WAV / M4A / AAC / OGG / FLAC，服务端重新校验，≤2GB、≤12h；拒绝视频；不引入 FFmpeg、不做 Bilibili 解析。

## B. 新增文件

后端：

- `backend/app/routers/asr.py`
- `backend/app/services/asr_service.py`
- `backend/app/services/asr_pipeline.py`
- `backend/app/services/job_repository.py`
- `backend/app/services/oss_service.py`
- `backend/app/tests/test_phase4_asr.py`
- `backend/scripts/live_check_phase4.py`

前端：

- `src/services/apiError.ts`
- `src/services/audioJobRunner.ts`
- `src/services/audioJobRunner.test.ts`
- `src/services/fileService.test.ts`
- `src/services/httpAiService.phase4.test.ts`

## C. 修改文件

后端：

- `backend/app/config.py`（OSS / 百炼北京 / Paraformer 配置、缺失项检测、密钥指纹）
- `backend/app/database.py`、`backend/app/models/db.py`（新增 `jobs` 表，复用既有初始化）
- `backend/app/models/schemas.py`（Job 契约、`classQuestions` / `jobId` 入参）
- `backend/app/main.py`（异常处理 / 生命周期 / 路由挂载 / 重启恢复）
- `backend/app/routers/health.py`（OSS / ASR 配置状态，不泄露密钥）
- `backend/app/routers/jobs.py`（持久化任务查询、转写读取）
- `backend/app/routers/notes.py`（生成 / PATCH 与任务阶段联动）
- `backend/app/services/note_service.py`、`backend/app/services/contract.py`、`backend/app/services/errors.py`
- `backend/requirements.txt`（`dashscope==2.1.2`、`oss2==2.19.1`）
- `backend/.env.example`（新增 OSS / 百炼 / Paraformer 变量，密钥值为空）
- `backend/pytest.ini`（显式设置 pytest-asyncio fixture loop scope）
- `backend/README.md`

前端：

- `src/types/index.ts`（`AudioJobStatus` / `AudioJob` / `AudioJobCreated` / `NotePatchRequest` / 可选服务方法）
- `src/services/httpAiService.ts`（`/asr` multipart、任务 / 转写 / PATCH 调用）
- `src/services/fileService.ts`（Mock / 真实两套文件校验）
- `src/data/options.ts`（音频扩展名、2GB / 12h 上限）
- `src/hooks/useGeneration.ts`（Mock / 真实分流，真实任务编排与恢复）
- `src/components/ui/Progress.tsx`（不确定进度）
- `src/pages/ProgressPage.tsx`（真实阶段 / 取消 / 错误 / 转写展示）
- `src/pages/UploadPage.tsx`、`src/components/upload/Dropzone.tsx`（真实模式音频限制与私有 OSS 说明）
- `README.md`

## D. OSS 真实测试状态

**SKIPPED**。运行 `python scripts/live_check_phase4.py`（无 `backend/.env`）输出：

```text
REAL_OSS_TEST=SKIPPED
[skip] OSS 未配置，缺少：OSS_ACCESS_KEY_ID, OSS_ACCESS_KEY_SECRET, OSS_ENDPOINT, OSS_BUCKET
```

缺少：`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET`、`OSS_ENDPOINT`、`OSS_BUCKET`。脚本的 OSS 自检流程已就绪（合成 0.2s WAV → 私有桶上传 → 短期签名 GET → 删除），但本次**没有执行任何真实 OSS 请求**，不能视为通过。OSS 地域需按 Bucket 实际地域单独填写，不随百炼北京改变。

## E. Paraformer 真实测试状态

**SKIPPED**。同一脚本输出：

```text
REAL_PARAFORMER_TEST=SKIPPED
[skip] Paraformer 未配置，缺少：BAILIAN_API_KEY, BAILIAN_WORKSPACE_ID
```

实际配置与实现口径：

- 地域：`cn-beijing`（华北2 北京），`BAILIAN_REGION` 填其他值启动即报错。
- 模型：`paraformer-v2`。
- 请求域名：`https://{BAILIAN_WORKSPACE_ID}.cn-beijing.maas.aliyuncs.com`；`BAILIAN_WORKSPACE_ID` 必须来自百炼控制台，本仓库未提供示例值，因此当前“实际域名”无法确定。
- SDK：`dashscope 2.1.2`（`Client(api_key=..., workspace=..., region="cn-beijing")`）；查询使用官方 SDK 的 `audio.asr.jobs.fetch`。官方 REST 文档与 SDK 2.1.2 在查询动词上存在差异（REST 文档写 POST，SDK 内部使用 GET），代码注释已记录，以实际 SDK 为准。
- 已开启时间戳校准：`timestamp_alignment_enabled: true`；`diarization_enabled` 默认开启；`language_hints` 仅在 `paraformer-v2` 发送。
- 未提供真实 `--audio` 音频；本次没有提交任何真实 ASR 任务，不能视为通过。

## F. DeepSeek 真实生成状态

**SKIPPED**。运行 `AI_PROVIDER=deepseek python scripts/live_check.py` 输出：

```text
REAL_AI_TEST=SKIPPED
PROVIDER=deepseek
REASON=DEEPSEEK_API_KEY_NOT_CONFIGURED
```

原因：没有 `backend/.env`，未配置 `DEEPSEEK_API_KEY`；Qwen 同样为 `DASHSCOPE_API_KEY_NOT_CONFIGURED`。第三阶段的双提供商代码与 179 项后端测试仍通过，但**没有进行任何真实 DeepSeek / Qwen 生成请求**，不能报告真实模型成功。真实调用需自行复制 `.env.example`、填写对应 Key 后重跑。

## G. 前端真实集成

已完成，且与 Mock 严格分流：

- `useGeneration` 按 `usingMockApi` 走 `runMock` / `runReal`；`runMock` 保留原假进度与逐字转写。
- 真实链路：`POST /asr` → `GET /jobs/{id}`（2.5s）→ `GET /jobs/{id}/transcript` → `POST /notes/generate`（带 `jobId`）→ 前端 `extractQuestionsFromTranscript()` → `PATCH /notes/{id}`（`classQuestions` + `jobId`）→ 继续轮询直到后端 `completed` 才显示成功并进入阅读器。
- 进度：`progress === null` 时只显示不确定动画，不显示百分比；`stagePercent` 直接来自服务端。
- 刷新：LocalStorage 保存 `jobId`，可恢复轮询；`completed` 任务优先取本地笔记，缺失时 `GET /notes/{id}`；`extracting_questions` 状态直接续做题目抽取，避免重复生成笔记。
- 取消：仅停止前端轮询并明确提示“服务器没有取消接口，云端任务仍会继续”；可重新继续。
- 错误：业务失败立即展示错误码 / 消息；状态 0 / 502 / 503 / 504 最多连续重试 3 次；超时与网络错误可恢复；未完成任务绝不显示为成功。
- 已通过本地单元测试覆盖完整编排、恢复、失败、重试、超时、取消与进度映射。**未进行真实云端端到端联调**（缺少 OSS / 百炼 / AI 凭据与真实音频），因此真实前端集成状态为“代码完成、单测通过、真实 E2E 未验证”。

## H. 课堂题目状态

已完成且保持既有规则：

- `src/services/classQuestionService.ts` 原样保留，未移植到 Python，未重写规则引擎。
- 真实模式输入为 Paraformer 的真实 `segments`（时间、说话人、文本），不是 Mock 或笔记摘要。
- 只有真实转写中识别出的题才会出现；无题返回 `[]`，前端整个模块（标题、目录项、统计）不渲染。
- 保留合并重复题、题型 / 来源判定、答案与讲解仅在课堂明确给出时展示、缺失答案保持 `null`、`needs_review`、最早时间戳、`repeated_at` 等规则；不由 AI 编造题目。
- 结果通过 `PATCH /api/v1/notes/{id}` 的 `classQuestions` 持久化，`NotePatchRequest` 已支持该字段，契约未破坏。
- 前端课堂题目相关单测 28 项全部通过；没有真实 ASR 文本下的云端实测记录。

## I. SQLite 任务持久化

- 新增 `jobs` 表：`job_id`(PK)、`status`、`current_stage`、`progress`、`stage_percent`、`original_filename`、`file_size`、`file_type`、`oss_object_key`、`asr_task_id`、`transcript`、`note_id`、`error_code`、`error_message`、`created_at`、`updated_at`。
- 状态严格限定为八种：`uploaded / uploading_to_oss / submitting_asr / transcribing / generating_note / extracting_questions / completed / failed`。
- 建表复用既有 DB 初始化；每次状态迁移落库；失败保存错误码与消息；重启后可读取历史任务。
- 重启时无法续跑的中间态任务会被标记为 `failed` 并写明原因，不会内存态丢失或被误判为成功。
- 未使用 Redis / Celery；ASR 后处理在 FastAPI `BackgroundTasks` 中运行，不阻塞主进程其他请求；同一 `job_id` 贯穿上传 / ASR / 笔记 / 题目。
- 原音频不落本地数据库；转写文本仅在 ASR 成功后入库；OSS 对象在转写完成后删除，删除失败只记日志，不改变转写成功状态。

## J. 后端测试

- `python -m pytest`：**179 passed**（含 `test_phase4_asr.py` 25 项），仅有 1 条来自第三方 `fastapi.testclient` / `httpx` 的弃用警告，非本项目代码。
- 覆盖：OSS 未配置 / 上传失败 / 签名 URL、Paraformer 提交请求形状（专属域名、Bearer、`X-DashScope-Async`、时间戳校准、`language_hints` 仅 v2）、`PENDING/RUNNING/SUCCEEDED/FAILED` 与 `subtask_status`、超时 / 限流 / 畸形响应、毫秒→秒与 `speaker_id` 映射、任务状态迁移与落库、重启恢复、`/asr` 格式 / 体积 / 时长 / 空文件校验、`/jobs/{id}/transcript` 未完成 409、`PATCH` 回写 `classQuestions`、错误信封与密钥 / 签名 URL 防泄露。
- 测试全部为本地替身 / 契约 / MockTransport，**不是真实云测试**；真实 OSS / Paraformer / AI 测试状态见 D、E、F，均为 SKIPPED。

## K. 前端测试

- `npm test`：**6 个文件、80 项全部通过**（`audioJobRunner` 15、`httpAiService.phase4` 8、`classQuestionService` 28、`fileService` 14、`httpAiService` 11、`aiService` 4）。
- `npx tsc -b`：通过，无类型错误。
- `npm run lint`：0 warnings / 0 errors。
- `npm run build`：构建成功；仍有单 chunk >500kB 的提示（非失败）。
- 前端测试为服务 / 纯逻辑 / 接口形状测试，运行时不依赖真实浏览器 DOM（项目未引入 jsdom / React Testing Library），**不是真实云端 E2E 测试**。

## L. 密钥安全

- 仓库当前 **0 个 tracked 文件、0 个 commit**（`git status` 全部为 untracked），因此不存在“历史提交泄露密钥”的问题，也不存在已 tracked 的 `.env`。
- 根 `.gitignore` 覆盖 `.env`、`.env.*`（例外 `!.env.example`）、`backend/data/`、`*.db / *.sqlite`、`backend/uploads/`、`backend/tmp/`、音频扩展名、`*.zip`；`backend/.gitignore` 再兜底 `.env` 与 `data/`。
- `git check-ignore -v` 已确认 `backend/.env`、`backend/data/knote.db`、`.env.local`、`node_modules` 均被忽略。
- 磁盘上不存在 `backend/.env`；`backend/.env.example` 所有密钥变量值为空，只有占位符与说明。
- 工作树扫描仅发现测试桩里的假值（如 `sk-local-test`、`sk-from-dotenv`），不是真实密钥。
- 没有提交真实音频、真实转写或真实签名 URL；运行时签名 URL 不写日志、不返回前端。
- 风险 / 建议：当前仓库尚无初始提交，首次 `git add -A` 前仍应人工确认忽略规则生效（本次已验证）；生产部署请使用 KMS / Secrets Manager，勿把 `backend/.env` 发到聊天或提交到任何远端。若曾把真实 Key 写入 shell 历史或外部日志，建议轮换。

## M. 未解决问题

1. 缺少真实云端凭据：`OSS_ACCESS_KEY_ID / OSS_ACCESS_KEY_SECRET / OSS_ENDPOINT / OSS_BUCKET`、`BAILIAN_API_KEY / BAILIAN_WORKSPACE_ID`、`DASHSCOPE_API_KEY` / `DEEPSEEK_API_KEY`，导致 OSS、Paraformer、DeepSeek 真实测试全部 SKIPPED。
2. `BAILIAN_WORKSPACE_ID` 必须由用户在百炼控制台复制；未填写前无法确定实际专属请求域名，也不能发起真实 ASR。
3. 未进行真实音频的端到端联调（上传 → ASR → 笔记 → 题目 → 阅读器），因此真实时延、限流、超大文件表现、真实分段质量均未验证。
4. 后端没有任务取消接口：前端取消只停止轮询，云端任务继续；用户需要重新进入任务继续查看。
5. 服务重启时，处于中间态且无法续跑的任务会被标记为 `failed`（带原因），不做断点续跑。
6. 真实进度可能只有阶段没有精确百分比，前端按不确定态展示；这是设计选择，不是缺失。
7. 官方 REST 文档与 DashScope SDK 2.1.2 在查询动词上存在差异（POST vs 内部 GET），当前以 SDK 行为为准并已在代码注释记录；若官方后续统一，需要回归。
8. 前端测试未覆盖真实浏览器 DOM 与真实网络，只覆盖服务层与纯逻辑。
9. Vite 构建仍有单 chunk >500kB 的提示，未做代码拆分。
10. 未验证真实 OSS 私有桶策略、CORS、生命周期规则与跨地域访问延迟；这些必须由部署者用真实资源确认。

## N. 剩余 MVP 缺口

- 账号 / 登录 / 多用户隔离与鉴权（当前无鉴权，仅适合本地或内网演示）。
- 服务端限流、配额、计费、滥用防护与结构化日志脱敏。
- 任务取消、SSE / WebSocket 实时推送、失败自动重试策略、队列化（当前 SQLite + BackgroundTasks 单机方案）。
- OSS 生命周期自动清理与更长期的对象审计；当前是转写成功后立即删除临时对象。
- 视频音轨抽取（FFmpeg）、Bilibili 解析（本阶段明确不做）。
- 课堂题目抽取的服务端化（当前按任务要求保留在前端规则引擎）。
- 服务端 PDF 导出、课程 / 笔记服务端 CRUD 与分页搜索。
- 真实云端 CI / 自动化验收（当前真实测试脚本需人工填凭据运行）。
- 生产部署方案（反向代理、HTTPS、密钥托管、监控告警、备份）。