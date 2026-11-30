# PHASE7_REPORT — 安装兼容性、演示环境与最终稳定性修复

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现已更名为 ApocNote（启示录-课迹）。本报告为历史记录，正文与交付物文件名保留当时的名称，未改写历史哈希与验收证据。


> 项目：KNote（课迹）· 第七阶段
> 日期：2026-11-28
> 结论：P0 启动问题已修复；全新锁定环境可启动并通过 207 项后端测试；前端 108 项测试、类型检查、Lint 与构建通过；最终提交包见本文件随附的 `KNote-比赛提交版-v7.zip`。

> **Final 阶段补充**：第七阶段只完成了 OSS Endpoint 的地域解析，未验证 oss2 对 Bucket 三级域名的实际 URL 构造；当时仍会产生双 Bucket。Final 阶段已通过 `normalize_oss_endpoint()` 与 `_make_url()` 集成测试修复，详见 `PHASE_FINAL_REPORT.md`。本报告中的 207 / 108 项测试为第七阶段历史结果，不代表 Final 阶段数量。

## 状态总览

| 章节 | 内容 | 状态 |
| --- | --- | --- |
| A | 复查发现的问题 | PASSED |
| B | 实际修复的问题 | PASSED |
| C | 修改文件清单 | PASSED |
| D | 配置启动测试结果 | PASSED |
| E | Windows 命令验证结果 | SKIPPED |
| F | CORS 与局域网验证结果 | PASSED |
| G | AI 动态状态展示结果 | PASSED |
| H | Storage 与 ErrorBoundary 测试结果 | PASSED |
| I | Python 依赖锁定结果 | PASSED |
| J | 前后端回归结果 | PASSED |
| K | 真实云端测试状态 | SKIPPED |
| L | 最终 ZIP 安全检查 | PASSED |
| M | 剩余限制 | PASSED（已如实记录） |

说明：本阶段没有执行任何真实 DeepSeek / 百炼 / OSS 请求，也没有读取、打印、复制或索取真实 API Key、AccessKey 或签名 URL。UI 验收使用临时假配置，仅验证页面行为。

---

## A. 复查发现的问题 — PASSED

已按第七阶段指令复查源码、配置、文档与测试，确认以下问题：

1. **P0：`.env.example` 直接启动失败。** `CORS_ORIGINS=...` 与 `PARAFORMER_LANGUAGE_HINTS=zh,en` 会被 pydantic-settings 2.16.3 先按 JSON 解码，再交给 `field_validator(mode="before")`，导致 `SettingsError`，全新安装无法启动。
2. **局域网 / 手机访问被 CORS 拒绝。** 默认只允许 `localhost:5173` 与 `127.0.0.1:5173`，手机通过 `192.168.x.x:5173` 打开时请求被浏览器拦截。
3. **前端写死 DeepSeek。** 后端默认 `AI_PROVIDER=qwen`，但 Sidebar / HomePage 的真实模式文案固定显示 DeepSeek，与实际配置不一致。
4. **Windows 命令缺失。** README 主要是 Linux / macOS 命令，PowerShell、CMD、`py -0p`、执行策略与 `.env.local` 写法不完整。
5. **OSS Endpoint 地域判断误伤 Bucket 域名。** `live_check_phase4.py` 使用 `host.startswith("oss-<region>")`，`knote-2026.oss-cn-beijing.aliyuncs.com` 会被误判为地域不一致。
6. **文档把上传写成浏览器直传 OSS。** 实际实现是浏览器 multipart 上传到 FastAPI，再由后端写入私有 OSS。
7. **PHASE5_REPORT 对运行时清理描述过严。** 运行时 `cleanup_object()` 删除失败只记 warning；只有 `live_check_phase4.py` 自检的删除 / HEAD 复核失败才判 FAILED。
8. **`purgeDemoData()` 未处理课程与设置。** 真实模式清理可能遗留 Mock 课程；`seed()` 每次播种都会覆盖 `settings`，切回 Mock 会重置用户的风格 / 详略偏好。
9. **缺少顶层 ErrorBoundary。** 页面子树渲染异常可能导致白屏，错误也不会被记录。
10. **依赖未锁定且测试依赖第三方 Bug。** `requirements.txt` 只有范围；`test_proxy_env.py` 直接断言 httpx 0.28.1 对 `[::1]` 的特定异常行为，httpx 修复后测试会反向失败。
11. **文档计数与阶段信息陈旧。** README / backend README / PROJECT_OVERVIEW 仍写 84、180、179 项测试与第六阶段。

---

## B. 实际修复的问题 — PASSED

1. **P0 配置解析。** `backend/app/config.py` 为 `cors_origins` 与 `paraformer_language_hints` 增加 `NoDecode`，新增 `_parse_string_list()` 显式解析：支持逗号分隔、JSON 字符串数组、空值回落默认、去重、丢弃空项、非法格式报错并指出字段；进程环境变量优先级保持不变。`.env.example` 可直接加载。
2. **CORS / 局域网。** 保留本机默认来源，未使用 `allow_origins=["*"]`；新增 `test_cors.py` 覆盖 localhost、127.0.0.1、已配置局域网来源、未配置来源与预检；README / backend README 增加「局域网 / 手机演示」章节，明确 IP 替换、`0.0.0.0` 监听、防火墙、`VITE_API_BASE` 与可信局域网安全提醒。
3. **AI 提供商动态显示。** 新增 `healthService.ts` 与 `useBackendHealth.ts`，Sidebar 与 HomePage 共用；Qwen / DeepSeek / 未配置 / 后端不可达 / Mock 状态均按 `/api/v1/health` 展示，Mock 模式不请求健康接口；文案只写「已配置」，不宣称云端已连通。
4. **Windows 文档。** README 与 backend README 增加 PowerShell / CMD 两套命令：`py -0p`、`py -3 -m venv`、执行策略临时放行、`.venv\Scripts\activate.bat`、`python -m uvicorn`、`.env.local` 的 PowerShell / CMD 写法；保留 Linux / macOS 命令并明确区分系统。
5. **OSS Endpoint 地域检查。** `oss_service.py` 新增按域名结构解析的 `oss_endpoint_region()` / `oss_region_mismatch()`：支持 `oss-cn-beijing.aliyuncs.com`、`bucket.oss-cn-beijing.aliyuncs.com`、`-internal` 与大小写；拒绝上海等真实不匹配；自定义域名按现有设计跳过；`live_check_phase4.py` 改为复用该逻辑。
6. **OSS 上传文案。** README、backend README、PROJECT_OVERVIEW、DEMO_GUIDE 与实际实现统一为「浏览器上传到后端，由后端写入私有 OSS」。
7. **PHASE5_REPORT 修正。** 明确运行时删除失败只记 warning、不改变已成功的任务结果；`live_check_phase4.py` 的删除 / HEAD 验证失败判 FAILED；未修改第五阶段运行时行为。
8. **Storage 隔离。** `purgeDemoData()` 清理 Mock 笔记 / 题目 / 任务与确定属于 Mock 的课程，保留真实 `note_*` / `q_*`、真实任务、与真实笔记关联的课程及用户自定义课程；`seed()` 仅在 settings 不存在时写入默认值，不再覆盖用户偏好。
9. **ErrorBoundary。** 新增顶层 class ErrorBoundary（`getDerivedStateFromError` + `componentDidCatch`），包裹整个 App；fallback 显示「页面出现了一点问题」「请刷新页面，或返回首页重新进入。」，提供刷新与返回首页操作；日志不包含密钥、签名 URL 或录音内容。
10. **依赖锁定与代理测试。** 新增 `backend/requirements.lock`（67 个包，基于实际通过测试的 Python 3.12.13 环境）；`requirements.txt` 保留并补充 `pydantic-settings>=2.6`；重写代理测试，只验证 KNote 自身的 `NO_PROXY` 解析、回环直连、公网代理与 `trust_env=False`，不再断言 httpx 特定版本的 Bug。
11. **文档同步。** README 阶段标题与第七阶段摘要、测试计数 108 / 207、构建体积 550.60 kB；backend README 测试计数与新测试说明；PROJECT_OVERVIEW 测试表、目录与阶段说明；DEMO_GUIDE 演示检查与报告索引。新增本报告。

---

## C. 修改文件清单 — PASSED

### 后端

| 文件 | 变更 |
| --- | --- |
| `backend/app/config.py` | `NoDecode` + `_parse_string_list()`；CORS / 语言提示解析与错误信息 |
| `backend/app/tests/test_config.py` | 补充 10 项配置解析测试（`.env.example`、逗号、JSON、空值、去重、优先级、错误） |
| `backend/app/tests/test_cors.py` | 新增 5 项 CORS / 局域网测试 |
| `backend/app/services/oss_service.py` | 新增 Endpoint 地域解析与不一致判断 |
| `backend/app/tests/test_oss_endpoint.py` | 新增 13 项 OSS Endpoint 测试 |
| `backend/scripts/live_check_phase4.py` | 复用 `oss_region_mismatch()`；移除重复字符串判断与无用导入 |
| `backend/app/tests/test_proxy_env.py` | 删除 httpx 0.28.1 Bug 断言；新增 `[::1]` 受控测试 |
| `backend/requirements.txt` | `pydantic-settings>=2.6,<3.0` |
| `backend/requirements.lock` | 新增，67 个固定版本包，含平台标记 |
| `backend/.env.example` | CORS / 语言提示 / OSS Endpoint 与地域说明 |

### 前端

| 文件 | 变更 |
| --- | --- |
| `src/services/aiService.ts` | 导出 `resolveMockMode()` / `usingMockApi`，供健康状态判断复用 |
| `src/services/healthService.ts` | 新增：`/health` 请求、15 秒缓存、状态文案、提供商名称 |
| `src/services/healthService.test.ts` | 新增 11 项状态测试 |
| `src/hooks/useBackendHealth.ts` | 新增：共享健康状态 Hook |
| `src/components/layout/Sidebar.tsx` | 改为动态健康状态 |
| `src/pages/HomePage.tsx` | 首页 hero / QuickLink 使用动态 AI 名称 |
| `src/services/storageService.ts` | `seed()` 保留 settings / 合并课程；`purgeDemoData()` 保留真实课程 |
| `src/services/storageService.test.ts` | 新增 8 项隔离 / 设置测试 |
| `src/components/ui/ErrorBoundary.tsx` | 新增顶层兜底组件 |
| `src/components/ui/ErrorBoundary.test.tsx` | 新增 5 项测试 |
| `src/main.tsx` | 用 ErrorBoundary 包裹 BrowserRouter / App |

### 文档

| 文件 | 变更 |
| --- | --- |
| `README.md` | 第七阶段标题与摘要；Windows / 局域网章节；锁文件安装；计数与构建体积 |
| `backend/README.md` | Windows / 局域网；OSS Endpoint 与地域；代理说明；测试计数；上传流程 |
| `PROJECT_OVERVIEW.md` | 测试表、目录、阶段说明、运行命令 |
| `DEMO_GUIDE.md` | 动态提供商文案、启动命令、报告索引 |
| `PRESENTATION_SCRIPT.md` | 真实模式提供商动态说明 |
| `PHASE5_REPORT.md` | 运行时清理与自检删除验证的边界 |
| `PHASE7_REPORT.md` | 本报告（新增） |

---

## D. 配置启动测试结果 — PASSED

### P0 复现与修复

修复前，在 pydantic-settings 2.16.3 下加载含逗号列表的 `.env.example` 会产生 `SettingsError: error parsing value for field "cors_origins" from source "DotEnvSettingsSource"`。修复后使用 `NoDecode` 与显式解析器，不再提前 JSON 解码。

### 全新锁定环境

- Python：3.12.13（与 `requirements.lock` 头部基线一致）
- 全新虚拟环境：`/tmp/knote-phase7-venv`
- 安装命令：`python -m pip install -r requirements.lock`
- `pip check`：`No broken requirements found.`
- 隔离副本：`/tmp/knote-phase7-fresh`，仅复制源码、测试、脚本与 `.env.example`，不包含真实 `.env` / 密钥

### 配置加载

```text
CORS= ['http://localhost:5173', 'http://127.0.0.1:5173']
HINTS= ['zh', 'en']
PROVIDER= qwen
```

执行方式：将 `.env.example` 复制为 `.env`，在隔离副本中运行：

```bash
python -c "from app.config import get_settings; print(get_settings().cors_origins)"
```

结果：成功，无 `SettingsError`。

### 启动与健康检查

- 启动：`uvicorn app.main:app --host 127.0.0.1 --port 8125`，临时 SQLite 数据库
- `GET /api/v1/health`：**HTTP 200**
- `status=degraded`（未填任何真实密钥，符合预期）
- `ai.provider=qwen`、`ai.configured=false`、`ai.keySource=missing`
- `asr.ossConfigured=false`、`asr.bailianConfigured=false`、`region=cn-beijing`
- 服务日志无 `SettingsError`；未读取真实密钥，未发起任何真实云服务请求

### 配置测试

`app/tests/test_config.py` 共 **24 项**，其中本阶段新增 / 扩展覆盖：真实 `.env.example` 直接加载、逗号 CORS、JSON CORS、空 CORS 默认、去重与空项、逗号 / JSON 语言提示、空提示默认、进程环境优先于 `.env`、非法 JSON 错误包含字段名、JSON 数组元素必须为字符串。

---

## E. Windows 命令验证结果 — SKIPPED

**未在真实 Windows 主机上执行**，因此不标记 PASSED。已完成静态一致性核对：

- 命令使用 `py -3`，避免 `python` 指向 Microsoft Store 占位符；提供 `py -0p` 查看已安装版本。
- PowerShell 激活脚本路径 `.\.venv\Scripts\Activate.ps1`，执行策略被拦截时给出 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`（仅当前进程）。
- CMD 激活路径 `.venv\Scripts\activate.bat`。
- 安装命令与 `requirements.lock` 一致：`python -m pip install -r requirements.lock`；README 同时保留 `requirements.txt` 的范围升级说明。
- 启动命令使用 `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`，不依赖 Scripts 目录是否在 PATH。
- 前端 PowerShell / CMD 均提供 `.env.local` 写法与 `npm run dev`，与 `package.json` 脚本一致。

结论：文档步骤完整、命令与项目文件一致；真实 Windows 运行验收需在有 Windows 环境的机器上补做。

---

## F. CORS 与局域网验证结果 — PASSED

`backend/app/tests/test_cors.py` 共 5 项，全部通过：

1. 默认允许 `http://localhost:5173`。
2. 未配置来源（局域网）不返回 `Access-Control-Allow-Origin`。
3. 已配置局域网来源的 GET 与预检均允许。
4. 未配置局域网来源的预检返回 400。
5. 默认配置不包含通配符 `*`。

代码检查：`backend/app/main.py` 使用 `allow_origins=conf.cors_origins`，默认值来自 `DEFAULT_CORS_ORIGINS`，没有关闭 CORS 或使用 `"*"`。

局域网文档覆盖：后端 `--host 0.0.0.0:8000`、Vite `0.0.0.0:5173`、`CORS_ORIGINS` 加入 `http://192.168.1.100:5173`（示例，需替换）、前端 `VITE_API_BASE=http://192.168.1.100:8000/api/v1`、防火墙放行 5173 / 8000、可信局域网安全提醒。**未在沙箱中连接真实手机 / 真实路由器**；物理设备验收需在演示现场按 DEMO_GUIDE 检查表执行。

---

## G. AI 动态状态展示结果 — PASSED

### 前端测试

`src/services/healthService.test.ts` 共 **11 项**，覆盖：

- `provider=qwen` → `Qwen`
- `provider=deepseek` → `DeepSeek`
- `configured=false` → 「未配置」
- 请求失败 → 「后端状态未知」
- Mock 模式 → 不调用 `fetch`
- 加载态文案
- 真实模式成功解析 provider
- 后端不可达 / HTTP 错误 / 响应结构非法

### 浏览器验收（假配置，无真实云调用）

在临时后端上仅配置假值，使用 Chromium 无头浏览器读取渲染后的 DOM：

| 场景 | 实际显示 |
| --- | --- |
| `AI_PROVIDER=qwen`，已配置 | `真实模式 · AI：Qwen（已配置） · OSS：已配置 · Paraformer：已配置` |
| `AI_PROVIDER=deepseek`，已配置 | `真实模式 · AI：DeepSeek（已配置） · OSS：已配置 · Paraformer：已配置` |
| `AI_PROVIDER=qwen`，未填密钥 | `真实模式 · AI：Qwen（未配置） · OSS：已配置 · Paraformer：已配置` |
| 后端停止 | `真实模式 · 后端状态未知，请检查服务` |
| Mock 模式 | `Mock 演示模式 · 本地模拟数据` |

Mock 模式浏览器网络日志中 `/api/v1/health` 请求数为 **0**；页面不再出现固定 DeepSeek 文案（DeepSeek 场景下 Qwen 出现次数为 0）。`configured` 只表示字段已填写，文案统一使用「已配置」，没有宣称「云端已连接」。

---

## H. Storage 与 ErrorBoundary 测试结果 — PASSED

### Storage 隔离（8 项）

`src/services/storageService.test.ts` 覆盖：

- Mock 示例笔记清理、真实 `note_*` 笔记保留。
- Mock 题目清理、真实 `q_*` 题目保留。
- Mock 课程清理、与真实笔记关联的课程保留、自定义课程保留。
- 真实任务保留、Mock 任务删除。
- `purgeDemoData()` 不触碰 settings。
- 第一次 `seed()` 写入默认 settings。
- 真实 → Mock 切换后已有 settings 保留。
- 再次 `seed()` 恢复演示数据，同时保留真实笔记与自定义课程。

### ErrorBoundary

- 单元测试 **5 项**：`getDerivedStateFromError` 状态切换、正常子树渲染、错误后 fallback、fallback 不含敏感字符串、`componentDidCatch` 记录错误。
- 受控浏览器验收：临时入口渲染 `<ErrorBoundary><ControlledBrokenChild /></ErrorBoundary>`，子组件主动 `throw`；Chromium 渲染结果包含「页面出现了一点问题」「请刷新页面，或返回首页重新进入。」以及「刷新页面」「返回首页」操作，未出现内部错误消息。临时入口文件已在验收后删除，不进入提交包。

---

## I. Python 依赖锁定结果 — PASSED

- 锁文件：`backend/requirements.lock`
- 包数量：**67**
- 基线：Python **3.12.13**（实际通过全部后端测试的环境）
- 安装：`python -m pip install -r requirements.lock`
- `pip check`：`No broken requirements found.`
- 全新虚拟环境安装后，在隔离副本运行后端全量测试：**207 passed**
- 直接依赖保持：FastAPI 0.165.0、Uvicorn 0.54.0、Pydantic 2.14.4、pydantic-settings 2.16.3、SQLAlchemy 2.1.9、httpx 0.28.1、python-dotenv 1.2.3、dashscope 2.1.2、oss2 2.19.1、python-multipart 0.0.34、pytest 9.2.0、pytest-asyncio 1.5.0、Starlette 1.10.0
- 平台标记：`uvloop` 仅在非 Windows / 非 Cygwin / 非 PyPy 安装；`colorama` 仅在 Windows 安装。
- `requirements.txt` 保留范围约束，未删除；README / backend README / 安装说明均已改为优先使用锁文件。
- 锁文件不包含任何真实密钥，只有包名与版本。

`test_proxy_env.py` 已重写为 KNote 自身行为测试（共 27 项），不再断言 httpx 0.28.1 的特定 Bug；在 httpx 0.28.1 下通过。代理测试验证 `NO_PROXY` 的 `[::1]` 不会导致客户端构造失败、回环地址直连、公网请求仍按配置走代理、`trust_env=False`。

---

## J. 前后端回归结果 — PASSED

### 后端

```text
207 passed, 1 warning in 6.36s
```

- 当前锁定依赖环境：207 passed。
- 全新虚拟环境 + 隔离副本：207 passed（1 warning 为依赖弃用提示，与本阶段修改无关）。
- 未删除测试、未跳过失败测试、未修改期望值强行通过。

### 前端

在项目根目录执行 `npm ci` 后：

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 单元测试 | `npm test`（Vitest） | **108 passed / 9 files** |
| 类型检查 | `npx tsc -b` | 通过 |
| Lint | `npm run lint`（Oxlint） | 0 warnings / 0 errors |
| 构建 | `npm run build` | 通过 |

测试文件分布：audioJobRunner 16、httpAiService.phase4 8、classQuestionService 31、fileService 14、httpAiService 11、aiService 4、healthService 11、storageService 8、ErrorBoundary 5。

构建产物：`dist/assets/index-*.css` 56.05 kB；`dist/assets/index-*.js` 550.60 kB（gzip 181.04 kB）。构建成功，仍有单 chunk 超过 500 kB 的提示；未在本阶段引入代码拆分。

---

## K. 真实云端测试状态 — SKIPPED

按第七阶段指令，本阶段**默认不执行真实云端测试**，且未获得单独批准，因此：

- 未调用真实 DeepSeek API。
- 未调用真实阿里云百炼 Paraformer。
- 未进行真实 OSS 上传、签名访问或删除。
- 未执行完整真实云端 E2E。
- 未读取、打印、复制或索取任何真实 API Key、AccessKey 或签名 URL。

第五阶段已交付的真实云端证据仍见 `PHASE5_REPORT.md`（`REAL_OSS_TEST=PASSED`、`REAL_PARAFORMER_TEST=PASSED`、`REAL_AI_TEST=PASSED`、`REAL_E2E_TEST=PASSED`），但**不得表述为第七阶段重新执行的结果**。UI 验收中的 Qwen / DeepSeek 后端均为临时假配置，health 返回 `configured` 只代表字段已填写，不代表云端可访问。

---

## L. 最终 ZIP 安全检查 — PASSED

提交包：`KNote-比赛提交版-v7.zip`（与 SHA-256 校验文件同目录）。

已执行：

- 使用独立暂存目录打包，排除 `.env`、`.env.local`、`backend/.env`、`.venv` / `venv`、`node_modules`、`dist`、`__pycache__`、`.pytest_cache`、`*.db` / `*.sqlite`、真实音视频、日志、临时文件。
- `unzip -t` 完整性检查通过。
- 必需文件检查：前端源码、后端源码、全部测试、`requirements.txt`、`requirements.lock`、`backend/.env.example`、`README.md` 与全部比赛文档、`package.json`、`package-lock.json` 均在包内。
- 禁止内容扫描：未发现 `.env` / `.env.local` / `backend/.env`、`node_modules`、`dist`、数据库、音视频、日志或密钥文件。
- 敏感信息扫描：未发现真实 API Key、AccessKey、私钥或签名 URL；仅存在测试用假值 / 文档占位符。
- ZIP 的实际文件数、大小与 SHA-256 以交付目录中的 `.sha256` 文件和最终汇报为准（报告不写入自身 ZIP 的哈希，避免自引用）。

---

## M. 剩余限制 — PASSED（已如实记录）

1. **真实云端未在第七阶段复跑。** 第五阶段证据只能证明当时的云端链路；本阶段未获批准，未调用真实 OSS / Paraformer / DeepSeek。演示前仍应跑 `scripts/live_check_phase4.py` 与 `scripts/live_check.py`。
2. **Windows 实机验收未执行。** 文档命令已与项目文件静态核对，但沙箱是 Linux；Windows 上的 `py` 版本、PowerShell 策略、防火墙弹窗仍需现场确认。
3. **物理手机 / 局域网未在沙箱验证。** 已验证 CORS 策略、监听地址与文档步骤，但未连接真实手机和路由器；现场受 AP 隔离、防火墙与网络策略影响。
4. **`configured` 不等于云端可达。** `/health` 只证明配置字段存在；UI 只显示「已配置」，实际连通性需通过真实自检或真实任务确认。
5. **构建体积提示。** 单 JS chunk 550.60 kB，超过 Vite 500 kB 建议值；构建成功，但未做代码拆分。
6. **单进程 MVP。** FastAPI + SQLite，无鉴权、无任务队列、无多租户；仅适合可信局域网 / 小规模演示。
7. **前端列表仍以 LocalStorage 为主。** 真实笔记可从后端按 ID 回读，但跨浏览器列表同步、课程 / 笔记服务端分页仍是后续工作。
8. **真实 ASR 限制。** 单文件 2 GB / 12 小时，30 分钟未完成会超时；服务重启时在途任务会标记失败，不能续跑。
