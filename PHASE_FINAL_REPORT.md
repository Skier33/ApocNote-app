# KNote Final 阶段验收报告

> 更名说明（2026-11-29）：项目原名 KNote（课迹），现已更名为 ApocNote（启示录-课迹）。本报告为历史记录，正文与交付物文件名保留当时的名称，未改写历史哈希与验收证据。


> 验收日期：2026-11-29
> 环境：Linux 云沙箱；Python 3.12.13；Node.js + Vite 8；后端 FastAPI + SQLite；OSS SDK oss2 2.19.1。
> 本报告只记录 Final 阶段实际执行的结果。未执行的项明确写 SKIPPED，绝不把 SKIPPED 当 PASSED。

## 状态总览

| 项目 | 状态 |
| --- | --- |
| 1. Final 阶段目标 | PASSED |
| 2. 复查发现的问题 | PASSED |
| 3. OSS 双 Bucket 问题根因 | PASSED |
| 4. Endpoint 归一化方案 | PASSED |
| 5. OSS SDK `_make_url()` 集成测试 | PASSED |
| 6. `live_check_phase4.py` 修复 | PASSED |
| 7. 文档修改清单 | PASSED |
| 8. Windows 安装命令修改 | PASSED |
| 9. 首页 / 侧边栏身份文案 | PASSED |
| 10. 后端测试 | PASSED |
| 11. 前端测试 | PASSED |
| 12. TypeScript / Lint / Build | PASSED |
| 13. 文档一致性检查 | PASSED |
| 14. 真实云测试 | SKIPPED |
| 15. 未解决问题与风险 | NOT_APPLICABLE |
| 16. 最终提交包文件清单 | PASSED |

---

## 1. Final 阶段目标

**状态：PASSED**

本阶段是最终稳定性与交付阶段，不新增产品功能、不改变产品定位，只做以下收尾：

1. 修复已确认的 OSS Bucket 三级域名双 Bucket URL 问题，统一 Endpoint 归一化实现。
2. 补齐 oss2 SDK 真实 `_make_url()` URL 构造集成测试，锁定最终 URL host。
3. 修复 `live_check_phase4.py` 中未定义的 `_oss_host()` 并让匿名 URL 与 SDK 实际构造一致。
4. 统一 Windows 安装命令为 `requirements.lock`，补齐 Python 解释器与虚拟环境说明。
5. 修正阶段标题、Linux / macOS 命令标签、PHASE5 目录说明与 DEMO_GUIDE 虚拟环境步骤。
6. 清理首页 / 侧边栏的虚构身份信息。
7. 全文核对文档与实际代码，执行前后端全量回归。
8. 生成 `PHASE_FINAL_REPORT.md`、`KNote-比赛提交版-Final.zip`、ZIP 完整性 / 敏感信息扫描结果与 SHA-256。

---

## 2. 复查发现的问题

**状态：PASSED**

以当前代码为准复查，确认以下问题：

| 编号 | 问题 | 影响 |
| --- | --- | --- |
| F1 | `OssService._get_bucket()` 把配置的 Bucket 三级域名原样传给 `oss2.Bucket` | SDK 二次拼接 Bucket，产生 `knote-2026.knote-2026.oss-cn-beijing.aliyuncs.com`，真实上传 / 签名 URL 无法连接 |
| F2 | `test_oss_endpoint.py` 只验证地域解析与字符串，不验证 SDK 最终 URL | 双 Bucket 问题没有被测试拦住 |
| F3 | `live_check_phase4.py` 调用未定义的 `_oss_host(conf)` | 自检脚本运行到匿名访问检查时抛 `NameError` |
| F4 | 自检脚本手工拼接匿名 URL，未复用 SDK 的 URL 构造 | 可能与业务上传 / 签名 URL 不一致，也无法发现双 Bucket |
| F5 | README、backend README、PROJECT_OVERVIEW 的 Windows 安装仍默认 `requirements.txt` | 与“推荐 requirements.lock”的说明冲突，新环境无法复现固定版本 |
| F6 | README 后端标题、目录树注释、backend README 标题仍写“第三 / 第四阶段” | 低估已完成阶段，评委无法看到第五至第七阶段成果 |
| F7 | Linux / macOS 后端命令块缺少系统标签 | Windows 用户可能直接复制 `source .venv/bin/activate` |
| F8 | PHASE5_REPORT 复现命令假设目录名固定为 `knote` | 解压后的实际目录可能是 `KNote-比赛提交版-v7` 或 Final 包目录 |
| F9 | DEMO_GUIDE 的 pytest / uvicorn 命令未明确先激活虚拟环境 | 现场可能误用全局 Python 或 Microsoft Store 占位符 |
| F10 | `HomePage.tsx` 出现“早上好，林同学”；`Sidebar.tsx` 出现“林同学”“计算机科学与技术 · 大二” | 展示虚构身份，与真实产品能力不符 |
| F11 | 文档测试数量仍为第七阶段的历史 207 项后端 | 与 Final 阶段实际 223 项不一致 |
| F12 | `.env.example` 对 `OSS_ENDPOINT` 的说明未写明三级域名前缀必须与 `OSS_BUCKET` 一致 | 用户可能配置不匹配前缀并得到模糊错误 |
| F13 | README / backend README 的 Windows 说明未提示 `python` 可能指向 Microsoft Store 占位符 | 现场创建虚拟环境失败时缺少排查路径 |
| F14 | PHASE7_REPORT 对 OSS Endpoint 的描述容易被理解为已验证真实 SDK URL | 历史结论边界不清，可能误导 Final 验收 |

---

## 3. OSS 双 Bucket 问题的根因

**状态：PASSED**

`oss2.Bucket(auth, endpoint, bucket, region=...)` 假定 `endpoint` 是**地域 Endpoint**，SDK 内部会按 `<bucket>.<endpoint>` 规则生成访问 URL。原实现直接传入：

```text
https://knote-2026.oss-cn-beijing.aliyuncs.com
```

SDK 再次拼接 Bucket 名后得到：

```text
https://knote-2026.knote-2026.oss-cn-beijing.aliyuncs.com/knote%2Fasr%2Fprobe.wav
```

该域名不存在，DNS / TCP 连接失败。第七阶段只解析了地域，没有验证 SDK 的最终 URL 构造，因此历史测试未暴露该问题。

---

## 4. Endpoint 归一化方案

**状态：PASSED**

在 `backend/app/services/oss_service.py` 中新增唯一可信实现：

```python
normalize_oss_endpoint(endpoint: str, bucket_name: str) -> str
```

规则：

1. 缺协议时补 `https://`，去掉尾部 `/`；协议、端口、内网标记保留。
2. 使用 `urllib.parse.urlparse` 解析 host，按域名标签判断，不做字符串替换。
3. 标准地域域名 `https://oss-cn-beijing.aliyuncs.com` 原样返回。
4. `<bucket>.oss-cn-beijing.aliyuncs.com` 且前缀与 `OSS_BUCKET` 完全一致时，剥离为 `https://oss-cn-beijing.aliyuncs.com`。
5. 三级域名前缀与 `OSS_BUCKET` 不一致时抛 `ValueError`，错误信息同时指出前缀和 `OSS_BUCKET`，不静默忽略。
6. 自定义域名 / 非 `aliyuncs.com` 域名原样返回，不误判为 OSS 域名。
7. 内网域名 `oss-cn-beijing-internal.aliyuncs.com` 与对应三级域名正确处理。
8. `oss_endpoint_region()` / `oss_region_mismatch()` 保留；`_get_bucket()` 归一化后继续校验地域，地域不一致时抛 `ValueError`。

`OssService._get_bucket()` 现在只使用归一化后的 Endpoint 创建 Bucket，业务上传、签名 URL、删除对象与自检脚本共享同一实现；`__all__` 导出 `normalize_oss_endpoint`、`oss_endpoint_region`、`oss_region_mismatch`。

---

## 5. OSS SDK `_make_url()` 集成测试结果

**状态：PASSED**

`backend/app/tests/test_oss_endpoint.py` 从 8 项扩展到 **29 项**，新增真实 `oss2` SDK 集成测试：只使用假 AccessKey / Secret 构造 `Bucket`，不发起网络请求，断言 SDK 最终 URL 的 host。

使用假密钥实际运行得到的最终 URL：

| 配置的 `OSS_ENDPOINT` | SDK 最终 URL | 最终 host |
| --- | --- | --- |
| `https://oss-cn-beijing.aliyuncs.com` | `https://knote-2026.oss-cn-beijing.aliyuncs.com/knote%2Fasr%2Fprobe.wav` | `knote-2026.oss-cn-beijing.aliyuncs.com` |
| `https://knote-2026.oss-cn-beijing.aliyuncs.com` | `https://knote-2026.oss-cn-beijing.aliyuncs.com/knote%2Fasr%2Fprobe.wav` | `knote-2026.oss-cn-beijing.aliyuncs.com` |
| `http://knote-2026.oss-cn-beijing-internal.aliyuncs.com` | `http://knote-2026.oss-cn-beijing-internal.aliyuncs.com/knote%2Fasr%2Fprobe.wav` | `knote-2026.oss-cn-beijing-internal.aliyuncs.com` |

覆盖项：

- 标准地域 Endpoint：保持原样，SDK URL host 为单 Bucket。
- Bucket 三级域名：剥离前缀，SDK URL host 不存在 `knote-2026.knote-2026`。
- 内网 Endpoint：保留 `http` 协议与 `-internal` 地域标签。
- 缺协议、大小写、尾部斜杠回归：归一化结果稳定。
- Bucket 前缀与 `OSS_BUCKET` 不一致：`normalize_oss_endpoint()` 与 `_get_bucket()` 均抛 `ValueError`。
- 地域不匹配（如北京 Bucket 配上海 Endpoint）：`_get_bucket()` 拒绝。
- 自定义域名 / 非阿里云仿冒域名：不被误判，原样返回。
- `live_check_phase4.py` 匿名 URL：用真实 SDK 与 Fake Bucket 验证 `_make_url()` 输出 host。

定向执行结果：`29 passed, 1 warning in 0.06s`。

---

## 6. `live_check_phase4.py` 修复内容

**状态：PASSED**

1. 删除未定义的 `_oss_host(conf)` 调用，源码中已无该符号。
2. 新增可测试辅助函数 `_anonymous_object_url(bucket, bucket_name, key)`：优先调用 Bucket 实例的 `_make_url(bucket_name, key, slash_safe=True)`，缺失时明确抛 `RuntimeError`。
3. 匿名访问 URL 直接复用 `_get_bucket()` 返回的真实 SDK Bucket 实例，与业务上传 / 签名 URL 使用同一套归一化逻辑，不再手工拼接域名。
4. `_get_bucket()` 的配置异常被捕获并转为 `[fail]`，脚本输出 FAILED，不产生 traceback 崩溃。
5. 保留私有 Bucket 验证：上传临时对象、签名 URL 可读、匿名访问被拒绝、删除对象后 HEAD 复核。
6. 不打印 AccessKey、Secret、签名 URL；失败信息只包含异常类型与脱敏后的描述。

---

## 7. 文档修改清单

**状态：PASSED**

| 文件 | 修改内容 |
| --- | --- |
| `README.md` | 标题改为“比赛提交版（Final）”；新增 Final 阶段摘要；后端标题改为“第三至第七阶段，Linux / macOS”；Windows PowerShell / CMD 改用 `requirements.lock` 并提示 Microsoft Store 占位符；补充 lock / txt 定位；目录注释改为“第三至第七阶段”；后端测试数改为 223；构建体积改为 550.61 kB；链接 `PHASE_FINAL_REPORT.md` |
| `backend/README.md` | 标题改为“KNote 后端（第三至第七阶段）”；新增第五至第七阶段与 Final 修复摘要；运行小节标注 Linux / macOS；Windows 命令改用 `requirements.lock` 并提示 Store 占位符；`OSS_ENDPOINT` 说明补充三级域名前缀必须等于 `OSS_BUCKET`；测试数改为 223；`test_oss_endpoint.py` 说明补充 `_make_url()` host 与无双 Bucket |
| `PROJECT_OVERVIEW.md` | 本地运行块标注 Linux / macOS；Windows 使用 `requirements.lock` 并补充 `py -0p` / Store 占位符提示；文档索引加入 `PHASE_FINAL_REPORT.md`；真实云端结论注明属于 Phase 5；测试表改为 223 / 108；构建体积改为 550.61 kB；架构说明加入 OSS Endpoint 归一化 |
| `DEMO_GUIDE.md` | 新增“Python 环境（先做这一步）”：Linux / macOS、PowerShell、CMD 三种激活方式 + pytest + uvicorn；补充 Microsoft Store 占位符与 `.\.venv\Scripts\python.exe` 兜底；报告索引加入 `PHASE_FINAL_REPORT.md` |
| `PHASE5_REPORT.md` | 复现命令前增加“实际目录名以解压后文件夹为准，不一定是 knote”的说明；前端安装改为 `npm ci`；历史测试数量保持原样 |
| `PHASE7_REPORT.md` | 顶部增加 Final 阶段补充说明：第七阶段未验证 SDK 实际 URL，207 / 108 为历史结果，双 Bucket 已在 Final 修复 |
| `backend/.env.example` | `OSS_ENDPOINT` 注释补充：推荐地域域名；也接受 Bucket 三级域名，但第一个子域名必须与 `OSS_BUCKET` 完全一致，后端会剥离以避免双 Bucket |
| `README.md` / `backend/README.md` / `PROJECT_OVERVIEW.md` | 新增 Microsoft Store 占位符说明：`python` 打开商店或找不到 Python 时用 `py -3` 创建虚拟环境，无法激活时直接调用 `.\.venv\Scripts\python.exe -m ...` |
| `PHASE_FINAL_REPORT.md` | 新增本报告 |

---

## 8. Windows 安装命令修改结果

**状态：PASSED**

`README.md`、`backend/README.md`、`PROJECT_OVERVIEW.md` 的 Windows PowerShell 与 CMD 命令均已统一为：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock
```

```bat
py -3 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.lock
```

同时说明：

- 先用 `py -0p` 查看本机 Python 版本。
- `requirements.lock` 用于比赛提交和全新安装；`requirements.txt` 只作为依赖升级时的范围参考。
- 所有 pip / uvicorn 命令使用 `python -m`，不依赖全局命令是否在 PATH。
- `python` 指向 Microsoft Store 占位符时，用 `py -3` 创建虚拟环境；无法激活时直接调用 `.\.venv\Scripts\python.exe -m ...`。
- `requirements.lock` 的依赖版本未修改，沿用第七阶段已通过测试的锁定版本。

说明：本阶段在 Linux 沙箱内执行，未在真实 Windows 机器上运行上述命令，Windows 实机验证标记为 SKIPPED；文档语法与路径已逐项核对。

---

## 9. 首页和侧边栏身份文案修改结果

**状态：PASSED**

| 位置 | 修改前 | 修改后 |
| --- | --- | --- |
| `src/pages/HomePage.tsx` | “早上好，林同学” | 按当前时段显示“早上好 / 下午好 / 晚上好，今天也来整理课堂知识吧” |
| `src/components/layout/Sidebar.tsx` 主标题 | “林同学” | “我的空间” |
| `src/components/layout/Sidebar.tsx` 副标题 | “计算机科学与技术 · 大二” | “课堂知识管理” |

未新增登录、注册、用户资料编辑等功能；首页布局、侧边栏尺寸、导航与交互保持不变。全局搜索确认源码与演示文档中不再出现“林同学”、虚构专业或年级。

---

## 10. 后端测试结果

**状态：PASSED**

执行命令：`cd backend && python -m pytest`

```text
223 passed, 1 warning in 8.22s
```

- OSS Endpoint 定向测试：`python -m pytest app/tests/test_oss_endpoint.py` → **29 passed, 1 warning in 0.06s**。
- 全量覆盖：契约、生成、失败路径、DeepSeek、持久化、PATCH、health、配置解析、CORS、OSS Endpoint 归一化与 SDK URL、ASR / OSS 业务层 Mock、任务幂等与重启恢复。
- 1 条 warning 为第三方依赖弃用提示，与本次修改无关，不影响测试结果。
- 未删除任何既有测试，未修改测试预期来掩盖错误。

---

## 11. 前端测试结果

**状态：PASSED**

执行命令：`npm ci && npm test -- --run`

```text
Test Files  9 passed (9)
Tests       108 passed (108)
```

覆盖：真实任务编排 16、ASR 接口 8、课堂题目识别 31、文件校验 14、后端错误处理 11、Mock / 真实切换 4、后端健康状态 11、存储隔离 8、ErrorBoundary 5。

身份文案修改只替换展示字符串，不涉及业务逻辑；首页、侧边栏、上传、真实任务编排、笔记阅读、题目展示与 PDF 导出相关测试全部通过。

---

## 12. TypeScript、Lint、Build 结果

**状态：PASSED**

| 命令 | 结果 |
| --- | --- |
| `npx tsc -b` | 通过，退出码 0 |
| `npm run lint` | 0 warnings，0 errors（73 files / 116 rules） |
| `npm run build` | 构建成功；CSS 56.05 kB；JS 550.61 kB（gzip 181.05 kB） |

构建仍有单 chunk 超过 500 kB 的提示，这是既有体积问题，本阶段按要求不做代码拆分；构建本身成功。

---

## 13. 文档一致性检查结果

**状态：PASSED**

| 检查项 | 结果 |
| --- | --- |
| 音频上传方式 | README 明确“浏览器上传到 FastAPI，后端校验后写入私有 OSS，不是浏览器直传”；与 `POST /api/v1/asr` multipart 实现一致 |
| 真实 / Mock 模式 | 真实模式调用后端，Mock 模式只在浏览器本地模拟、不上传音频；与 `VITE_USE_MOCK` 逻辑一致 |
| `/api/v1/health` 的 `configured` | 文档明确“只代表字段已填写，不代表云端一定可达”；未写成已连接 |
| 历史真实云端结论 | README / PROJECT_OVERVIEW 均注明属于第五阶段，Final 阶段未重新验证 |
| DEMO_GUIDE 提供商 / OSS / Paraformer 文案 | 与 `/health` 动态状态和 Mock 免责声明一致，不写死云服务状态 |
| 测试数量 | README / backend README / PROJECT_OVERVIEW 均为后端 223、前端 108；与本次实际执行一致 |
| 历史报告测试数量 | PHASE5 / PHASE7 保留各自历史数量，并注明不代表 Final 阶段 |
| 目录名与命令 | 已清除“固定 cd knote”假设；Linux / macOS 与 Windows 命令分块并标注系统 |
| `.env.example` OSS 说明 | 与归一化实现、配置校验、SDK URL 构造、自检脚本四者一致：标准地域域名与匹配的 Bucket 三级域名均支持，不匹配前缀明确报错 |
| 阶段信息 | README 后端标题、目录注释、backend README 标题均为“第三至第七阶段” |

---

## 14. 真实云测试 SKIPPED 说明

**状态：SKIPPED**

本阶段未获授权调用真实云服务，以下项目全部 SKIPPED：

| 项目 | 结果 |
| --- | --- |
| `REAL_OSS_TEST` | SKIPPED |
| `REAL_PARAFORMER_TEST` | SKIPPED |
| `REAL_AI_TEST` | SKIPPED |
| `REAL_E2E_TEST` | SKIPPED |

原因：**“Final 阶段仅进行代码、SDK 本地 URL 构造和 Mock 回归验收，未获授权调用真实云服务。”**

本节中的 `_make_url()` 结果只是本地 SDK 使用假密钥构造的 URL，不代表真实 OSS 上传成功。真实云端链路结论仍属于第五阶段，见 `PHASE5_REPORT.md`。

---

## 15. 未解决问题与风险

**状态：NOT_APPLICABLE**（风险清单，无对应可执行验收项）

1. **真实云未复验。** 本阶段未调用 OSS / Paraformer / DeepSeek / Qwen；部署者填写自己的密钥后，应重新运行 `scripts/live_check_phase4.py` 与 `scripts/live_check.py`。
2. **Windows 实机未执行。** 文档命令已按 PowerShell / CMD 语法核对，但未在真实 Windows 上运行；Windows 行为标记为 SKIPPED。
3. **oss2 私有方法依赖。** 测试使用 Bucket 实例的 `_make_url()` 锁定 URL；若未来升级 oss2 且该方法行为变化，测试会先失败并提示复核，属于有意保留的回归保护。
4. **自检脚本的真实链路部分仍需云端。** 本地只验证匿名 URL 构造与配置错误处理；ACL、签名 URL、匿名拒绝、删除 / HEAD 需要真实 Bucket 才能完整验证。
5. **自定义域名 / CNAME 未做真实云验证。** 归一化逻辑对非 `aliyuncs.com` 域名原样返回，避免误判；其 SDK 实际行为依赖部署方 CNAME 配置。
6. **前端单 chunk 550.61 kB。** 构建成功但有体积提示，未做代码拆分；不影响比赛演示。
7. **无用户体系。** 首页 / 侧边栏已改为中性文案，但项目本身没有登录与用户资料功能，这是产品边界而非缺陷。

---

## 16. 最终提交包文件清单

**状态：PASSED**

最终包：`KNote-比赛提交版-Final.zip`（146 个文件，压缩后约 460 KiB；最终字节数与 SHA-256 见包外校验文件）

包含：

```text
KNote-比赛提交版-Final/
├── README.md
├── PROJECT_OVERVIEW.md
├── DEMO_GUIDE.md
├── PRESENTATION_SCRIPT.md
├── PHASE4_REPORT.md
├── PHASE5_REPORT.md
├── PHASE6_REPORT.md
├── PHASE7_REPORT.md
├── PHASE_FINAL_REPORT.md
├── package.json
├── package-lock.json
├── index.html
├── vite.config.ts
├── tsconfig.json / tsconfig.app.json / tsconfig.node.json
├── .oxlintrc.json
├── public/
├── src/                      # 完整前端源码与测试
└── backend/
    ├── .env.example          # 仅变量名与占位值，无真实密钥
    ├── .gitignore
    ├── requirements.txt
    ├── requirements.lock
    ├── pytest.ini
    ├── README.md
    ├── app/                  # FastAPI 源码与测试
    └── scripts/              # live_check.py / live_check_phase4.py / fake_bailian.py
```

排除项：`.env`、`.env.local`、`backend/.env`、`.venv` / `venv`、`node_modules`、`dist`、`__pycache__`、`.pytest_cache`、SQLite 数据库、真实课堂音频 / 视频、日志与临时文件、任何真实 API Key / AccessKey / Secret。

打包后检查（实际执行结果）：

- `unzip -t`：`No errors detected in compressed data`。
- 禁止文件扫描：146 个文件中无 `.env`、`.env.local`、`.venv` / `venv`、`node_modules`、`dist`、`__pycache__`、`.pytest_cache`、SQLite 数据库、音频 / 视频、日志、`.pyc`。
- 敏感信息扫描：无 `LTAI*`、`AKIA*`、私钥头、真实 `sk-*` Key、已填写的 AccessKey / Secret；仅存在测试桩中的明显假值（如 `sk-local-test`）。
- 无嵌套旧提交包或无关临时文件。
- SHA-256 已生成，随包提供 `KNote-比赛提交版-Final.zip.sha256`（包内报告不写入自身哈希，避免循环计算）。

---

## 结论

Final 阶段要求的代码修复、SDK URL 集成测试、自检脚本修复、文档与 Windows 命令统一、阶段标签修正、虚构身份清理、全量回归与最终打包均已完成。唯一未执行的是真实云服务调用与 Windows 实机验证，均已如实标记为 SKIPPED。
