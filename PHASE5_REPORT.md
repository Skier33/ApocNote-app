# KNote 第五阶段验收报告（A–R）

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现已更名为 ApocNote（启示录-课迹）。本报告为历史记录，正文与交付物文件名保留当时的名称，未改写历史哈希与验收证据。


> 验收日期：2026-11-28
> 环境：Linux 云沙箱；前端 React 19 + Vite 8；后端 FastAPI + SQLite；真实云端为阿里云 OSS（北京）、百炼 Paraformer（华北2 北京）、DeepSeek 官方 API。
> 报告中的 PASSED 均来自本轮实际执行；未执行的项会明确写 SKIPPED，绝不把 SKIPPED 当 PASSED。所有密钥、签名 URL、`.env` 内容均未写入本报告。

## A. 阶段结论

| 验收项 | 结果 | 证据层级 |
| --- | --- | --- |
| OSS 私有上传 / 签名读 / 删除 / 地域一致 / 无残留 | **REAL_OSS_TEST=PASSED** | 真实云 |
| Paraformer 真实课堂音频转写 | **REAL_PARAFORMER_TEST=PASSED** | 真实云 |
| DeepSeek 真实笔记生成 | **REAL_AI_TEST=PASSED** | 真实云 |
| 前端完整真实业务 E2E | **REAL_E2E_TEST=PASSED** | 真实浏览器 + 真实云 |
| 失败路径浏览器 E2E（非法格式 / ASR 503） | **FAILURE_E2E_TEST=PASSED** | 真实浏览器（请求拦截） |
| Mock 演示链路回归 | **MOCK_E2E_TEST=PASSED** | 本地 Mock |
| 后端 pytest | 180 passed | 单元 / 集成 |
| 前端 Vitest | 84 passed / 6 files | 单元 |
| `npx tsc -b` / `npm run lint` / `npm run build` | 通过（0 error / 0 warning；构建仅 chunk 体积提示） | 本地构建 |
| 真实 E2E 浏览器控制台 | 0 error；2 个 blob 预览 URL 因主动 revoke 出现 `ERR_ABORTED`（非业务请求） | 真实浏览器 |

结论：第四阶段遗留的「真实链路最后一公里」已闭环。本轮没有改架构、没有替换 Provider / 地域、没有删除任何既有功能或测试；新增的是幂等保护、真实状态展示、阅读器回读 / 编辑、防连点与对应测试。

## B. 本轮实际改动

**后端**
- `app/routers/notes.py`：同一 `jobId` 已完成或处于题目提取阶段时，`POST /notes/generate` 直接返回已存笔记（日志注明「复用而不重复生成」），避免刷新 / 重试产生双份笔记。
- `app/tests/test_phase4_asr.py`：新增 `test_generate_note_is_idempotent_for_same_job`，锁住「二次生成不新增模型调用、笔记 id 不变、任务仍完成」。
- `scripts/live_check_phase4.py`：强化验收断言——Bucket ACL 必须为 private、签名 URL 可读且匿名访问 ≥400、删除后 HEAD 必须 404、OSS Region 与 Endpoint 必须一致、Paraformer 时间戳 / 说话人 / 时长必须合法、临时对象删除失败即 FAILED、OSS 前置失败时 Paraformer 明确 SKIPPED。

**前端**
- `src/services/audioJobRunner.ts`：新增 `jobStatusLabel()`，把 8 个后端状态映射为明确中文（含「课堂题目提取中」）。
- `src/hooks/useGeneration.ts`：把后端原始 `jobStatus` 写入 `GenerationProgress`。
- `src/pages/ProgressPage.tsx`：真实模式优先显示后端状态标签，不再用笼统阶段名覆盖；失败 / 完成 / 已停止各有明确文案。
- `src/pages/UploadPage.tsx`：`submitLock` + `submitting` 同步提交锁，按钮 loading 且禁用，双击只创建一个任务。
- `src/pages/ReaderPage.tsx`：本地无缓存时按 `noteId` 调 `GET /notes/{id}` 从后端回读；新增编辑面板（标题 / 摘要 / 本节总结），真实模式走 `PATCH /notes/{id}` 落库，失败保留编辑态并提示；路由参数变化时用 React 推荐的渲染期状态调整重置，避免 effect 内同步 setState。
- `src/services/audioJobRunner.test.ts`：新增 8 个状态标签的回归断言。
- `README.md`：补充第五阶段链路、真实 / Mock 演示流程、限制和正确的 `VITE_API_BASE`（必须含 `/api/v1`）。

**报告 / 交付**
- 新增本报告 `PHASE5_REPORT.md`；交付压缩包不含 `.env`、密钥、音频、SQLite、`node_modules`、`dist`。

## C. 云端配置完整性

仅检查变量名与是否为空，不打印值：

| 配置 | 状态 |
| --- | --- |
| `OSS_ACCESS_KEY_ID` / `OSS_ACCESS_KEY_SECRET` | 已配置 |
| `OSS_ENDPOINT=https://oss-cn-beijing.aliyuncs.com` / `OSS_BUCKET=knote-2026` / `OSS_REGION=cn-beijing` | 已配置且 Region 与 Endpoint 一致 |
| `BAILIAN_API_KEY` / `BAILIAN_WORKSPACE_ID` | 已配置；请求域名 `https://{workspace}.cn-beijing.maas.aliyuncs.com` |
| `BAILIAN_REGION=cn-beijing` / `PARAFORMER_MODEL=paraformer-v2` | 已配置；非北京地域会在启动时报错 |
| `AI_PROVIDER=deepseek` / `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL=https://api.deepseek.com` / `DEEPSEEK_MODEL=deepseek-flash` | 已配置 |
| `DASHSCOPE_API_KEY`（Qwen） | 未配置；本轮 provider 为 deepseek，未发生 Qwen 回退 |
| `oss_missing_env` / `bailian_missing_env` | 均为空 |

密钥只存在于后端进程环境 / `backend/.env`（权限 600，已被 gitignore）；前端只拿到 API 结果，不接触任何云密钥。

## D. OSS 真实测试

执行：

```bash
cd backend && python scripts/live_check_phase4.py --audio /data/uploads/...-1.m4a
```

真实输出（节选，无签名 URL）：

```
[config] OSS_ENDPOINT = https://oss-cn-beijing.aliyuncs.com
[config] OSS_BUCKET   = knote-2026
[config] OSS_REGION   = cn-beijing
[ok] OSS：Bucket ACL = private
[ok] OSS：上传成功；签名 URL 可读取；匿名访问被拒绝（HTTP 403）
[ok] OSS：临时对象已删除（HEAD 复核为 404）
REAL_OSS_TEST=PASSED
```

覆盖点：私有 Bucket ACL、随机对象键、签名 GET 非空、匿名 URL 被拒、Region/Endpoint 一致、删除后 HEAD 404、异常路径清理。E2E 中另在 `transcribing` 阶段用 HEAD 确认临时对象存在（200），任务结束后确认 404，`knote/asr/` 前缀对象数为 0。

## E. Paraformer 真实测试

同一脚本提交真实课堂音频到华北2（北京）：

```
[ok] Paraformer 已受理 task=8c341ae1-3d7c-4313-82da-3b1e449777fe model=paraformer-v2 region=cn-beijing
[step] status=PENDING → SUCCEEDED
[ok] 真实转写：772 字 / 40 段 / 210.0 秒；说话人 2 个（speaker_0, speaker_1）；首段 0.81-6.97s speaker_0
[ok] OSS：真实音频临时对象已删除（HEAD 复核为 404）
REAL_PARAFORMER_TEST=PASSED
```

校验内容：非空文本、分段非空、时长 > 0、每段 `0 ≤ start ≤ end ≤ duration+2`、说话人字段非空、业务空间域名正确、临时对象删除。音频实际时长 210 秒（3 分 30 秒），略高于任务建议的 1–3 分钟，但内容为同一段真实课堂录音，未做任何剪辑或伪造；这一点在 P 节如实记录。

## F. DeepSeek 真实测试

执行 `python scripts/live_check.py`（隔离 SQLite，结束后删除）：

```
[ok] 真实模型连通，模型回：{"pong": "KNote"}
[ok] health：provider=deepseek configured=True model=deepseek-flash
[ok] 真实生成：note_82bba9c2 章节=1 block=3 关键词=6 要点=2 标题=函数的极限
[ok] SQLite 重读一致
[ok] PATCH 编辑保存生效
[ok] 404 与任务状态正常（job=job_80b1c51d）
[ok] 已删除隔离库 backend/data/live_check.db
REAL_AI_TEST=PASSED
```

使用官方 `https://api.deepseek.com/chat/completions`、`deepseek-flash`、`response_format=json_object`、`thinking=disabled`；入参仅来自测试文本；结构化校验失败会报错而非回退示例数据。未配置 Qwen Key，但生成仍成功，证明没有回退到 Qwen。

## G. 真实前端 E2E（浏览器）

使用 Playwright + 系统 Chromium，前端以 `VITE_USE_MOCK=false`、`VITE_API_BASE=http://127.0.0.1:8000/api/v1` 启动。真实音频：3,386,960 字节 m4a。关键证据：

```
[upload] 文件读取完成
[job] 前端展示任务号 job_f4f582cb
[guard] 双击只创建 1 个任务（jobs=2，baseline=1）
[state] transcribing → generating_note → completed
[ui] 页面出现状态：音频上传中 / 语音识别中 / AI 整理笔记中 / 任务完成
[oss] 转写期间临时对象存在（HEAD 200，不打印 URL）
[note] job.note_id=note_613f11ed
[note] title='线性代数的向量与线性概念' chapters=3 keywords=7 takeaways=4 classQuestions=0
[ui] 摘要 / 章节 / 本节总结均来自真实笔记
[asr] 772 字 / 40 段 / 210 秒 / 说话人=['speaker_0','speaker_1']
[questions] 真实识别 0 道，题目模块按规则隐藏
[api] GET /jobs/{id}=completed，GET /notes/{id}=200
[oss] 任务结束后临时对象已删除（HEAD 404）；前缀 knote/asr/ 对象数=0
[edit] 阅读器保存成功，SQLite updated_at=1795859204005
[persist] 刷新后编辑内容仍在
[poll] 完成页 8 秒内无新的 /jobs 请求，轮询已停止
[pdf] 下载 PDF 触发浏览器打印导出 1 次
[restore] 清空 LocalStorage 后仍从后端 SQLite 读到笔记
[restart] 后端已重启，health notes=7
[restart] 重启后任务 completed、笔记可读、编辑内容保留
[console] errors=0
REAL_E2E_TEST=PASSED
```

逐步对应验收要求：
1. **上传**：真实 `jobId` 在进度页可见；SQLite `jobs` 新增 1 行；`transcribing` 阶段 OSS 临时对象存在。
2. **ASR**：真实状态推进；转写 772 字 / 40 段 / 210 秒 / 2 说话人；时间戳边界逐段校验通过。
3. **DeepSeek 笔记**：`ClassNote` 入库，标题 / 3 章节 / 7 关键词 / 4 总结均来自转写；阅读器逐项显示。
4. **课堂题目**：使用既有 `classQuestionService.ts`，未重写；真实音频只有设问句，识别 0 道，模块（含目录 / 统计）完全隐藏；非空场景由 Mock E2E 与 31 项单测覆盖。
5. **前端展示**：进度显示真实阶段；阅读器摘要 / 章节 / 总结齐全；编辑 → PATCH → 刷新仍在；PDF 打印调用 1 次。
6. **持久化**：清空 LocalStorage 后按 `noteId` 从后端恢复；重启后端后任务仍 `completed`、笔记与编辑内容仍可读，证明不是只存在 LocalStorage。

## H. 课堂题目真实结果与规则验证

真实 1.m4a 的转写中共有 10 个问号，均为「理解吗 / 是不是 / 什么」类引导性提问，没有完整题干，因此 `classQuestions=[]` 是正确业务结果，不是抽取失败。规则引擎回归（31 项）覆盖：

- `speaker_0` 主导时被识别为教师，`speaker_1` 的学生提问不进入题目；
- 例题 / 练习 / 作业 / 课堂提问的来源与题型；
- 答案与讲解仅在课堂明确给出时保留，否则为 `null`；
- 题干截断 → `needs_review=true`，不补条件；
- 重复讲解合并、时间戳取最早、选项仅来自教师；
- 空结果时阅读器不渲染模块。

Mock E2E 使用含例题的模拟转录稿，阅读器成功显示「课堂例题与习题」，证明非空路径可渲染；Mock 全程 0 个 `/api` 请求，证明两条链路隔离。

## I. SQLite / 任务状态机 / 重启恢复

- 8 状态：`uploaded → uploading_to_oss → submitting_asr → transcribing → generating_note → extracting_questions → completed / failed`，每次迁移落库（`jobs.status`、`oss_object_key`、`asr_task_id`、`transcript`、`note_id`）。
- `GET /jobs/{id}` 从 SQLite 读取；`completed` 必须由后端真实完成，前端 PATCH 成功后再轮询确认，绝不提前标成功。
- 真实 E2E 观察到 `transcribing → generating_note → completed`；`extracting_questions` 由 PATCH 请求瞬时写入并在单测中断言（`test_phase4_asr.py:332`），浏览器 2.5s 轮询未捕获到该瞬时状态，UI 标签由新增单测锁定为「课堂题目提取中」。
- 重启恢复：启动时把在途任务标记 `failed` + `server_restarted`（单测 `test_restart_marks_inflight_job_failed`）；已完成任务 / 笔记 / `noteId` 保持可读。真实 E2E 重启后 `health notes=7`，目标任务仍 `completed`。

## J. 幂等与重复提交防护

- **前端**：`submitLock` 在事件处理同步置位，按钮立即 loading + disabled；E2E 在同一 DOM 上连续两次 `click()`，SQLite 仅新增 1 个 job。
- **后端**：同一 `jobId` 已处于 `extracting_questions` / `completed` 且 `note_id` 有效时，`POST /notes/generate` 返回已有笔记；单测验证第二次 / 第三次调用不新增 AI 调用、note id 不变。
- **刷新恢复**：前端保存 `jobId`；若任务已 `completed` 直接读取笔记，若 `extracting_questions` 先取回笔记再补题目，均不重复生成（`audioJobRunner.test.ts` 覆盖）。

## K. 前端 UX / MVP 检查

- 上传页：格式 / 大小 / 时长提示；真实模式禁用「示例录音」并说明原因；课程名必填；按钮 loading / disabled；错误用红色提示 + toast。
- 进度页：真实任务号；真实状态标签（含课堂题目提取中）；后端无百分比时显示不确定态，不编数字；失败有明确原因与重试入口；取消明确说明只停本地轮询。
- 阅读器：摘要 / 章节目录 / 章节 / 公式 / 例题 / 易错点 / 本节总结 / 课堂题目（有才显示）；编辑面板；下载 PDF；无新增动画。
- Mock / 真实标记：进度页分别显示「Mock 演示」/「真实云端任务」；Mock 使用本地假进度，真实模式无任何假百分比。
- 失败路径（浏览器实测）：上传 `.txt` 被前端格式校验拦截并提示，未创建任务；合法音频 + ASR 请求被拦截为 503 时，进度页显示「任务失败」，不出现「任务完成 / 笔记已生成」，不伪造成功。

## L. 后端测试

```
cd backend && python -m pytest
180 passed, 1 warning in 6.70s
```

覆盖（本轮新增 1 项后）：契约 / 生成 / PATCH / 持久化重启 / health / null 契约 / 代理 / 配置 / DeepSeek 36 项 / 第四阶段 ASR（OSS 上传、Paraformer 提交查询、时间戳映射、临时对象删除、状态机、错误任务、密钥不泄露、幂等、重启恢复）/ 前端契约。没有修改既有测试期望，也没有删除测试。

## M. 前端测试与构建

```
npm test        → 6 files / 84 tests passed
npx tsc -b      → passed
npm run lint    → 0 warnings, 0 errors (67 files)
npm run build   → built in 388ms；index.js 539.93 kB / gzip 177.41 kB
```

新增回归：8 个后端状态的用户可读标签；此前已有真实任务编排 16 项、ASR 接口 8 项、课堂题目 31 项、文件校验 14 项、后端错误 11 项、Mock/真实切换 4 项。构建仍有单 chunk >500 kB 的提示，属已知性能提示，不影响产物。

## N. 性能与稳定性 10 项检查

| # | 检查 | 结果 |
| --- | --- | --- |
| 1 | 真实轮询间隔 2.5s，不用高频请求 | 通过；E2E 观察到状态推进，未出现请求风暴 |
| 2 | 完成后停止轮询 | 通过；完成页 8 秒内新增 `/jobs` 请求 = 0 |
| 3 | 取消 / 卸载中断轮询与定时器 | 通过；`AbortController` + epoch + timer cleanup，单测覆盖取消 / 卸载 |
| 4 | 超时不伪装成功 | 通过；前端 60 分钟上限，后端 Paraformer 30 分钟超时，超时错误码明确 |
| 5 | 网络抖动有限重试 | 通过；仅 0/502/503/504 连续最多 3 次，业务错误立即失败（单测） |
| 6 | 服务重启恢复 | 通过；在途任务标记 `server_restarted`，已完成任务 / 笔记可读 |
| 7 | SQLite 持久化与索引 | 通过；`jobs(status, created_at)`、`notes(course, updated_at)` 索引；E2E 重启后数据一致 |
| 8 | 长文本 / 大文件边界 | 通过；转录超 24,000 字符截断并标注；文件 2 GB / 12 小时前后端双校验；LLM 120s 超时 |
| 9 | 临时文件 / OSS 清理 | 通过；`/tmp/knote-asr` 为空；OSS 前缀对象数 0。运行时清理采用尽力而为：删除失败只记 warning，不把已成功的转写改成失败；`live_check_phase4.py` 的验收断言则更严格，删除或 HEAD 复核失败会判 FAILED |
| 10 | Mock / 真实隔离与日志安全 | 通过；Mock E2E 0 个 `/api` 请求；后端 / 前端 / E2E 日志检索密钥、AccessKey、`Signature=` 均为 0 次 |

未引入 Redis / Celery / K8s，符合阶段限制。

## O. 密钥与交付安全

- `backend/.env` 权限 600，被根 `.gitignore` 与 `backend/.gitignore` 排除；`.env.example` 仅占位符。
- 报告、README、测试输出不含真实 Key；OSS 只打印对象键与 HEAD 结果，不打印签名 URL。
- 交付 zip 排除 `.env`、`*.db`、音频（`*.m4a` 等）、`node_modules`、`dist`、`__pycache__`、`.pytest_cache`、日志。
- 真实 E2E / 单测中浏览器控制台 0 error；两个 `blob:` 音频预览请求的 `ERR_ABORTED` 来自主动 revoke 预览 URL，不是后端请求。

## P. 已知问题 / 与目标的差距

1. 真实验收音频为 210 秒，超出任务建议的 1–3 分钟上限 30 秒；因交付环境无 ffmpeg，未重新裁剪，使用完整真实录音，未伪造。
2. `extracting_questions` 状态持续时间极短，浏览器 2.5s 轮询未捕获到该瞬时状态，页面标签由单测锁定；状态本身已落库并有后端测试。
3. 真实音频没有完整习题，真实课堂题目为 0 是正确结果；非空展示由 Mock + 31 项规则测试证明，未用假题污染真实笔记。
4. 无 ASR 取消接口；「取消」只停前端轮询，云端任务可能继续。这是阶段限制，不是静默行为。
5. 单进程 + SQLite，无队列 / 多实例；并发大流量不在 MVP 范围。
6. 前端构建单 chunk ~540 kB 有体积警告；未做路由懒加载。
7. 课程 / 笔记列表仍部分依赖 LocalStorage；本轮只保证单篇笔记可后端回读与编辑落库。
8. 第一次 E2E 因前端 `VITE_API_BASE` 未包含 `/api/v1` 得到 404；已修正 README 并重跑通过，属配置文档问题，不是后端路由缺陷。
9. PDF 验证通过 stub `window.print` 计数；实际浏览器会弹打印面板，未在无头环境生成真实 PDF 文件。

## Q. 交付物与复现命令

**交付内容**
- 完整源码（前端 `src/` + 后端 `backend/` + 配置示例 + 脚本 + README + PHASE4/PHASE5 报告）。
- 不包含：真实密钥 / `.env` / SQLite / 课堂音频 / `node_modules` / `dist`。

**复现命令**

> 以下命令假设已经进入解压后的项目根目录。实际目录名以提交包解压后的文件夹名称为准，不一定是 `knote`（例如可能是 `KNote-比赛提交版-v7` 或最终提交包解压后的目录名）。

```bash
# 前端（在解压后的项目根目录执行）
npm ci
npm test
npx tsc -b
npm run lint
npm run build

# 后端
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # 填 OSS / 北京百炼 / DeepSeek
python -m pytest

# 真实云自检
python scripts/live_check_phase4.py --audio /path/to/classroom.m4a
python scripts/live_check.py

# 真实浏览器 E2E 为验收时执行的临时脚本（Playwright + 系统 Chromium），
# 未随交付包提供；可按 G 节步骤与断言复现，避免交付包引入额外运行时依赖。
```

**本轮最终命令结果**

| 命令 | 结果 |
| --- | --- |
| `python scripts/live_check_phase4.py --audio ...` | `REAL_OSS_TEST=PASSED` / `REAL_PARAFORMER_TEST=PASSED` |
| `python scripts/live_check.py` | `REAL_AI_TEST=PASSED` |
| 浏览器真实 E2E | `REAL_E2E_TEST=PASSED` |
| 浏览器失败路径 E2E | `FAILURE_E2E_TEST=PASSED` |
| 浏览器 Mock E2E | `MOCK_E2E_TEST=PASSED` |
| `python -m pytest` | 180 passed |
| `npm test` | 84 passed |
| `npx tsc -b` / `npm run lint` / `npm run build` | 通过 |

## R. 最终验收结论

第五阶段目标「真实业务闭环、云端验收与 MVP 稳定性」已达到：

- 三条真实云验收全部 PASSED，且是真调用而非模拟；OSS 私有性、签名访问、删除与 Region 一致性均有断言。
- 一条真实课堂音频通过前端完整跑通上传 → ASR → DeepSeek 笔记 → 题目规则 → 阅读器 → 编辑 → 刷新 / 清缓存 / 重启恢复 → PDF。
- 任务状态、幂等、防连点、超时、失败、轮询停止、Mock/真实隔离均有代码、单测或真实 E2E 证据。
- 没有密钥泄露、没有伪造结果、没有把空题目伪装成成功题目、没有修改既有测试期望来「变绿」。
- 已知限制在 P 节明确列出，均不影响本阶段 MVP 验收。

**本阶段停止，等待验收。**