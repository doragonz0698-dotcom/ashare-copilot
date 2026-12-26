# AShare Copilot

## punctum · Linux 主入口（2026-12-26）

东方证券 QMT 已弃管。旧的 DFZQ、PowerShell、计划任务和账户探针仅供历史追溯。以下命令在仓库根目录运行。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
env -i PATH=/usr/bin:/bin PYTHON_DOTENV_DISABLED=1 .venv/bin/python local_research.py
env -i PATH=/usr/bin:/bin PYTHON_DOTENV_DISABLED=1 .venv/bin/python monitor.py --mock --mock-ticks 8 --interval 0.01 --cooldown 1
env -i PATH=/usr/bin:/bin PYTHON_DOTENV_DISABLED=1 .venv/bin/python dashboard.py --mock --host 127.0.0.1
```

研究入口需要本地历史库 `ashare_copilot.sqlite3`，也可用 `--db` 指向同结构的可信归档。预留至少一个库大小的临时空间。源库以 SQLite mode=ro 打开，临时副本用于筛选和评分。按最后日线日期过滤事件，读取当日已有计划及项目本地证据，跳过当前账户快照。结果写到独立的 `reports/local_replay/<时间>/`，仅作诊断草稿。辅助证据可能来自其他日期，不作严格时点回测。无 AI 或交易记忆写入。

模拟命令需本地 `watchlist.yaml`，最小测试文件内容为 `stocks: [{code: 300059.SZ}]`。默认模拟事件写入 `tmp/mock.sqlite3`。看板仅供本机模拟，旧页面仍可能展示 Windows 操作说明。不要用模拟结果作真实持仓判断。

---

## Windows 历史记录（停用，以下内容不再作为操作指引）

## Latest Read-Only Activity Probe Note

When QMT read-only order/trade activity needs to be refreshed from the command line, use explicit confirmation. The most complete standalone diagnostic command is:

```powershell
.\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive -QueryTimeout 60 -AutoUserdata
```

`-AutoUserdata` only tries both local QMT userdata candidates, `userdata_mini` and `userdata`, and records structured candidate errors in `trading_activity_refresh_status.yaml`. It does not create orders, cancel orders, stage orders, read passwords, or prove there were no orders/trades when it fails.

Windows 本地运行的 A 股 QMT 行情监控器。第一阶段只做行情读取、规则提醒和事件记录，不做任何真实自动交易。

## 安全边界

- 只连接本地 QMT 行情接口读取行情。
- QMT 客户端由你手动打开并登录。
- 不保存 QMT 密码、交易密码、资金密码、账号 token。
- 第一阶段不支持自动下单，不使用便捷交易、批量埋单、CSV 预埋或文件单能力。
- AI 分析默认关闭；正式盘前/盘后流程也只能在显式启用后处理压缩证据包或重要事件摘要，不能每个 tick 调用，不能接收原始 tick 流或密钥。

## 创建虚拟环境

在项目根目录 `D:\Projects\AShare Copilot` 中运行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` 不包含 `xtquant`。请不要随便从第三方源安装 `xtquant`，应使用 QMT/迅投官方推荐方式安装，或使用 QMT 环境已经提供的官方包。

如果使用 QMT 自带 Python 运行本项目，先安装兼容 Python 3.6 的本地依赖：

```powershell
.\install_qmt_deps.ps1
```

依赖会安装到项目内的 `.deps/qmt36`，不会写入 QMT 安装目录。

## 启动 QMT

1. 手动打开东方证券迅投 QMT 极速交易终端。
2. 手动完成登录。
3. 在 QMT 客户端内确认行情界面能正常刷新。
4. 确认股票代码格式为 `300059.SZ`、`600000.SH` 这类 A 股格式。

## 最小行情测试

先测试 QMT 行情连接：

```powershell
python qmt_probe.py
```

脚本会订阅 `300059.SZ` 东方财富 tick 行情并打印收到的数据。非交易时间可能没有新 tick。

如果使用 QMT 自带 Python，可运行：

```powershell
.\run_qmt_probe.ps1 --seconds 20
```

如果提示 `无法连接行情服务！`，请先启动 MiniQMT/mini 行情服务：

```powershell
.\start_qmt_mini.ps1
```

启动后应能看到本地 `58610` 行情 API 端口；`qmt_probe.py` 会优先尝试这个端口。

如果你想先确认“QMT 客户端、MiniQMT、miniquote、端口、xtdata 快照”分别是什么状态，可以运行只读诊断：

```powershell
.\run_qmt_diagnostics.ps1
```

它会检查常见 QMT 进程、本地 `58610` / `58600` 等端口、`xtquant.xtdata` 是否可导入，以及 `300059.SZ` 是否能读取 `get_full_tick` 快照。它还会做一个不连接账户的 `xttrader` 能力检查：只看官方只读查询方法是否存在、userdata 候选路径是否存在、委托/成交查询是否看起来是当日范围，以及当前官方类里有没有可识别的历史委托/成交查询方法。这个诊断不读取资金、持仓、委托、成交或密码。需要额外测试短 tick 订阅时可运行：

```powershell
.\run_qmt_diagnostics.ps1 --subscribe-test --seconds 1
```

诊断只读本机进程、端口和行情接口，不读取账号、密码、资金或持仓，也不下单、不撤单。

## 运行监控

使用真实 QMT 行情：

```powershell
python monitor.py
```

使用 QMT 自带 Python：

```powershell
.\run_monitor_qmt.ps1
```

短时间测试真实 QMT 订阅链路：

```powershell
.\run_monitor_qmt.ps1 --seconds 10
```

使用 mock 行情测试：

```powershell
python monitor.py --mock
```

使用 QMT 自带 Python 测试 mock：

```powershell
.\run_monitor_qmt.ps1 --mock
```

mock 模式会在内存中为 `watchlist.yaml` 中 0 值的成本价、止损价、目标价补一组演示阈值，方便在非交易时间看到提醒；不会修改你的 YAML 文件。

事件会写入项目根目录下的 `ashare_copilot.sqlite3`。表字段包括：

`id, timestamp, code, name, event_type, price, message, raw_data_json`

## 本地交易记忆库

具体组合/仓位建议和每日持仓快照会单独记录在交易记忆库里，不和行情、研究、候选数据混在一起。

- 行情/研究/事件库：`ashare_copilot.sqlite3`
- 交易记忆库：`trading_memory.sqlite3`
- 详细边界：`docs/TRADING_MEMORY.md`

初始化本地交易记忆库：

```powershell
.\run_trading_memory.ps1 init
```

当 `holdings_snapshot.yaml` 已经生成后，把当天持仓归档进交易记忆库：

```powershell
.\run_trading_memory.ps1 import-holdings-snapshot --input .\holdings_snapshot.yaml
```

记录一条具体建议：

```powershell
.\run_trading_memory.ps1 record-advice --title "Portfolio adjustment" --summary "Compact decision summary" --action-plan "Manual next-step plan"
```

本地网页看板也有“决策记忆”区域，会读取 `trading_memory.sqlite3` 里的最近建议、组合快照、情景计划和复盘记录，并提示当天是否缺少持仓快照。它只展示和复制本地摘要，不会查询券商账户、不会自动归档、不会调用 AI，也不会生成或执行交易指令。

当 QMT 只读持仓刷新已经生成当天 `holdings_snapshot.yaml` 后，“决策记忆”区域会启用“归档快照”按钮。点击并确认后，它只会把当前本地持仓快照写入 `trading_memory.sqlite3`，不会读取密码、不会下单。

“样本池复核”区域会把本地决策记忆作为只读复核信号：如果某只股票命中过往建议、今日计划或复盘记录，会在依据里显示“记忆”提示，并在复制复核清单时带上记忆匹配数量。已经复盘的旧建议不会继续当作活跃近期建议反复提示，而是由复盘结论接管；例如可显示“复盘警示”“继续观察”或“已复盘”。这个信号只用于人工复核，不会改变观察池、不写入记忆库、不执行任何交易。

“样本池复核”区域也有“保存复核”按钮。点击并确认后，会把当前样本池复核摘要、重点行、风险提示和次日复盘时间写入本地 `trading_memory.sqlite3` 的建议日志，方便后续分析继续参考这次复核。它不会查询券商账户、不会调用 AI、不会执行命令、不会交易。

当“决策记忆”里的最近建议到了复盘日期且还没有复盘时，页面会在该建议旁显示“记录复盘”。点击后只需要手动填写结论和经验，确认后写入本地 `outcome_reviews`；它不会读取成交、不会计算真实盈亏、不会查询账户，也不会交易。

这层只做本地日志和复盘，不读取交易密码、不查询交易账户、不下单、不撤单、不预埋订单，也不生成券商指令。

## 持仓计划和决策链审计

网页里的 `观察池` 是大样本跟踪池，不是推荐持仓清单。真正用于仓位讨论的是 `持仓计划 -> 推荐持仓`：默认最多 8 个推荐席位，完整复核清单最多 15 行，其余样本会被自动减法排除在当天持仓计划之外。

`观察池风险测算` 只用于查看风险预算、仓位上限、当前仓位、风险线和价格位置。它不会给观察池里的每只股票显示推荐买入股数或买入金额；推荐买入价格、股数和金额只在 `精选持仓计划 -> 推荐持仓` 里生成。

检查当前本地看板是否仍然保持这个边界：

```powershell
.\run_decision_chain_audit.ps1
```

如果 dashboard 没有启动，也可以直接用本地文件构建同一套审计 payload：

```powershell
.\run_decision_chain_audit.ps1 -Direct
.\run_decision_chain_audit.ps1 -Direct -Json
```

需要让缺口直接返回失败码时：

```powershell
.\run_decision_chain_audit.ps1 -Strict
```

这个审计默认读取本地 dashboard API；`-Direct` 会跳过 HTTP 看板，直接读取本地 watchlist、持仓快照、研究/活动/记忆文件来构建审计。两种模式都不查询密码、不下单、不撤单、不调用 AI。它会检查推荐席位上限、观察池是否被当作推荐来源、持仓/现金上下文、六类证据、交叉证据、价格点依据、AI 正式门槛、盘前冻结计划和盘后学习样本。

单独检查 AI 正式门槛是否具备：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_ai_readiness.ps1
```

需要让 AI 缺口返回失败码时：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_ai_readiness.ps1 --strict
```

本地 AI 配置文件放在项目根目录：

```text
D:\Projects\AShare Copilot\.env
```

如果这个文件不存在，先从 `.env.example` 复制一份再填。只需要在 `.env` 里填：

```dotenv
OPENAI_API_KEY=你的 OpenAI API key
ASHARE_COPILOT_AI_ENABLED=1
OPENAI_MODEL=gpt-5.5
OPENAI_SMOKE_MODEL=gpt-5.4-mini
OPENAI_REASONING_EFFORT=low
OPENAI_MAX_OUTPUT_TOKENS=9000
OPENAI_REQUEST_TIMEOUT_SECONDS=180
```

Open the local `.env` file in Notepad:

```powershell
.\open_env.ps1
```

Or double-click this file in Windows Explorer:

```text
D:\Projects\AShare Copilot\open_env.cmd
```

`OPENAI_MODEL` 用于正式盘前/盘后复核；`OPENAI_SMOKE_MODEL` 只用于本地连通性冒烟测试，默认用更轻的模型，避免第一次测试等待太久。`.env` 已被 `.gitignore` 忽略，不要把 key 放进 README、代码、截图或聊天里。

只检查配置是否就绪，不调用 OpenAI：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_ai_smoke_test.ps1
```

确认要真的发一个小型测试包给 OpenAI 时再运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_ai_smoke_test.ps1 -ConfirmAICall
```

冒烟测试的 `ok=true` 只表示 API key、网络和 Responses API 调用链路完成；正式审稿质量要看 `quality_gate_passed`。如果返回 `status=quality_failed`，说明 OpenAI 已经返回文本，但文本没有满足本项目的 8 段式证据复核协议，正式盘前/盘后流程仍然会把它当作未通过。

这个检查只读取环境变量是否存在，不会调用 OpenAI，不会打印 `OPENAI_API_KEY` 的值，也不会读取 QMT 账户。只有同时设置 `ASHARE_COPILOT_AI_ENABLED=1` 且环境中存在 `OPENAI_API_KEY` 时，正式盘前/盘后流程才允许请求压缩证据包 AI 复核；即便环境就绪，也仍需实际运行 official 流程并通过质量门槛后，报告或复盘才算正式。

看板总览里的 `决策链审计` 面板显示同一套结果：每项会标成已覆盖、需复核或缺口。这里的缺口不是报错，而是明确告诉你哪些依据还不能当作支持，例如结构化研究笔记为空、委托/成交活动未刷新、目标交易日冻结计划未通过 AI、盘后学习样本不足。这个面板只读本地状态，不运行流水线、不调用 AI、不查询密码，也不会生成交易指令。

当审计提示公司/行业/宏观/风险证据还需要复核时，可以先生成研究证据缺口清单：

```powershell
.\run_research_gap_report.ps1
```

它会只读当前 `精选持仓计划`，输出：

- `reports/research_gaps/research-gaps-latest.yaml`
- `reports/research_gaps/research-gaps-latest.md`

只看推荐持仓时：

```powershell
.\run_research_gap_report.ps1 --recommended-only --output .\reports\research_gaps\research-gaps-recommended-latest.yaml --markdown .\reports\research_gaps\research-gaps-recommended-latest.md
```

这个文件是“待补证据清单”，不是事实证据。只有你或后续 AI/新闻采集器核实过来源、日期、方向和置信度后，才应该把事实写入 `research_notes.yaml`。生成缺口清单不会改变观察池、不会改变推荐持仓、不会调用 AI、不会联网，也不会生成任何交易指令。

## 观察池配置（watchlist.yaml）

编辑 `watchlist.yaml`：

```yaml
stocks:
  - code: "300059.SZ"
    name: "东方财富"
    cost_price: 0
    stop_loss: 0
    target_price: 0
    position: 0
    notes: "证券/互联网金融观察"
```

把 `cost_price`、`stop_loss`、`target_price` 改成你的观察价位后，实时行情触发条件时会在控制台提醒并写入 SQLite。

## 本地规则

- 跌破成本价
- 跌破止损价
- 距离目标价小于 1%
- 接近或触达计划买入观察价
- 接近或触达计划卖出观察价
- 1 分钟内上涨超过 2%
- 1 分钟内下跌超过 2%
- 短时间波动过大
- 最新价为 0、空值或 NaN 时忽略

同一股票同类事件默认 60 秒内只提醒一次，可用 `--cooldown` 调整。

## 常见问题

## 项目记忆

本项目有一套本地记忆文档：

- `AGENTS.md`
- `docs/PROJECT_STATE.md`
- `docs/NEXT_ACTIONS.md`
- `docs/PROGRESS_LOG.md`
- `docs/KNOWN_ISSUES.md`
- `docs/DECISIONS.md`
- `docs/ARCHITECTURE.md`
- `docs/AGENT_WORKFLOW.md`
- `docs/QMT_REFERENCE.md`

后续让 Codex 继续做这个项目时，优先让它读取这些文件。

### No module named xtquant

当前 Python 环境没有 QMT 官方 `xtquant` 包。请按 QMT/迅投官方说明配置 Python 环境，或切换到 QMT 提供 `xtquant` 的环境后再运行。

### python 命令打不开

如果 Windows 提示从 Microsoft Store 安装 Python，说明系统 PATH 里没有真实 Python。请安装 Python 3.10+，或在 Windows 设置中关闭 Python App execution aliases，再重新打开终端。

### QMT 未启动或未登录

请先手动打开并登录 QMT 客户端，再运行 `python qmt_probe.py` 或 `python monitor.py`。

### 非交易时间没有 tick

非交易时间真实行情可能不会推送新 tick。可用下面命令测试本地逻辑：

```powershell
python monitor.py --mock
```

### 股票代码格式错误

A 股格式示例：

- 深市：`300059.SZ`
- 沪市：`600000.SH`

## 本地仓位/位置建议

`--advice` 会在行情监控时额外打印本地仓位建议。它只根据 `watchlist.yaml`、`risk_profile.yaml` 和最新报价做风险预算计算，不读取真实账户、不保存密码、不触发交易。

如果后续只读持仓探针成功导出 `holdings_snapshot.yaml`，看板仓位建议会优先使用快照里的持仓和成本。本地持仓快照文件 `holdings_snapshot*.yaml` 已加入 `.gitignore`，避免误提交。

```powershell
.\run_monitor_qmt.ps1 --mock --advice --mock-ticks 3 --interval 0.01
.\run_monitor_qmt.ps1 --advice
```

`risk_profile.yaml` 默认按 10 万资金、单票最大 20%、单笔风险 1% 计算。可以直接在看板“观察池风险测算”里的风险参数表单修改资金、单票上限、单笔风险、默认止损和整手股数；保存后会写回本地 `risk_profile.yaml`，并刷新观察池风险测算、组合复核和精选持仓计划。再把 `watchlist.yaml` 或看板自选设置里的 `cost_price`、`stop_loss`、`target_price`、`position` 填好。

详细说明见 `docs/ADVICE_MODE.md`。

### QMT 行情源异常

先在 QMT 客户端内确认行情窗口能刷新，再运行 `.\run_qmt_diagnostics.ps1` 或 `qmt_probe.py`。如果诊断显示 `58610` open 且 `xtdata` 快照通过，说明本地行情路径大概率可用；如果没有看到 `minibroker.exe`，行情仍可能可用，但只读持仓查询可能失败。若客户端内也没有行情，请检查券商行情源、网络连接或 QMT 登录状态。

## 本地网页看板

推荐直接使用一键入口，它会检查看板是否已启动，没启动就启动，然后打开浏览器：

```powershell
.\open_dashboard.ps1
```

QMT 模式下一键入口默认开启只读持仓刷新：行情价格来自 QMT tick/快照，持仓、成本和可用资金来自本地 QMT 只读轮询。只想看行情、不读取持仓时使用：

```powershell
.\open_dashboard.ps1 -NoLiveHoldings
```

如果只想测试界面、不接真实 QMT 行情：

```powershell
.\open_dashboard.ps1 -Mock
```

手动打开地址是：

```text
http://127.0.0.1:8765/
```

注意必须带 `:8765` 端口，只打开 `http://127.0.0.1/` 会连接失败。

看板里的最近更新、行情更新时间、事件时间和简报生成时间都固定按中国大陆时间/北京时间显示，不跟随浏览器或电脑所在时区。

使用真实 QMT 行情时，先手动打开并登录 QMT，再确认 MiniQMT/miniquote 可用，然后运行：

```powershell
.\run_dashboard_qmt.ps1
```

看板会读取 `watchlist.yaml`，展示自选股、最新价、成本/止损/目标价和最近提醒事件。页面中的启动时间、最近更新、单股更新时间均按中国大陆时间/北京时间显示。自选监控表会显示“行情状态”，用于区分 `QMT实时`、`QMT快照`、`模拟` 和 `等待报价`。QMT 模式启动时会先读取 `get_full_tick` 真实快照；收盘后如果没有新 tick，页面仍会显示 QMT 返回的最近快照/收盘价，并在来源列标为 `QMT快照`。盘中收到实时 tick 后，来源会更新为 `QMT实时`。

看板顶部的“目标进度”会把 7 个项目目标逐项映射到当前本地状态：历史研究、盘前信息、候选分析、自选编辑、实时/快照监控、今日买卖观察价、持仓与仓位推荐。它会显示“已就绪 / 需补充 / 缺资料”和关键数字，例如报价覆盖、候选数量、持仓快照状态。按钮只会滚动到对应面板，不会执行命令、不会查询账户、不会调用 AI，也不会生成交易指令。目标进度使用轻量只读摘要，避免每次刷新都扫描大体量历史日线；完整历史覆盖率、日期范围和深度统计仍在“研究运行状态”面板查看。当前长期历史覆盖已达到本地阶段目标。

也可以用命令行查看同一套 7 项目标审计；生成时间、最近更新和接口时间都按中国大陆时间/北京时间显示：

```powershell
.\run_goal_audit.ps1
.\run_goal_audit.ps1 --json
.\run_goal_audit.ps1 --strict
.\run_goal_audit.ps1 --deep
.\run_goal_audit.ps1 --direct --json
```

`--strict` 会在仍有 `warning` 或 `missing` 项时返回非 0，适合快速判断整体目标是否已经全部就绪。`--deep` 会额外读取历史覆盖详情，补充第 1 项“历史全市场研究”的证据，例如股票数、日线数、交易日、日期区间、达到长期门槛的股票数和覆盖率；它会比普通审计慢一些。`--direct` 不读取 HTTP 看板，直接从本地 watchlist、持仓快照、盘前文件、研究数据和记忆库构建同一套目标审计；它不会启动网页服务、不会连接 QMT 行情 provider、不会查询券商账户、不会调用 AI，也不会生成交易指令。如果当前 PowerShell 执行策略拦截 `.ps1`，可改用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_goal_audit.ps1
```

早盘开盘前也可以跑一次总体验收。它会只读汇总目标进度、今日待办、盘前状态、盘前定时、候选清单、精选持仓计划、持仓快照和 QMT 报价覆盖；所有时间按中国大陆时间/北京时间输出：

```powershell
.\run_morning_check.ps1
.\run_morning_check.ps1 --json
.\run_morning_check.ps1 --deep
.\run_morning_check.ps1 --strict
.\run_morning_check.ps1 --wait-premarket --max-wait-minutes 120 --poll-seconds 60 --timeout 30
```

`--wait-premarket` 适合在 `08:30` 前启动后等待自动盘前包变成 ready；它只轮询本地看板接口，不运行流水线、不联网、不查询账户、不调用 AI，也不生成交易指令。如果当前 PowerShell 执行策略拦截 `.ps1`，可改用：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\run_morning_check.ps1 --deep --timeout 30
```

也可以只审计盘前准备状态；它只读取本地看板接口，不运行流水线、不联网、不查询账户、不调用 AI，也不生成交易指令。生成时间、候选/简报/外部线索时间和检查项更新时间都会标为中国大陆时间/北京时间：

```powershell
.\run_premarket_audit.ps1
.\run_premarket_audit.ps1 --json
.\run_premarket_audit.ps1 --strict
.\run_premarket_audit.ps1 --timeout 30
.\run_premarket_audit.ps1 --wait --max-wait-minutes 120 --poll-seconds 60 --timeout 30
```

如果看板正在查询 Windows 计划任务，默认超时偶尔可能不够；这时用 `--timeout 30`，并避免同时并行运行多个审计命令。`--wait` 只会轮询本地看板，适合在 `08:30` 前启动后等自动任务完成再输出最终审计；它不会运行盘前流水线、不会联网、不会查询账户、不会调用 AI，也不会生成交易指令。

看板顶部的“今日待办”会把候选清单、精选持仓计划、持仓快照、组合复核、盘前准备、自选行情和提醒事件汇总成优先级卡片。每张卡片会显示关键上下文，例如待处理候选数、候选样例、观察价草案数量、持仓快照状态、行情覆盖和组合风险提示。组合复核生成后，如果今天还没有保存到本地决策记忆，今日待办会提醒你去点“保存复核”；保存成功后，这张卡片会在当天变成已就绪。卡片按钮只会把页面滚动到对应面板，方便你继续处理；它不执行命令、不联网、不读取交易密码，也不会生成任何交易指令。

“今日待办”右上角的“复制分析包”会从本地看板只读汇总当前 QMT 行情、自选、持仓快照状态、组合重点复核、精选持仓计划、未跟踪候选、盘前准备、外部线索和近期提醒，生成一份纯文本上下文。你可以把这份文本直接粘贴给我，让我基于同一份本地数据继续分析价格位置、观察线、风险线、仓位上限和下一步复核事项。这个按钮只是读取本地接口并复制到剪贴板，不写文件、不读取账户密码、不调用 AI、也不生成交易指令。

“外部线索状态”里的“盘前新闻配置”可以直接编辑追加的美股/全球、风险、行业、公司搜索词以及来源/标题过滤词。下面的“搜索词预览”会用同一套本地规则生成下一次盘前采集会使用的搜索词，并可以复制为纯文本；刷新或复制预览不会联网、不会运行采集脚本、不会读取账户、不会调用 AI，也不会生成交易指令。

在看板里新增观察池股票，或从候选样本池点击“跟踪样本”后，程序会刷新真实 QMT 快照，并把新增股票追加进正在运行的行情订阅；已有股票不会重复订阅。跟踪候选只是写入本地观察池，最新候选本身已经自动参加精选持仓计划排序。

它只读行情，不下单、不撤单、不读取交易密码。

看板顶部的“观察池风险测算”面板会结合最新报价、`watchlist.yaml` 的观察价位、QMT 只读持仓快照（如可用）以及 `risk_profile.yaml` 的本地风险参数，显示价格位置、风险线、仓位上限、当前仓位和粗略盈亏比。它不显示推荐买入股数；推荐买入价格、股数和金额只在“精选持仓计划 -> 推荐持仓”行生成。面板里的风险参数表单可以保存本地规划资金、单票上限、单笔风险、默认止损和整手股数；这些只用于本地预算计算，不代表交易指令。

看板的“精选持仓计划”面板会把本地自选当作观察池，但只把真实持仓和当前研究候选推进每日精选持仓计划。推荐持仓采用每日小组合席位制：默认只显示“推荐持仓”视图，也就是单独评分后最多 8 行的主操作集合；“扩展仅复核”和“总复核”需要手动切换查看，总复核清单最多 15 行。真实持仓会优先保留在这 15 行复核里，用于上行卖出和下行风控观察；剩余席位再给非持仓候选竞争推荐持仓。推荐持仓现在必须来自当日研究候选信号，并且不能被本地交易权限屏蔽；如果合格候选不足 8 个，推荐持仓会少于 8 个，而不是用纯持仓或纯观察池样本硬凑。买入观察价、参考股数和参考金额必须同时满足“推荐持仓行”和“有当日研究候选信号支持”，扩展仅复核行和纯持仓风控行主要用于上行卖出/下行风控复核，不自动给补仓股数。自选、候选跟踪和保存过的观察线不会因为“在观察池里”就自动加推荐持仓分；每日刷新会重新排序并做减法，低排名样本继续留在观察/研究池。表格上方会显示“推荐持仓席位与自动减法”、当天盘前冻结计划是否存在、是否 AI 复核正式通过、依据优先级、必须交叉验证的项目、只读委托/成交覆盖和复盘学习样本数。有真实持仓快照时，当前仓位以快照为准，`watchlist.yaml` 里的手填仓位只在没有快照时作为 fallback。面板会基于当前价、止损线、目标价、真实/本地持仓和 `risk_profile.yaml` 生成本地观察价草案，并在同一行显示本地“仓位参考”；非推荐/扩展行会明确写出“本行不分配买入股数”。上行卖出和下行风控的股数只使用持仓快照里的今日可卖数量，页面会把 `今日可卖` 和 `T+1/冻结` 分开显示；缺失或为 0 时只显示价格、不填股数，不会把总持仓当成可卖。点击单行“套用线”只会把该行草案填进输入框，点击顶部“套用当前视图建议”只会处理当前可见视图里的可操作行并高亮未保存行。“复制持仓计划”会复制当前视图里的计划、仓位参考、冻结状态、推荐持仓席位说明、依据优先级和交叉验证状态，生成时间固定按中国大陆时间/北京时间显示。复核后可以逐行点击“保存线”，也可以点击顶部“保存提醒线”并在确认弹窗后批量保存高亮行；保存目标都只是本地 `watchlist.yaml`。价格进入 1% 距离内或触达观察价时，会产生本地提醒事件并写入 SQLite；这只是观察提醒，不会生成或发送任何订单。

你也可以直接在“精选持仓计划”面板里修改可操作行的买入观察价、上行卖出价和下行风控提醒线，然后点击该行的“保存线”，或让该行保持高亮后用“保存提醒线”一起保存。未保存草案或手动改动会暂时保留在页面里，不会被自动刷新覆盖；保存后才会写回本地 `watchlist.yaml` 并刷新提醒状态。含义仍然只是观察和提醒，不是买卖指令。

看板的“研究运行状态”面板会显示最近一次分析 run、股票池数量、日线数量、候选数量、同步进度、最近流水线状态、最新日志和最新盘前报告，方便确认每日自动分析是否完成。

看板的“盘前准备状态”面板会先按中国大陆时间/北京时间计算目标盘前日期：交易日 15:30 前默认看当天盘前，15:30 后或非交易日会滚动到下一个 A 股交易日，避免把当天早上的盘前包误认为下一次开盘已经准备好。面板会把目标日期对应的候选清单、盘前简报、外部线索、研究数据和盘前定时任务汇总成一个检查表。它显示是否“已准备 / 需复核 / 未准备”，所有更新时间都按中国大陆时间/北京时间显示；同时会给出带“复制”按钮的本地命令提示，例如候选刷新、外部线索采集、盘前简报生成、每日盘前流水线和定时任务预览。面板右上角还有“试运行”和“运行刷新”：点击后会先弹确认，只能启动固定的本地只读盘前流水线，并把目标日期作为 `-TradingDate` 传入流水线，刷新研究数据、候选清单、外部线索和盘前简报。正式刷新会请求盘前简报和冻结持仓计划的 AI 复核，但只有 `ASHARE_COPILOT_AI_ENABLED=1` 且提供 `OPENAI_API_KEY` 时才会外呼；它不会注册定时任务、不会读取券商账户密码，也不会执行任何交易动作。

看板的“盘前定时”面板会只读查询 Windows 计划任务 `AShareCopilotPremarket`，显示是否已注册、目标北京时间、下次运行北京时间、上次运行结果，并在小字里保留 Windows 原始本地时间方便对照。面板还会汇总“自动盘前状态”，把 Windows 结果码、最近流水线日志、最近 Markdown 报告和流水线状态放在一起，便于判断每日自动分析是否已经跑完或是否需要复核。网页不会注册、修改或执行计划任务。

看板的“持仓状态”面板以 QMT 只读实时持仓为主：显示实时持仓刷新状态、快照时间、持仓数量、现金/总资产、与本地观察池匹配情况和持仓明细。若快照存在，“观察池风险测算”“组合复核”和“精选持仓计划”会优先使用快照里的持仓、成本、总资产、可用资金和今日可卖数量；若快照不存在，则继续使用自选设置里的手填仓位和成本。

如果 QMT 账户查询权限暂时不可用，仍可以用本地持仓表作为维护 fallback。现在看板主界面不再展示手动导入表单；请参考 `holdings_import.example.csv` 整理一份本地 CSV，然后运行命令行导入：

```powershell
.\run_holdings_import.ps1 --print-template
.\run_holdings_import.ps1 --write-template .\holdings_import.csv
.\run_holdings_import.ps1 --input .\holdings_import.csv
```

可选参数：

```powershell
.\run_holdings_import.ps1 --input .\holdings_import.csv --cash 12000 --total-asset 56000 --account-label manual
```

命令行导入会写入同样结构的 `holdings_snapshot.yaml`，字段与 QMT 只读持仓刷新一致。它不保存完整账号、不触发任何交易。本地真实持仓 CSV 和 `holdings_snapshot*.yaml` 都已加入 `.gitignore`；示例文件 `holdings_import.example.csv` 不包含真实持仓。

看板的“持仓状态”面板会在本地快照存在时显示持仓明细，包括代码、名称、持仓、可用、冻结、成本、市值和是否已在本地观察池。未在观察池的持仓会高亮为“未观察”，并提供“补入”按钮写入本地 `watchlist.yaml`，方便把真实持仓纳入后续监控和组合复核。

看板的“样本池复核”面板会把本地观察池、QMT 只读持仓快照、本地风险测算和最新候选分析合并成一张复核清单。顶部摘要会显示当前筛选数量、持仓快照状态、持仓市值/仓位比例、现金比例、单票上限风险、未匹配持仓和未跟踪候选数量。面板上方可以按“重点 / 持仓/观察池样本 / 候选样本 / 全部”筛选，默认优先看高/中优先级事项，并可以用“复制可见”把当前筛选后的样本池复核清单复制成纯文本。复制文本会包含生成时间、组合摘要、优先级、来源类型、复核动作、价格、持仓/观察关系、评分、依据和下一步，方便粘贴给我或放进笔记继续研究。样本池复核不显示新增买入股数或金额：持仓/观察池行只显示当前持仓关系、风险上限和证据线索，候选行只是研究样本。最新候选会自动参加精选持仓计划排序，不需要先点“跟踪样本”；点击“跟踪样本”只会把候选写入本地 `watchlist.yaml` 作为观察池记录。买入价格、参考股数和参考金额只在“精选持仓计划 -> 推荐持仓”行生成。未匹配持仓行可以点“补入”把本地持仓快照里的股票补进观察池；已有持仓会从候选重复项里排除，避免同一只股票在组合清单里重复出现。该面板只做本地研究和仓位复核，不生成任何交易指令。

看板的“外部线索状态”面板会读取最新 `reports/external_notes/external-notes-latest.yaml`，显示新闻采集时间、总条数、美股/全球、行业、公司、风险分区数量、每个分区前几条标题/来源/时间/链接，以及当前去重和过滤规则，方便判断盘前信息是否新鲜。

### 前端观察池设置

看板里的“观察池设置”可以直接维护本地观察池：

- 新增或移除观察股票
- 修改成本、止损、目标价
- 修改计划买入、计划卖出观察价
- 修改手动仓位和备注

保存后会写回 `watchlist.yaml`。这些价格只是本地观察线，不会触发交易。

## 本地研究数据层

研究同步脚本会从 QMT 行情接口读取股票池和历史日线：

```powershell
.\run_research_sync.ps1 --sector "沪深A股" --limit 5 --days 80 --download-history --top 10
```

参数说明：

- `--sector "沪深A股"`：使用 QMT 的沪深 A 股股票池。
- `--limit 5`：本次只拉取前 5 只股票的历史数据；`0` 表示全量，耗时会明显更长。
- `--days 80`：同步最近一段日线用于计算指标。
- `--download-history`：先让 QMT 下载历史日线缓存。
- `--top 10`：保留前 10 个批次候选；更推荐同步后运行下面的全池候选刷新。

用已同步的全部股票统一刷新候选样本池：

```powershell
.\run_candidate_refresh.ps1 --days 120 --top 30 --min-bars 30
```

候选清单里的“复制可见”会把当前筛选后仍显示的候选复制成纯文本，包含评分、收盘价、5/20/60 日表现、20 日波动、状态和理由，方便粘贴到笔记或聊天里人工复核。这个动作只读当前页面数据，不修改候选、不写入观察池，也不会产生任何交易指令。

生成的候选会显示在看板“候选样本池”里，并带有评分、收盘价、5 日/20 日/60 日表现、20 日波动和理由。候选区支持按“未跟踪 / 已跟踪 / 已隐藏 / 全部”筛选，也支持按“高分 / 中分 / 观察 / 全部分数”二次筛选，还会把本地理由归成“趋势 / 强势 / 量能 / 低波动 / 热度 / 风险”等标签供快速筛选，默认只看未跟踪项。最新候选会自动参与“精选持仓计划”排序；点击“跟踪样本”只是把候选写入本地 `watchlist.yaml` 作为观察池记录，不是进入推荐持仓。候选仍需排名进入推荐持仓并保留当日研究候选信号后才会获得买入分配。点击“隐藏”会把你的选择写入 SQLite 的候选审阅记录。看板里的“候选跟踪记录”会显示最近跟踪/隐藏过的候选。两者都只是本地观察流程，不是交易指令。

候选清单上方会显示最新分析 run、候选生成时间、是否为今日候选，以及未跟踪/已跟踪/已隐藏数量。所有时间都按中国大陆时间/北京时间显示。

后续运行 `run_candidate_refresh.ps1` 时，最近一次状态为“已隐藏”的股票会默认从新候选清单中过滤掉，避免同一批低质量名字反复出现。需要诊断对比时可在底层脚本使用 `--no-review-suppression`。

全市场历史同步建议分批断点跑，例如：

```powershell
.\run_research_sync.ps1 --sector "沪深A股" --limit 0 --days 120 --batch-size 200 --resume --download-history --top 30
```

第一次想从头开始时可加 `--reset-progress`。之后重复运行同一条不带 `--reset-progress` 的命令，会从上次 `next_offset` 继续。看板顶部“研究数据”卡会显示股票池、日线、候选数量和同步进度。

当前真实全市场长期历史覆盖已达到阶段目标：中国大陆时间/北京时间 `2026-07-02` 验证进度为 `5207/5207`，本地已存 `13,112,484` 条日线，覆盖日期约为 `2010-01-03` 到 `2026-07-01`；满足最低日线门槛的股票为 `5003` 只，长期覆盖率 `96.08%`。全池候选刷新已生成最新候选 `30` 只。后续继续运行同一条 `--resume` 命令即可做增量/刷新。

如果要把“近期窗口”继续扩展成长期历史覆盖，先看 `research_targets.yaml`。当前目标从 `20100101` 开始，扩展窗口为 `5000` 天，最低覆盖门槛为每只股票 `600` 根日线、目标覆盖率 `95%`。看板“研究运行状态”里会显示“历史覆盖”块、可复制命令，以及“试运行扩展 / 扩展历史”按钮。试运行只预览命令，不读取 QMT 数据、不写 SQLite；真正扩展会读取 QMT 历史行情并写入本地研究库，可能运行很久。

手动扩展长期历史时使用：

```powershell
.\run_research_expand_history.ps1 -TargetStart 20100101 -Days 5000 -BatchSize 200
```

这条命令会按批续跑，只同步股票池和历史日线，默认跳过候选重算。它会读取 QMT 历史行情缓存/接口，耗时可能很长；建议在不影响看盘的时间手动运行。完成若干批后，再回到看板查看长期覆盖率。

## 盘前简报

生成本地盘前简报：

```powershell
.\run_premarket_brief.ps1 --write-markdown
```

正式盘前报告建议使用 AI 门槛；如果 AI 未配置或未成功，脚本仍会写本地草稿，但返回非 0，避免把草稿当成正式报告：

```powershell
.\run_premarket_brief.ps1 --write-markdown --ai --require-ai
```

AI 复核会使用版本化审稿协议 `2026-07-03-dynamic-cross-evidence-v1`。合格的 AI 输出不能只复述本地分数、排名、价格和股数，必须按固定章节讨论证据互证、反证/冲突/缺口、额外主动交叉检查、点位与仓位约束、盘后学习和安全边界。缺失、过期或日期不匹配的证据必须写成缺口，不能当作支持依据。

当前简报会汇总：

- 本地研究数据状态和同步进度
- 自选股 QMT 快照和观察价格
- 最新候选清单和理由
- 外部市场/行业/公司线索占位
- 今日行动清单

报告会写入 SQLite，并可在看板“盘前简报”区域查看。加 `--write-markdown` 时还会输出到 `reports/premarket/`。新生成的简报会保存 `brief_status`、`official_brief`、`ai_review` 和证据覆盖状态；只有 `ai_review.status=ok` 时，才会标记为正式盘前报告。

看板里的“盘前简报”会按中国大陆时间/北京时间和目标盘前日期标记新鲜度：brief 日期匹配目标日期时显示“今日盘前”，否则显示可能过期；交易日 15:30 后目标会滚动到下一交易日，避免误用当天早上的旧简报。面板里的“复制全文”会复制本地生成的 Markdown 简报全文，方便粘贴到笔记、聊天或后续人工复核；这个按钮只复制已有本地内容，不运行脚本、不联网、不触发交易。

外部美股、行业、公司新闻可以通过公开 RSS 搜索生成线索文件：

```powershell
.\run_premarket_news.ps1 --output .\reports\external_notes\today.yaml
.\run_premarket_brief.ps1 --external-notes .\reports\external_notes\today.yaml --write-markdown
```

只看将要搜索哪些关键词、不联网：

```powershell
.\run_premarket_news.ps1 --dry-run
```

生成离线样例、不联网：

```powershell
.\run_premarket_news.ps1 --offline-sample --output .\reports\external_notes\offline-sample.yaml
```

新闻采集器只保存标题、来源、发布时间和链接，用来作为盘前复核线索；它会做标题去重、北京时间时效过滤、板块别名匹配、公司标题相关性过滤和明显噪音过滤。它不调用 AI，不做交易建议，不读账户。手工导入仍然可用，格式参考 `premarket_external_notes.example.yaml`。

如果你有更结构化的研究材料，可以写入 `research_notes.yaml`，格式参考 `research_notes.example.yaml`。它支持公司事件/财报、行业线索、海外/宏观线索和风险线索，会被并入“精选持仓计划”的 `decision_evidence` 和盘前简报证据覆盖。这个文件只是证据入口，不是自选池或推荐持仓入口；添加研究笔记不会把股票加入 QMT 自选，不会扩大推荐持仓数量，也不会生成任何交易指令。

如果只是想把最新公开外部线索先整理成结构化研究笔记，可以运行：

```powershell
python research_notes_from_external.py
```

它会读取 `reports/external_notes/external-notes-latest.yaml` 并写入 `research_notes.yaml`。自动生成的笔记会标记为 `rss_digest_unverified`，用于 AI/人工互证，不等于已核实事实，也不会改变推荐持仓或产生交易动作。

盘前新闻搜索词和本地过滤规则可以在 `premarket_news_config.yaml` 里维护。`market_queries`、`risk_queries`、`sector_terms`、`company_terms` 非空时会替换内置默认；`extra_market_queries`、`extra_risk_queries`、`extra_sector_terms`、`extra_company_terms` 会追加到默认搜索范围。`source_allowlist`、`source_blocklist`、`title_allowlist`、`title_blocklist` 只用于过滤公开 RSS 标题和来源，不会读取账户、不保存密钥、不调用 AI、不产生交易指令。每日盘前流水线默认会读取这个配置；可用 `.\run_premarket_news.ps1 --dry-run` 预览实际搜索词。

你也可以直接在看板“外部线索状态”里的“盘前新闻配置”区域维护这些追加搜索词和过滤词。点击“保存配置”只会写回本地 `premarket_news_config.yaml`，不会立刻联网采集新闻、不会运行盘前流水线、不会读取账户，也不会产生交易指令。保存后下一次手动运行新闻采集或每日盘前自动任务会使用新配置。

默认只保留最近 14 天的新闻，并把发布时间转成中国大陆时间/北京时间。需要调整时效窗口时可加：

```powershell
.\run_premarket_news.ps1 --max-age-days 7 --output .\reports\external_notes\today.yaml
```

## 持仓计划依据

`精选持仓计划` 不是只按现价、持仓和可用资金给出扫描价。每一行都会生成 `decision_evidence`，包含持仓/现金/风险、历史日线盘面、行业/大盘、国际/新闻、公司业绩/公告/事件、历史决策/委托成交活动六类依据，并标出每类证据分数、已有证据、缺失输入和交叉验证状态。缺失项会保留为缺口，供盘前 AI 审核和盘后复盘使用，不会被当成已经验证的事实。

推荐持仓最多 8 行，现在会先做本地证据预审再排序。系统会从观察池、真实持仓和最新候选组成的样本池里，给每个计划候选计算 `preselection_evidence_score` 和 `preselection_rank_adjustment`：历史日线/候选强度、研究笔记/外部线索、只读委托成交活动、持仓现金约束和决策记忆互相支持时提高优先级；出现冲突、证据缺口、低置信度或待 AI 复核项时降低优先级。观察池身份本身不增加推荐分，所以加入更多观察股票不会自动扩大推荐仓位，只会让它们在每天刷新时重新竞争推荐持仓和扩展仅复核位置。

每一行还会生成 `cross_evidence_checks`，专门做“依据之间的相互对照”：公司事件对照当前价位、新闻/风险对照当前价位、股价变化对照新闻解释、行业/大盘对照个股走势、委托/成交活动对照当前仓位计划、过往复盘对照本次入选理由。对照结果会标成互证、冲突、待审或缺失；如果出现冲突，即使综合分不低，也会降低置信度并要求盘前 AI/人工复核。看板行内说明、复制文本和冻结持仓计划 Markdown 都会显示“跨证据对照”。

本地复盘也会进入排序，但只作为有边界的“复盘学习修正”。只有明确绑定股票代码或持仓计划代码、并且经过 AI 复核成功的正式盘后复盘样本，才会对同一代码的下一次持仓计划排序产生有限上调或下调；手动备注、未复核草稿、宽泛的盘后总结、原始快照里附带的代码不会批量改排名。这个修正会显示在看板摘要、行内依据、复制文本和冻结持仓计划 Markdown 里，方便人工判断为什么某只股票被提前或降级。它不会改自选池、不会自动保存提醒线，也不会产生任何交易指令。

本地历史盘面依据来自 `ashare_copilot.sqlite3` 的近期日线，会压缩成趋势、MA20/MA60、5/20/60 日涨跌、距 20 日高低点、60 日回撤和成交额等摘要。委托/成交活动仍然只通过显式确认的只读快照接入：`.\run_activity_probe.ps1 -ConfirmReadAccount -Export -Archive`。这个快照会按股票代码生成活动摘要，包括当日委托数、成交数、成交量、均价、未完/部分成交/撤单/失败等复核标记；`-Archive` 会把当天快照写入 `reports/activity/`，后续用每日归档形成历史活动样本。它只读取 QMT 当日委托/成交查询结果，不会下单、撤单或保存账号全号。

如果 standalone activity probe 返回 QMT connect `-1`，但看板实时持仓仍在刷新，可以重启看板并保持 live holdings 开启，然后通过看板确认刷新活动证据；新接口会复用看板已经连上的只读持仓会话，而不是再开一个独立 QMT 账户查询连接。这个接口仍然只写 `trading_activity_snapshot.yaml` 和可选本地归档，不会下单、撤单或读取密码。

看板入口在 `精选持仓计划` 面板的 `刷新活动证据`。它只更新委托/成交证据并刷新依据显示，不会套用扫描建议、不会保存买入/上行卖出/下行风控提醒线、不会改观察池，也不会生成交易动作。已经打开的旧看板需要重启后才会出现这个按钮。

如果 QMT 只读活动查询卡住，看板和命令行探针都不会无限等待。当前实现会在本地写入 `trading_activity_refresh_status.yaml`，并在超时后把状态记为 `timeout`；例如最近一次验证在 `2026-07-04T04:57:31+08:00` 超过 20 秒，未写出 `trading_activity_snapshot.yaml`。`run_activity_probe.ps1` 默认 `-QueryTimeout 20`，盘前流水线和盘后复盘包装器也会把这个超时传给只读探针。这种状态只说明刷新尝试失败，仍然必须把委托/成交证据标为缺口，不能当成已经读取到历史委托或成交记录。

持仓计划和盘后复盘会标出委托/成交证据的新鲜度：今日快照、过期快照、仅历史归档、日期未知或缺失。只有日期匹配的快照才适合当作当天操作过程证据；其他状态都只是待审线索或证据缺口，不能当成支持理由。

冻结后的盘前持仓计划还会给每一行生成 `scenario_plan`：回落买入/补仓观察、上冲止盈/做 T 观察、跌破风控观察，或者无触发等待。它只是当天人工复核和盘后复盘的地图，不会自动下单、不会创建止损单、不会改 QMT 自选，也不会自动保存提醒线。盘后复盘会把这些场景抽成 `scenario_review_targets`，用于检查哪些场景触发、哪些成功或失败、哪些证据缺口需要回写进复盘记忆。

看板里的实时 `精选持仓计划` 现在只作为本地多因素草稿。正式的当天人工参考计划必须来自盘前冻结文件，并且只有 `ai_review.status=ok` 时才标记为 `AI 已复核，正式人工参考`；如果 AI 未配置、未请求或失败，文件仍会保存，但状态会保持为 `本地草稿，等待 AI 复核`。

## 每日盘前流水线

正式盘前流程应串联“研究同步 + 候选更新 + 外部线索 + 盘前简报 + 冻结持仓计划 + AI 复核”：

```powershell
.\daily_premarket_pipeline.ps1 -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata
```

`-CollectActivity -ConfirmReadAccount` 会在冻结持仓计划之前刷新本地只读 QMT 委托/成交活动证据；`-ArchiveActivity` 会同时在 `reports/activity/` 保留一份带时间戳的本地归档。这个步骤是可选且显式的：没有 `-ConfirmReadAccount` 时流水线会拒绝运行活动证据步骤；它只写本地证据文件，不会下单、撤单、预埋、路由交易，也不会读取密码。

`-Official` 会自动要求冻结持仓计划、盘前简报 AI 复核、持仓计划 AI 复核。这个正式流程会分三步生成报告：先生成本地盘前简报草稿，再冻结持仓计划快照，最后用 `--holding-plan ... --require-holding-plan` 重新生成最终盘前简报。最终简报包含当天小席位持仓计划、核心/扩展拆分、买入观察、上行卖出观察、下行风控观察、情景触发、证据冲突和证据缺口。

默认行为：

- 按中国大陆时间/北京时间记录开始/结束时间。
- 先读取 `trading_calendar.yaml` 做 A 股交易日判断：默认周一至周五运行、周末跳过；配置的休市日也会跳过。
- 从 QMT 行情接口读取股票池和历史日线。
- 使用分批续跑方式推进全市场数据，默认每次处理 200 只。
- 从已同步且日线足够的股票池统一刷新候选清单。
- 先生成本地盘前简报草稿并写入 `reports/premarket/`。
- 在草稿之后冻结同一交易日的持仓计划，写入 `reports/holding_plan/YYYY-MM-DD.json` 和 `.md`。
- 再用冻结后的持仓计划生成最终盘前简报；缺少冻结计划时，严格流程不能把简报当作正式操作参考。
- 严格 AI 模式下，盘前简报和冻结计划都必须通过 AI 复核才算当天正式人工参考；AI 未配置时会失败而不是假装完成。
- 只读行情和历史数据，不读取交易密码，不下单，不撤单。

如果只是调试本地流程，不要求当天正式建议，可以运行不带 AI 严格门槛的草稿模式：

```powershell
.\daily_premarket_pipeline.ps1
```

冻结持仓计划依赖本地看板的 `/api/daily-plan`。如果看板没有运行，流水线默认会告警但继续完成；需要把冻结计划作为硬性要求时：

```powershell
.\daily_premarket_pipeline.ps1 -RequireHoldingPlanSnapshot
```

不想在某次流水线里冻结持仓计划：

```powershell
.\daily_premarket_pipeline.ps1 -SkipHoldingPlanSnapshot
```

如需单独请求 AI 审核盘前简报或冻结后的压缩持仓计划包，可以继续使用底层开关：

```powershell
.\daily_premarket_pipeline.ps1 -AIPremarketBrief
.\daily_premarket_pipeline.ps1 -AIHoldingPlan
```

If you need to generate a standalone final brief from an already frozen plan, use:

```powershell
.\run_premarket_brief.ps1 --write-markdown --holding-plan .\reports\holding_plan\2026-07-03.json --require-holding-plan --ai --require-ai
```

AI 仍需先在环境变量里显式配置 `OPENAI_API_KEY` 和 `ASHARE_COPILOT_AI_ENABLED=1`，并且只接收压缩依据包，不接收原始 tick、密码或完整账号。

如果希望“AI 审核未成功就让当天盘前流水线失败”，优先使用正式模式：

```powershell
.\daily_premarket_pipeline.ps1 -Official
```

When you want the official workflow to freeze the holding plan without the dashboard HTTP process:

```powershell
.\daily_premarket_pipeline.ps1 -Official -DirectHoldingPlanSnapshot
```

旧的显式参数串 `-AIPremarketBrief -RequireAIPremarketBrief -AIHoldingPlan -RequireAIHoldingPlan` 仍可用，但 `-Official` 是推荐入口。严格模式只控制本地流水线成败；不会绕开 AI 环境变量开关，也不会生成任何交易指令。单独冻结持仓计划时也可以用：

```powershell
.\run_holding_plan_snapshot.ps1 -Date 2026-07-03 -AI -RequireAI
```

If the dashboard HTTP process is not running, freeze the same plan from local files/helpers instead:

```powershell
.\run_holding_plan_snapshot.ps1 -Date 2026-07-06 -Direct -AI -RequireAI
```

The direct snapshot path still requires explicit `-AI` / `-RequireAI` before it can become an official manual reference. Without a successful AI quality gate, it remains a local draft.

即使外部 AI 接口调用成功，也只有通过本地审稿质量门槛才会返回 `ai_review.status=ok`。如果输出只是复述本地评分、价格、股数，或者缺少证据互证、反证缺口、额外举一反三检查、人工边界和盘后学习讨论，会被标记为 `quality_failed`，严格流程仍会失败并保留为本地草稿。

正式盘后复盘建议使用同样的 AI 门槛，并在 AI 成功后写入本地学习记忆：

```powershell
.\run_postmarket_review.ps1 -Date 2026-07-03 -AI -RequireAI -WriteMemory
```

`-WriteMemory` 会自动要求 AI 和 RequireAI；如果 AI 未成功，盘后复盘文件仍可作为草稿证据包保留，但不会写入正式学习记忆，也不会影响后续排序。

如果盘后需要先把当天只读委托/成交状态纳入复盘证据，可以让复盘脚本先刷新并归档活动快照：

```powershell
.\run_postmarket_review.ps1 -Date 2026-07-03 -CollectActivity -ConfirmReadAccount -ArchiveActivity -WriteMemory
```

这只会读取本地 QMT 当前日委托/成交查询结果并写本地快照，不会下单、撤单或读取密码。

看板里的同一入口在 `决策记忆 -> AI盘后复盘`。点击后会先确认，再启动固定的本地盘后复盘流程：刷新只读活动证据、生成盘后复盘包、请求 AI 审稿、只有 AI 审稿成功且通过质量门槛才写入正式学习记忆。它不会保存观察线、不会改观察池、不会写 QMT 自选、不会下单或撤单。已经打开的旧看板需要重启后才会出现这个按钮。

如需把公开 RSS 新闻采集一起接入每日盘前流水线：

```powershell
.\daily_premarket_pipeline.ps1 -CollectExternalNews
```

预览“研究同步 + 新闻采集 + 盘前简报”的完整命令：

```powershell
.\daily_premarket_pipeline.ps1 -DryRun -CollectExternalNews
```

先预览不会改数据的命令：

```powershell
.\daily_premarket_pipeline.ps1 -DryRun
```

指定目标 A 股交易日时使用 `-TradingDate`。这会让流水线把同一个日期传给盘前简报生成器的 `--date`，所以生成的 SQLite 记录和 Markdown 报告会按目标盘前日期保存：

```powershell
.\daily_premarket_pipeline.ps1 -TradingDate 2026-07-03 -DryRun -CollectExternalNews
```

验证非交易日跳过逻辑：

```powershell
.\daily_premarket_pipeline.ps1 -TradingDate 2026-07-04 -DryRun -CollectExternalNews
```

需要在非交易日临时测试完整流程时，显式强制运行：

```powershell
.\daily_premarket_pipeline.ps1 -TradingDate 2026-07-04 -DryRun -CollectExternalNews -ForceRunOnNonTradingDay
```

`trading_calendar.yaml` 是本地 A 股交易日历配置。当前已按上海证券交易所“2026年休市安排”填入 2026 年节假日休市日期；后续年份或交易所临时休市公告需要继续维护 `closed_dates`。每日自动盘前任务会自动跳过这些日期。

做一次小批量测试：

```powershell
.\daily_premarket_pipeline.ps1 -Limit 12 -Days 80 -BatchSize 2 -Top 5 -SkipDownloadHistory
```

`register_premarket_task.ps1` now defaults to official mode. Keeping `-Official` in examples is explicit and still valid; pass `-Draft` only when you intentionally want a non-official draft scheduled command.

Generate a read-only decision-basis report when you want to inspect why the holding plan selected, excluded, or challenged each row:

```powershell
.\run_decision_basis_report.ps1
```

如果 dashboard 没有启动：

```powershell
.\run_decision_basis_report.ps1 --direct
```

For only the recommended holding rows:

```powershell
.\run_decision_basis_report.ps1 --recommended-only --output .\reports\decision_basis\decision-basis-recommended-latest.yaml --markdown .\reports\decision_basis\decision-basis-recommended-latest.md
.\run_decision_basis_report.ps1 --direct --recommended-only --output .\reports\decision_basis\decision-basis-recommended-latest.yaml --markdown .\reports\decision_basis\decision-basis-recommended-latest.md
```

The report explains evidence priority, cross-check status, activity-evidence gaps, AI follow-up questions, and point-basis reasoning. It is read-only and does not call AI or create broker instructions.

注册 Windows 每日定时任务前，先预览本机时间换算。示例表示中国大陆时间/北京时间 08:30，也就是 A 股 09:30 开盘前 1 小时：

```powershell
.\register_premarket_task.ps1 -AtChinaTime 08:30 -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata
```

带外部新闻采集的定时任务预览：

```powershell
.\register_premarket_task.ps1 -AtChinaTime 08:30 -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata
```

确认后才真正注册或更新 Windows 计划任务：

```powershell
.\register_premarket_task.ps1 -AtChinaTime 08:30 -Official -CollectExternalNews -CollectActivity -ConfirmReadAccount -ArchiveActivity -AutoUserdata -Apply
```

当前看板会显示该任务是否已经注册；若显示“未注册”，说明每日盘前流水线还不会自动运行。当前已验证注册状态为：`AShareCopilotPremarket` 已注册，目标北京时间 `08:30`，下次运行北京时间 `2026-07-03 08:30:00`，Windows 原始本地时间 `7/2/2026 5:30:00 PM`，执行带外部新闻采集的本地盘前流水线。

Windows 任务计划按本机时间保存每日触发时间；如果本机所在地区有夏令时切换，请在切换前后重新运行预览并更新任务。

## 清空提醒事件

看板右侧“提醒事件”区域有 `清空` 按钮。它只会清空本地 SQLite 的提醒事件记录和页面缓存，不会删除自选股、研究数据、行情快照，也不会触发任何交易动作。
