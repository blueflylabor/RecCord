# RecCord

把散落在 Discord 私信、群聊和服务器里的个人发言归到本机，按记得的几个字找回原文。

**0.1.0 · macOS 本地版**　使用 Python 标准库和 SQLite。界面由本机浏览器打开，默认不连接 Discord。当前版本以一个资料库对应一个人为前提。

## 第一次使用

1. 用访达打开项目目录，双击 [RecCord.command](./RecCord.command)。保留弹出的终端窗口。浏览器未自动打开时，复制终端中的本机地址。没有数据包也能点击「先体验示例库」，试用数据与正式库分开。
2. 打开 Discord 桌面版或网页版，依次选择「用户设置 → 数据与隐私 → 请求你的数据」，勾选**消息**。建议一并选择「账号」，便于核对本人用户 ID。Discord 通过邮件发送下载链接，处理可能需要 30 天。见 [Discord 数据包说明](https://support.discord.com/hc/en-us/articles/360004957991-Your-Discord-Data-Package)。
3. 下载原始 ZIP，拖到首页或点「导入数据包」。无需解压。也可以点「同步与备份」，复制自动导入目录，在访达按 ⇧⌘G 粘贴，放入 ZIP。运行期间约每 10 秒扫描一次，文件最后修改后至少等待 3 秒再读，保留原包。
4. 按 ⌘K 搜索。可查中文片段、英文、会话名、服务器、消息 ID 和附件地址。点会话、日期、星标或附件缩小范围。「导出」包含当前条件下所有分页的结果，支持 Markdown 和 JSON。

关闭浏览器标签页后终端仍会运行。再次双击可打开已有实例。按终端里的 Ctrl+C 退出，同步随之停止。没有安装开机启动项。

## 哪些消息能同步

| 来源 | 覆盖范围 | 自动化边界 |
| --- | --- | --- |
| [官方数据包](https://support.discord.com/hc/en-us/articles/360004957991-Your-Discord-Data-Package) | 包里仍保留的本人发言，包含私信、群聊和服务器 | 需要本人申请和下载每一批 ZIP。RecCord 自动发现、解析、合并和备份。 |
| [Discord Bot](https://docs.discord.com/developers/resources/message#search-guild-messages) · 实验性 | 指定服务器内 Bot 能搜索到且作者 ID 匹配的消息 | 首次分批补历史，随后约每 5 分钟轮询。受可见范围、消息内容权限及 Discord 搜索索引限制。 |

**这里只做单向归档。** 不发送消息，不把本地修改写回 Discord。已归档的消息在远端删除后仍保留，申请数据包前已经删除的发言不一定能找回。附件保存地址，不保存文件本体，链接可能过期。正文和星标保存在本机。当前版本不完整保存投票、贴纸、嵌入内容和转发快照。

### 可选的 Bot 配置

仅在你有权添加应用的服务器使用。私信和群聊使用官方 ZIP。Discord [禁止使用普通用户账号实现自动化](https://support.discord.com/hc/en-us/articles/115002192352-Automated-User-Accounts-Self-Bots)，请勿输入个人账号 Token、密码或 Cookie。

1. 参考 [Discord Bot 入门](https://docs.discord.com/developers/quick-start/getting-started)，在 [Developer Portal](https://discord.com/developers/applications) 新建应用。Bot 页面启用 **Message Content Intent**，视应用情况可能需要 Discord 批准。给目标服务器安装 Bot，仅授予希望同步的频道的 **View Channel** 和 **Read Message History**。不需要管理员或发消息权限。
2. 在 Discord 的「用户设置 → 高级」开启开发者模式。复制**本人**的用户 ID 和目标服务器 ID。退出普通 RecCord 进程，双击 [RecCord-Bot.command](./RecCord-Bot.command)。按提示输入个人 ID、英文逗号分隔的服务器 ID、开发者后台签发的 **Bot Token**。密钥输入不回显，每次启动重新输入。
3. 从「同步与备份」查看记录。普通轮询每轮每服务器最多 20 页，每页最多 25 条。历史较多时分轮继续。首次建议先导入官方包，尤其是较早的消息。Discord [说明](https://docs.discord.com/developers/resources/message#search-guild-messages) 2026 年 2 月 24 日之前的消息可能没有正确建立搜索索引。此版本按接口默认值排除年龄限制频道。
4. 如果希望从外部进程启动，可由本机凭据管理工具注入 `RECCORD_USER_ID`、`RECCORD_GUILD_IDS`、`RECCORD_BOT_TOKEN` 三个环境变量，再执行 `python3 -m reccord`。不提供任何变量时默认离线。不要把密钥放进仓库、终端历史或截图。

Bot 已使用模拟响应测试分页、重试、作者过滤和断点恢复。**尚未用真实 Bot 验收**。首次接入请在小范围授权的测试服务器核对一条已知消息。若接口返回 401、403、404 或空白消息，检查密钥、服务器 ID、频道权限和 [Message Content Intent](https://docs.discord.com/developers/events/gateway#message-content-intent)。

## 数据、备份与恢复

默认目录为 `~/Library/Application Support/RecCord/`，与源码分离。可用 `--home` 指定其他**独立的本地目录**。一个目录同时只允许运行一个实例。

| 文件 | 用途 |
| --- | --- |
| `archive.sqlite3` | 当前消息、星标、旧版本、账号 ID、同步进度与最近操作。运行时可能配有 WAL 文件。 |
| `inbox/` | 自动发现 ZIP。只扫描本层目录，保留原包。网页直接导入的临时 ZIP 在操作后关闭。 |
| `backups/auto-*.sqlite3` | 消息或星标变化后创建独立快照并校验，保留最近七份。 |
| `backups/manual-*.sqlite3` | 点「立即备份」创建，自动轮换不会删除这些文件。 |

资料库、快照、ZIP 和导出文件均为明文。请使用受保护的本机账户，建议启用磁盘加密，定期把手动快照另存到其他受保护的磁盘。**同盘快照无法防止整盘损坏。** 请勿把运行中的 SQLite 文件放在多机同时写入的同步盘。不要把真实数据包交给第三方或提交到项目。

恢复时先在终端切换到项目目录，把下面示意的文件名换成可信快照的实际路径。恢复命令会校验备份，拒绝覆盖已有资料库。用新目录打开，核对消息、星标和旧版本后再决定是否继续使用。

```sh
cd /Users/yancey/workbench/01_Active/RecCord
python3 -m reccord --home "$HOME/RecCord-restored" restore "/路径/手动备份.sqlite3"
python3 -m reccord --home "$HOME/RecCord-restored"
```

## 开发与命令行

使用 Python 3.9+、SQLite 3.30+ 和现代浏览器。系统启动器调用 `/usr/bin/python3`。源码可直接运行，无需安装 npm 包或下载运行时依赖。命令行子命令与网页服务共享资料库锁，操作同一个库请先退出运行中的实例。

```sh
python3 -m reccord --help
python3 -m reccord --home ./local-data import ~/Downloads/package.zip
python3 -m reccord --home ./local-data sync
python3 -m reccord --home ./local-data backup
python3 -m reccord --home ./local-data --no-browser
python3 -B -m unittest discover -v
```

`sync` 只执行一轮。持续轮询请保持服务运行。测试使用临时目录、虚构消息和模拟 Discord 响应，HTTP 集成测试需允许本机环回端口。

更多细节见 [需求、范围和验收](docs/requirements.md) 与 [架构和数据约定](docs/architecture.md)。
