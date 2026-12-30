# AI Scratchpad

通过[聚合服务](../../README.md)的 /mcp 访问。每个持有 MCP 凭据的客户端均可访问 AI 账号的全部草稿。

## 真实 PocketBase 接入

1. 在 PocketBase 管理界面的 users 集合创建独立普通记录，设置专用邮箱、随机密码，复制该记录 ID。不要使用个人账号或超级管理员。保留 users 的注册限制。
2. 对照[已有集合配置](../../../backend/modules/scratchpad/README.md#草稿-scratchpads)核对 scratchpads 的字段和 owner 权限。复用现有集合，服务不创建用户或修改规则。
3. 按[公共配置](../../README.md#配置)填写 mcp_server/.env。本机访问线上 PocketBase 使用 https://pocketbase.cloverfrog.xyz。
4. 在仓库根目录执行以下命令。它只登录、核对 users 记录 ID 和查询第一页，不启动定时清理，不打印凭据和正文。

~~~powershell
mcp_server/.venv/Scripts/python -m mcp_server.modules.scratchpad.check
~~~

新账号预期显示 0 条。若账号不匹配或数量异常，先检查环境变量和管理界面的记录归属。ID 校验无法识别同时填入个人账号凭据及个人 ID 的错误。空列表也不能证明所有写权限正确。

确认后再[启动服务](../../README.md#启动与联调)。服务启动立即清理，之后每小时检查一次，仅删除该账号下 updated 已满 72 小时的草稿，删除前重新读取。读取不续期，时间无效时跳过，失败后下轮重试。服务停机期间不清理。

## 工具与限制

| 工具 | 参数与结果 |
| --- | --- |
| scratchpad_list | page 从 1 开始，per_page 默认 20、最多 100，按更新时间倒序返回分页摘要 |
| scratchpad_create | title 和 content 必填，返回摘要和 ID |
| scratchpad_read | id，返回含正文的草稿 |
| scratchpad_update | id，title 和 content 至少一项，替换指定字段，返回摘要 |
| scratchpad_append | id 和非空 content，原样追加，返回摘要 |
| scratchpad_delete | id，永久删除，返回 deleted ID |

只运行一个进程、一个 worker，AI 账号只通过该实例写入。所有写操作和过期删除串行执行，追加在锁内读取最新内容再写回。整段替换以最后一次写入为准。锁无法协调其他实例或直接写入 PocketBase 的客户端。写入超时时先读取核对，重复追加可能造成重复内容。

## 验收

让 Codex 新建标题为“联调”、正文为“一”的草稿，核对 PocketBase 记录的 owner。更改标题并追加“二”，重新启动服务后按 ID 读取，应得到“一二”。确认个人页面看不到它。使用另一测试账号的无敏感内容记录验证跨账号读写被拒绝。最后按 ID 删除联调草稿并检查列表。
