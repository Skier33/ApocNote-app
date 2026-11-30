# KNote 第六阶段报告 · 比赛最终打磨与交付

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现已更名为 ApocNote（启示录-课迹）。本报告为历史记录，正文与交付物文件名保留当时的名称，未改写历史哈希与验收证据。


> 日期：2026-11-28  
> 范围：在不破坏 Phase 5 真实云端闭环的前提下，完成代码审查、真实 / Mock 隔离、比赛文档、最终回归与安全打包。  
> 真实云端测试：**本阶段未重跑**（遵循用户要求）；本文所有 PASSED 均来自本阶段实际执行或明确标注的 Phase 5 既有证据。

---

## A. 审查范围与方法 — PASSED

本阶段只做稳定性、演示与交付，不重写架构、不更换模型 / 数据库、不删除功能。实际审查：

- 前端核心流程：上传 → 进度 → 阅读 → 编辑 → 刷新恢复 → 课程 / 题库 / PDF。
- 服务层：`aiService`、`httpAiService`、`mockAiService`、`audioJobRunner`、`storageService`、`classQuestionService`。
- 后端关键路径：`/asr`、`/jobs/{id}`、`/jobs/{id}/transcript`、`/notes/generate`、`GET/PATCH /notes/{id}`、幂等与任务持久化。
- 页面文案与真实能力一致性：首页、侧边栏、上传页、进度页、阅读页、课程页、题库页。
- 真实 / Mock 数据边界：LocalStorage 播种、切换模式、示例笔记 / 题目 / 任务。
- 交付安全：`.env`、数据库、音视频、日志、`node_modules`、`dist`、密钥与签名 URL。

审查结论：Phase 5 真实链路未被破坏；发现并修复了 1 个 P0 级隔离问题、4 个 P1 级真实模式体验 / 死接口问题，以及若干 P2 文案与空状态问题。

---

## B. P0 / P1 问题与修复 — PASSED

### P0（演示真实性 / 数据边界）

| 问题 | 影响 | 修复 |
| --- | --- | --- |
| Mock 示例数据此前在所有模式下播种，真实模式首次打开会出现 5 份示例笔记、14 道示例题、示例课程 | 会把示例冒充真实结果，直接违反比赛真实性要求 | `main.tsx` 仅在 `usingMockApi` 时 `seed()`；真实模式调用 `purgeDemoData()` |
| 模式清理最初无条件删除待恢复任务 / 可能误删真实数据 | 真实任务刷新恢复可能失效，存在数据丢失风险 | 用 `note_* / note-*`、`q_* / q-*` 前缀区分来源；任务增加 `source: 'real' | 'mock'`，真实任务或已有 `jobId` 的任务一律保留 |
| Mock 模式可能混入真实笔记，或 `seed()` 覆盖真实数据 | 演示数据串台 | `seed()` 改为按 id 合并；Mock 读取层只展示 `note-*`，真实笔记保留但不混入演示 |

### P1（真实模式可用性）

| 问题 | 影响 | 修复 |
| --- | --- | --- |
| 题库页「重新生成题目」在真实模式调用不存在的 `/questions/generate` | 点击必 404，演示翻车 | 真实模式隐藏批量出题面板，改为说明「题目随笔记生成」并提供笔记入口；`regenerate` 增加真实模式防护 |
| 课程页在真实模式显示 0 笔记的示例课程 | 真实数据被示例课程稀释 | 真实模式只展示有笔记的课程；自建课程正确聚合 |
| 笔记页文案「全部保存在本机浏览器」 | 与真实 SQLite 持久化不符 | 改为按模式显示「演示数据保存在本机浏览器 / 真实笔记已写入后端 SQLite」 |
| 阅读页「生成题目 / 去智能题库」在真实模式指向空题库 | 引导到无效页面 | 真实模式改为「课堂题目」并滚动到笔记内题目章节；无题时显示「不会凭空补题」 |
| 首页「智能题库」数量取本地示例题库，真实模式显示 14 道假题 | 统计失真 | 真实模式改为统计笔记内真实 `classQuestions`，0 道也如实显示 |

### P2（演示体验）

- 首页、侧边栏移除「第一阶段演示版」等过期文案，按真实 / Mock 分别显示能力说明。
- 首页 7 天生成量为 0 时增加空状态，不再是一片空白柱状图。
- 首页课程为空时增加引导文案。
- 课程卡片在真实模式的「练一练」改为「看课堂题目」，回到笔记对应章节。
- 笔记删除确认文案改为「从本机列表移除」，不承诺云端删除（后端当前无 DELETE 接口）。

---

## C. 真实 / Mock 隔离验证 — PASSED

用 Playwright 在真实模式构建（`VITE_USE_MOCK=false`）注入「示例笔记 + 示例题目 + 真实笔记 + 真实任务」后刷新：

| 检查 | 结果 |
| --- | --- |
| 示例笔记 `note-001` / `note-002` 被清理 | 通过，仅保留 `note_737ad4f4` |
| 示例题目 `q-c1` 被清理 | 通过，题库剩 0 |
| 真实待恢复任务 `job_deadbeef` 保留 | 通过 |
| 真实笔记可在首页 / 笔记页 / 阅读器显示 | 通过 |
| 真实模式课程只显示有笔记课程 | 通过 |
| 真实模式题库显示 0 道并解释「题目随笔记生成」 | 通过 |

Mock 模式（`VITE_USE_MOCK=true`）注入真实 `note_*` 笔记后刷新：

- 首页 / 笔记页不出现该真实笔记，真实模式链接为 0。
- LocalStorage 中真实笔记仍保留（未被破坏），切回真实模式可继续使用。
- Mock 演示仍显示 5 份示例笔记、31 个知识点。

Mock 端到端（本阶段实际执行）：

- 载入示例录音 → 四阶段生成 → 阅读器显示「课堂例题与习题」 → 编辑标题保存 → 刷新后标题保留。
- 控制台错误 0；HTTP 4xx/5xx 响应 0。

---

## D. 前端视觉与响应式走查 — PASSED

使用 Playwright + Chromium，在 1440×1000 与 390×844 下检查：

| 页面 | 桌面横向溢出 | 移动横向溢出 | 控制台错误 |
| --- | --- | --- | --- |
| 首页 | 0 | 0 | 0 |
| 上传 | 0 | 0 | 0 |
| 笔记 | 0 | 0 | 0 |
| 课程 | 0 | 0 | 0 |
| 题库 | 0 | 0 | 0 |
| 阅读器 | 0 | 0 | 0 |

截图人工复核：首页、笔记、课程、题库、阅读器、上传页均正常；移动端阅读器工具栏会换行但无横向溢出。真实模式静态走查同样完成（示例笔记被清理、真实笔记与任务保留、空题库说明正确）。

> 真实模式静态走查时后端未启动，阅读器远程回读会产生 `ERR_CONNECTION_REFUSED` 控制台记录；这是预期网络错误，最终真实演示需同时启动后端。Mock 模式控制台错误为 0。

---

## E. 自动化测试 — PASSED

以下命令均为本阶段实际执行：

| 命令 | 结果 |
| --- | --- |
| `npm test` | 6 个测试文件，**84 passed** |
| `npx tsc -b` | 通过，无类型错误 |
| `npm run lint` | **0 warnings / 0 errors**（67 files） |
| `npm run build` | 构建成功（单 chunk 541.34 kB，超过 500 kB 提示，非错误） |
| `cd backend && python3 -m pytest` | **180 passed**（1 warning） |

未删除、跳过或修改任何既有测试来换取通过；本阶段没有新增测试文件。

---

## F. 关键流程与失败路径复核 — PASSED / SKIPPED（明确区分）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| Mock 上传 / 生成 / 编辑 / 刷新 | PASSED | 本阶段 Playwright E2E：无控制台错误、无 4xx/5xx |
| Mock 示例题目识别 | PASSED | 阅读器出现「课堂例题与习题」，示例转录识别非空 |
| 真实模式示例数据清理 | PASSED | 本阶段注入数据后刷新验证 |
| 真实云端成功链路 | SKIPPED（不在本阶段重跑） | Phase 5：`REAL_OSS_TEST / REAL_PARAFORMER_TEST / REAL_AI_TEST / REAL_E2E_TEST = PASSED` |
| 真实上传 / ASR / AI 失败路径 | SKIPPED（不在本阶段重跑） | Phase 5：`FAILURE_E2E_TEST=PASSED`，含格式、上传、ASR、模型失败 |
| 真实编辑 / 刷新 / 后端重启恢复 | SKIPPED（不在本阶段重跑） | Phase 5：编辑 PATCH、刷新恢复、后端重启恢复均 PASSED |
| 重复提交锁 / 幂等 | PASSED（代码保持）/ SKIPPED（未重跑真实） | Phase 5：双击只创建一个任务；同 job 重复生成复用笔记 |

> 本阶段没有真实云端 Key 的重新消耗，也没有把 Phase 5 的结果冒充为 Phase 6 新执行。

---

## G. 比赛文档 — PASSED

| 文件 | 内容 | 状态 |
| --- | --- | --- |
| `DEMO_GUIDE.md` | 演示前检查清单、8 步演示脚本（操作 / 预期界面 / 讲解词）、Mock 备用方案、真实 / Mock 标识对照、异常处理、0 道题诚实话术 | 完成 |
| `PROJECT_OVERVIEW.md` | 13 个章节：定位、背景、用户、功能、流程、架构、真实链路、质量校验、题目原则、数据、隔离与安全、测试、边界与规划 | 完成 |
| `PRESENTATION_SCRIPT.md` | 约 3 分钟口播稿，含时间轴、动作提示、Mock 话术、3 个追问答 | 完成 |
| `README.md` | 更新为比赛提交版；补充第六阶段说明、模式隔离、真实题库行为、文档入口 | 完成 |

---

## H. 安全与敏感信息检查 — PASSED

扫描范围：项目源码、文档、脚本、示例配置（排除 `node_modules` / `dist` / 数据库 / 真实 `.env`）。

| 检查 | 结果 |
| --- | --- |
| `sk-...` 真实 API Key | 0；仅测试中的 `sk-local-test` / `sk-ThisIsAFakeKey...` 等明显假值 |
| `LTAI...` AccessKey | 0 |
| `OSS_ACCESS_KEY_ID/SECRET` 实际值 | 0；`.env.example` 均为空占位 |
| `x-oss-signature` / `Signature=` 真实签名 URL | 0；仅 Phase 5 报告中「检索 0 次」的描述与测试假 URL |
| `backend/.env` | 存在但**不进入提交包** |
| 数据库 / 音视频 / 日志 | 不进入提交包 |
| `node_modules` / `dist` / `.pytest_cache` / `__pycache__` | 不进入提交包 |

---

## I. 提交包与干净安装 — PASSED

- 提交包：`KNote-比赛提交版.zip`
- 包内文件：135 个（源码、测试、配置示例、Phase 4/5/6 报告、三份比赛文档）
- 排除项已逐项核对：`.env`、`.env.local`、`backend/.env`、`.venv`、`venv`、`node_modules`、`dist`、`__pycache__`、`.pytest_cache`、`*.db`、`*.sqlite*`、真实音视频、日志、密钥 / AccessKey / 签名 URL。
- 干净安装验证（在与提交包内容一致的独立副本中实际执行）：
  - `npm ci`：added 69 packages，成功；
  - `npm run build`：成功（同样的 541 kB chunk 提示）；
  - `cd backend && python3 -m pytest`：**180 passed**。
- ZIP 内容复核：无 `.env`、无数据库、无音频、无 `node_modules`、无 `dist`。

---

## J. 真实云端回归与交付结论 — SKIPPED（按用户要求不重跑）

- Phase 6 **没有**重新运行真实 OSS / Paraformer / DeepSeek / 浏览器真实 E2E；Phase 5 的 PASSED 证据继续有效，详见 `PHASE5_REPORT.md`。
- Phase 6 的代码改动集中在：模式隔离、真实模式文案 / 入口、空状态、课程聚合与题库防护；未改动 ASR / OSS / 模型调用 / 数据库结构 / 任务状态机。
- 最终结论：**比赛提交版可交付**。真实链路以 Phase 5 验收为准；现场演示按 `DEMO_GUIDE.md` 执行，云端异常时明确切换 Mock，不冒充真实结果。

### 遗留限制（如实说明）

1. 真实任务依赖外部云服务；现场网络 / 额度不足时只能使用明确标注的 Mock。
2. 笔记列表仍以本机 LocalStorage 缓存为主；跨浏览器列表同步未实现，直接访问 `note_*` URL 可回读后端笔记。
3. 后端没有删除笔记接口；前端「删除」只移除本机列表。
4. 后端单进程 + SQLite，无任务队列 / 取消 / SSE；在途任务在服务重启后会被标记失败。
5. 前端构建单 chunk 约 541 kB，超过 Vite 500 kB 建议值，但不影响构建与运行；代码拆分留待后续。
6. 真实课堂题目规则引擎只在前端；后端 `classQuestions` 不做模型生成，避免编题。

---

### 关键文件改动清单

```
新增：DEMO_GUIDE.md
新增：PROJECT_OVERVIEW.md
新增：PRESENTATION_SCRIPT.md
新增：PHASE6_REPORT.md
修改：README.md
修改：src/main.tsx
修改：src/types/index.ts
修改：src/services/storageService.ts
修改：src/pages/HomePage.tsx
修改：src/pages/UploadPage.tsx
修改：src/pages/CoursesPage.tsx
修改：src/pages/NotesPage.tsx
修改：src/pages/QuestionBankPage.tsx
修改：src/pages/ReaderPage.tsx
修改：src/components/layout/Sidebar.tsx
修改：src/components/notes/NoteCard.tsx
```