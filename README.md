# wechat-web-report-bot

> 定时抓取网页数据 → 用模板整理成日报 / 播报 → 通过微信发送给指定好友或群聊。

一个可配置的 Python 小工具：网页抓取、字段提取、Jinja2 模板渲染、内容去重、失败重试、定时调度都做好了，
发送层可切换 **Windows 个人微信（wxauto / wechatauto-replica）** 或 **企业微信群机器人 Webhook**。

```
┌────────────┐   ┌──────────────┐   ┌──────────────┐   ┌──────────────┐   ┌─────────────────┐
│ ① 抓取      │ → │ ② 提取字段    │ → │ ③ 模板渲染    │ → │ ④ 去重 / 校验 │ → │ ⑤ 微信发送       │
│ html/json/ │   │ CSS 选择器 /  │   │ Jinja2 文本   │   │ 内容哈希比对  │   │ wxauto（3.9.x）  │
│ playwright │   │ JSON 路径 /   │   │ 或 HTML→PNG   │   │ 必填字段检查  │   │ wechatauto（4.x）│
│            │   │ 正则 / 默认值  │   │ 卡片          │   │ 失败重试      │   │ 企业微信群机器人  │
└────────────┘   └──────────────┘   └──────────────┘   └──────────────┘   └─────────────────┘
                                                                      定时：Windows 计划任务 / daemon
```

---

## 一、GitHub 上有没有现成的？先看调研结论

截至 2026-12-20，在 GitHub 按 Star 检索了相关项目：

| 项目 | Star | 做什么 | 结论 |
| --- | ---: | --- | --- |
| [cluic/wxauto](https://github.com/cluic/wxauto) | 7.5k | Windows 微信 3.9.x 客户端自动化，可给好友 / 群发送消息和文件 | **只解决“发送”**，本项目直接复用为发送通道 |
| [fanyuantaier/wechatauto-replica](https://github.com/fanyuantaier/wechatauto-replica) | 827 | 微信 4.x 自动化（本地数据库解密 + UI 自动化），发送接口与 wxauto 类似 | 微信 4.x 的发送通道，本项目已封装 |
| [wechaty/wechaty](https://github.com/wechaty/wechaty) | 23.7k | 多协议聊天机器人 SDK（需配合 puppet / 协议） | 偏重机器人框架，接入个人号需要额外协议，不适合这个轻量场景 |
| [sfyc23/EverydayWechat](https://github.com/sfyc23/EverydayWechat) | 10.4k | 定时给好友 / 群发天气、每日一句 | 基于 itchat（网页版微信协议，多数账号已无法登录），只可借鉴“定时 + 多目标”的思路 |
| [wangxinleo/wechat-public-account-push](https://github.com/wangxinleo/wechat-public-account-push) | 1.8k（已归档） | 用公众号模板消息 / 测试号推送，配 GitHub Actions 定时 | 官方通道思路可借鉴，但受公众号模板与接口权限限制，无法自由发给任意好友 / 群 |
| [dgtlmoon/changedetection.io](https://github.com/dgtlmoon/changedetection.io) | 36.5k | 网页变化监测 + 多通道告警 | 强在“监控页面是否变化”，不负责自定义模板与微信好友 / 群发送 |
| [cluic/wxauto4](https://github.com/cluic/wxauto4) | 231 | wxauto 的 4.x 版本 | 仓库已标注“停止更新”，4.x 优先选 wechatauto-replica |
| [vogo/informer](https://github.com/vogo/informer) | — | 订阅源汇总成日报并推送，支持本机微信（macOS） | 流程设计可参考，平台与用途不匹配 |

**结论：没有一个项目开箱即用地覆盖“任意网页抓取 → 自定义模板 → 定时 → 微信好友 / 群聊”整条链路，但每个环节都有成熟零件。**
所以有了本项目：把抓取、模板、去重、重试、调度串起来，把上面验证过的发送库封装成可切换的通道。

> 说明：以上 Star 数为调研当日数据；非官方微信自动化（wxauto / wechatauto）存在版本失效与账号风控风险，请低频、合规使用，详见「五、发送通道怎么选」。

---

## 二、特性

- **三种抓取方式**：静态 HTML（httpx）、JSON 接口、JS 渲染页面（Playwright，可复用登录态）。
- **灵活字段提取**：CSS 选择器 + 属性 / 正则 / 默认值 / 列表循环；JSON 路径支持 `a.b[0].c`、`a[*].b`；支持“每行一个字典”的表格结构。
- **模板即文件**：Jinja2 文本模板（Markdown / 纯文本），也支持 HTML 模板截图成图片卡片（`send_as: image`）。
- **发送通道可切换**：`wxauto`（微信 3.9.x）、`wechatauto`（微信 4.x）、`wecom_webhook`（企业微信群机器人）、`console`（本地联调）。
- **少发废话、出事能知道**：内容与上次一致默认跳过；必填字段为空判定页面改版；抓取 / 发送自动重试；失败可选发提醒；轮转日志。
- **两种定时方式**：Windows 任务计划（推荐，脚本一键注册）或 APScheduler 常驻进程。
- **先预览再发送**：`--dry-run` 只抓取 + 渲染 + 写预览文件，不触发微信。

---

## 三、快速开始

### 1. 安装依赖

要求 Python 3.10+。

```powershell
pip install -r requirements.txt
```

按发送通道三选一：

```powershell
# A. 个人微信 3.9.x 客户端
pip install wxauto

# B. 个人微信 4.x 客户端
pip install wechatauto-replica

# C. 企业微信群机器人：无需额外依赖

# 可选：抓取 JS 渲染页面 / 生成图片卡片
pip install playwright
playwright install chromium
```

### 2. 生成配置并修改

```powershell
python -m app init            # 从 config.example.yaml 复制出 config.yaml
python -m app check           # 校验配置并列出任务
```

编辑 `config.yaml`：改 `source.url`（抓哪个页面）、`extract.fields`（取哪些字段）、`templates/*.j2`（怎么排版）、`targets`（发给谁）。

### 3. 先预览，不发送

```powershell
python -m app run --job daily_demo --dry-run
```

预览文本写入 `state/preview/daily_demo.txt`，同时在终端打印。抓不到字段会直接报错并指出缺哪个字段。

### 4. 测试发送通道

```powershell
python -m app test-send --sender me --to "文件传输助手"
```

先把 `to` 设成“文件传输助手”自测，确认微信能收到，再换成目标好友备注名或群名。

### 5. 正式执行与定时

```powershell
# 手动跑一次
python -m app run --job daily_demo

# 定时方式一（推荐）：注册 Windows 计划任务，每天 08:00 运行
.\scripts\register_task.ps1 -JobId daily_demo -At 08:00

# 定时方式二：常驻进程，按 config 里的 schedule（5 段 cron）调度
python -m app daemon
```

---

## 四、配置说明

完整示例见 [`config.example.yaml`](config.example.yaml)。

### 顶层

| 字段 | 说明 |
| --- | --- |
| `timezone` | 时区，默认 `Asia/Shanghai`，影响模板里的 `meta.date / time / weekday` 与 daemon 调度 |
| `state_file` | 状态文件（去重哈希、上次运行结果），默认 `state/state.json` |
| `log_dir` | 日志目录，默认 `logs`（`logs/app.log` 自动轮转） |
| `senders` | 发送通道定义，`key` 供 `targets.sender` 引用 |
| `jobs` | 任务列表 |

字符串里可以使用 `${ENV_NAME}` 或 `${ENV_NAME:-默认值}` 引用环境变量，用于隐藏 webhook key、cookie 等。

### sender（发送通道）

```yaml
senders:
  me:                       # 个人微信（3.9.x）
    type: wxauto
  # me:                     # 个人微信（4.x），二选一
  #   type: wechatauto
  #   verify: true
  ops_group:                # 企业微信群机器人
    type: wecom_webhook
    msgtype: markdown       # markdown（默认，上限 4096 字节）或 text（上限 2048 字节）
    webhook_url: "${WECOM_WEBHOOK_URL}"
  debug:
    type: console           # 只打印到终端，用于本地联调
```

### job（任务）

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 任务唯一标识，也出现在模板的 `meta.job_id` |
| `enabled` | 否 | 默认 `true`；`false` 时 `run` 会跳过（`--force` 可强制执行） |
| `schedule` | 否 | 5 段 cron（`分 时 日 月 周`），仅 `daemon` 模式使用 |
| `source` | 是 | 抓取配置，见下 |
| `extract.fields` | 是 | 字段列表，见下 |
| `template` | 是 | Jinja2 文本模板路径 |
| `send_as` | 否 | `text`（默认）或 `image` |
| `image_template` / `image_width` | `image` 时必填 | HTML 卡片模板与视口宽度（默认 750） |
| `targets` | 是 | `[{sender: me, to: "群名"}]`，可有多个；企业微信机器人会忽略 `to` |
| `options` | 否 | 见下 |

**source**

```yaml
source:
  type: html                      # html | json | playwright
  url: "https://example.com/"
  method: GET                     # 可选
  params: {}                      # 可选，URL 查询参数
  headers: {}                     # 可选，会合并进默认 UA
  timeout: 20                     # 秒
  encoding: utf-8                 # 可选，页面乱码时手动指定（如 gbk）
  # file: page.html               # 可选，读取本地文件（离线调试 / 测试），与 url 二选一
```

`type: playwright` 时额外支持：

```yaml
source:
  type: playwright
  url: "https://example.com/quote"
  wait_selector: ".quote-table"   # 等某个元素出现再取 HTML
  wait_until: networkidle         # load（默认）| domcontentloaded | networkidle | commit
  wait_ms: 0                      # 额外等待毫秒数（首次手动登录时可设 90000）
  storage_state: "state/site.cookies.json"   # 登录态文件，存在则加载，结束时自动保存
  headless: true
  locale: zh-CN
  viewport_width: 1280
  viewport_height: 800
```

需要登录才能看的页面：先把 `headless: false`、`wait_ms: 90000`，执行 `run --dry-run`，在弹出的浏览器里完成登录，
脚本结束时会自动把登录态保存到 `storage_state`，之后改回 `headless: true` 即可。

**extract.fields（HTML）**

```yaml
extract:
  fields:
    - name: title
      selector: "h1"              # CSS 选择器
    - name: link
      selector: "a"
      attr: "href"                # 默认 text；也可 html 或任意属性名（src / data-id ...）
    - name: updated
      selector: ".updated"
      regex: "更新时间：(\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2})"   # 有捕获组默认取第 1 组
      group: 1                    # 可选，显式指定分组
      default: ""                 # 没取到时用默认值
    - name: tags
      selector: ".tag"
      all: true                   # 返回列表
    - name: quotes                # 每行一个字典的列表（适合表格 / 列表页）
      selector: "li.quote"
      fields:
        - { name: name, selector: ".name" }
        - { name: price, selector: ".price", default: "-" }
```

**extract.fields（JSON）**

```yaml
extract:
  fields:
    - name: repo
      path: full_name
    - name: stars
      path: stargazers_count
    - name: items
      path: "data.items[*]"       # 列表
      fields:
        - { name: name, path: name }
        - { name: price, path: price }
    - name: first
      path: "data.items[0].name"
    - name: whole
      path: "$"                 # 整个 JSON 文档
```

**options**

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `skip_if_unchanged` | `true` | 渲染结果与上次成功发送一致时跳过发送（`--force` 可强制重发） |
| `retry` | `2` | 抓取 / 发送失败重试次数 |
| `retry_delay` | `5` | 重试间隔（秒） |
| `required_fields` | 无 | 这些字段任一为空即判定失败（页面改版预警），不发残缺消息 |
| `fail_notify` | 无 | `{sender: me, to: "文件传输助手"}`，失败时发一条提醒 |

### 模板

模板里可直接使用字段名（`{{ title }}`），也可以用 `{{ data.title }}` 和运行信息：

| 变量 | 示例 |
| --- | --- |
| `meta.job_id` / `meta.job` | `daily_demo` |
| `meta.date` | `2026-12-20` |
| `meta.time` | `08:00` |
| `meta.weekday` | `星期日` |
| `meta.url` | 实际抓取的 URL |
| `meta.run_at` | `2026-12-20T08:00:00+08:00` |

列表示例：

```jinja2
📌 {{ title }}（{{ meta.date }} {{ meta.time }}）
{% for r in quotes %}{{ loop.index }}. {{ r.name }}：{{ r.price }}
{% endfor %}
```

模板里引用了不存在的变量会直接报错（`StrictUndefined`），避免静默发出残缺消息。
`send_as: image` 时使用 HTML 模板（`templates/example_card.html.j2`），变量同样可用，渲染后整页截图为 PNG 再发送。

---

## 五、发送通道怎么选（重要）

| 通道 | 能发到 | 稳定性 | 前提 | 风险 / 限制 |
| --- | --- | --- | --- | --- |
| `wxauto` | 个人微信好友、群聊、文件传输助手 | 中 | Windows + 微信 3.9.x 已登录 | 非官方 UI 自动化，微信升级可能失效；有账号风控风险；锁屏 / 远程桌面断开可能失败 |
| `wechatauto` | 个人微信好友、群聊 | 中 | Windows + 微信 4.x + `wechatauto-replica` | 同上；发送依赖桌面窗口可操作 |
| `wecom_webhook` | **企业微信**群（群内成员可用企业微信或微信接收） | 高（官方接口） | 建一个企业微信群 → 添加群机器人 → 复制 Webhook 地址 | 只能发到群，不能单独发给个人；每个机器人每分钟最多 20 条；不支持直接发图片（`image` 模式自动降级为文本） |

怎么选：

- **发给自己 / 小群、每天 1～3 条、内容非营销**：`wxauto`（微信 3.9.x）或 `wechatauto`（微信 4.x），先用“文件传输助手”验证。
- **追求稳定、发给团队群**：优先 `wecom_webhook`（官方接口，不碰客户端 UI）。
- **必须官方通道又必须发给个人微信好友**：可参考 `wechat-public-account-push` 的公众号模板消息思路，本项目暂未内置。

使用提醒（请认真看）：

1. 非官方自动化只建议**低频、少量会话**，不要做营销群发、不要频繁改发送对象；遵守微信软件许可及服务协议，风险自担。
2. 定时任务要成功发送，运行时刻需要 **Windows 已登录且桌面未锁屏、微信客户端已登录**。远程桌面断开、系统睡眠会导致失败。
3. 抓取目标网站时遵守其 robots 协议与服务条款，不要抓取需要未授权访问或敏感个人信息的数据；控制抓取频率。
4. 不要提交 `config.yaml`、`.env`、`state/`；webhook key 用 `${WECOM_WEBHOOK_URL}` 环境变量注入。

---

## 六、定时方式

### 方式一：Windows 任务计划（推荐）

```powershell
# 每天 08:00 运行 daily_demo
.\scripts\register_task.ps1 -JobId daily_demo -At 08:00

# 指定虚拟环境里的 python
.\scripts\register_task.ps1 -JobId daily_demo -At 08:00 -Python "D:\venv\Scripts\python.exe"

# 立即试跑 / 取消注册
Start-ScheduledTask -TaskName "WeChatWebReport-daily_demo"
Unregister-ScheduledTask -TaskName "WeChatWebReport-daily_demo" -Confirm:$false
```

计划任务到时拉起 `python -m app run --job daily_demo`，跑完即退出；运行记录看 `logs/app.log`。

### 方式二：常驻进程（APScheduler）

```powershell
python -m app daemon                 # 调度所有 enabled 且配置了 schedule 的 job
python -m app daemon --job daily_demo
```

`schedule` 是 5 段 cron：`分 时 日 月 周`，例如 `0 8 * * *`（每天 08:00）、`30 8 * * 1-5`（工作日 08:30）、`0 9 1 * *`（每月 1 日 09:00）。
daemon 需要进程一直运行、电脑不关机；Windows 上更推荐方式一。

---

## 七、项目结构

```
wechat-web-report-bot/
├── app/
│   ├── cli.py              # 命令行：init / check / run / daemon / test-send
│   ├── config.py           # 配置加载校验、${ENV} 展开
│   ├── fetcher.py          # 抓取：html / json / playwright / 本地文件
│   ├── extractor.py        # 字段提取：CSS 选择器、JSON 路径、正则、子字段列表
│   ├── renderer.py         # Jinja2 文本模板 + HTML→PNG 卡片
│   ├── pipeline.py         # 抓取→提取→校验→渲染→去重→发送→记录
│   ├── scheduler.py        # APScheduler daemon 调度
│   ├── state.py            # 状态文件（去重哈希 / 上次结果）
│   ├── utils.py            # 哈希、分片、日志、原子写入
│   └── senders/            # 发送通道：wxauto / wechatauto / wecom / console
├── templates/              # 示例模板（Markdown + HTML 卡片）
├── scripts/register_task.ps1  # 注册 Windows 计划任务
├── tests/                  # pytest 单元测试（57 个用例，含本地 HTML/JSON fixture）
├── config.example.yaml     # 配置示例
├── .env.example
├── requirements.txt
├── pyproject.toml
└── .github/workflows/ci.yml
```

运行产物（均已 gitignore）：`state/state.json`（去重状态）、`state/preview/`（dry-run 预览）、`state/output/`（图片卡片）、`logs/app.log`。

---

## 八、测试

```powershell
pip install pytest
pytest -q
```

覆盖：HTML / JSON 提取、正则与默认值、模板渲染与严格未定义变量、配置校验、流水线（预览 / 发送 / 去重跳过 / 内容变化重发 / 失败重试 / 失败通知）、长文本分片、CLI 子命令。
不依赖真实微信或外网（发送用 `console` 通道、抓取用本地 HTML fixture）。

---

## 九、常见问题

- **页面抓下来乱码** → 在 `source` 里加 `encoding: gbk`（或对应编码）。
- **抓不到数据（F12 里能看到，代码里没有）** → 页面是 JS 渲染的，改用 `type: playwright` 并配置 `wait_selector`；或者直接找页面背后的 JSON 接口用 `type: json`。
- **微信发送失败** → 先 `test-send --sender me --to "文件传输助手"`；确认 `to` 与微信里的备注名 / 群名完全一致；确认微信已登录、桌面未锁屏、微信版本与通道匹配（3.9.x 用 wxauto，4.x 用 wechatauto）。
- **内容没变却想重发** → `run --force`；或临时把 `skip_if_unchanged` 设为 `false`。
- **页面改版没发现** → 配置 `required_fields`，再配 `fail_notify`，字段为空就会失败并提醒你。
- **企业微信群消息太长报错** → 程序会按字节自动分片发送；`markdown` 每片约 3.9 KB，`text` 每片约 1.9 KB。
- **想发图片卡片** → `pip install playwright && playwright install chromium`，设置 `send_as: image` 和 `image_template: templates/example_card.html.j2`。

---

## 十、路线图

- 更多通道：企业微信应用消息、公众号模板消息、Server 酱 / PushPlus。
- 页面变化对比（diff 高亮）与条件触发（仅当数值超过阈值才发）。
- Web 配置界面与运行历史面板。
- 支持附件（Excel / PDF 报表生成并发送）。

## License

[MIT](LICENSE)
