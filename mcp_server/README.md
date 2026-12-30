# AI Scratchpad MCP

独立 Python 服务，通过单个 Streamable HTTP 端点 `/mcp` 提供 AI 临时草稿。只支持本机开发，使用独立 Bearer 凭据，不读取网站 Cookie。所有持有该凭据的客户端共享一个 AI 账号，均可读写和删除全部 AI 草稿。

## 本地 Codex 联调

在仓库根目录使用 Python 3.11+ 和 PowerShell。以下命令使用临时 Codex 配置目录，测试结束后关闭该终端即可恢复日常环境。临时目录只用于本次联调，单独登录的 Codex 客户端可能需要重新认证。

```powershell
uv venv mcp_server/.venv
uv pip install --python mcp_server/.venv -r mcp_server/requirements.txt
$env:MCP_DEV_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:CODEX_HOME = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
codex mcp add localpad --url http://127.0.0.1:8766/mcp --bearer-token-env-var MCP_DEV_TOKEN
$server = Start-Process mcp_server/.venv/Scripts/python.exe -ArgumentList '-m','mcp_server.test_server' -WindowStyle Hidden -PassThru
try { codex } finally { Stop-Process -Id $server.Id }
```

需要安装 uv 和 Codex CLI。已有虚拟环境时跳过第一行。如已按[本地联调说明](../README.md#本地联调)启动 Caddy，可把注册地址改成 `http://127.0.0.1:8080/mcp`。测试入口使用内存模拟 PocketBase，重启即清空，仅用于工具联调，不验证真实集合规则和排序。

建议让 Codex 创建标题为“联调”的草稿，写入“一”，改标题，追加“二”，按 ID 读取并确认正文为“一二”，删除后再次列出。不要使用真实私人内容。

## 使用真实存储

复制 `.env.example` 到本目录的 `.env`，设置下表变量，进程环境优先。停止模拟服务，改用 `mcp_server/.venv/Scripts/python -m mcp_server.main`。Codex 进程需要单独继承相同的 MCP_DEV_TOKEN，其他凭据仅提供给服务进程。

| 变量 | 用途 |
| --- | --- |
| MCP_DEV_TOKEN | 至少 32 位随机 URL 安全字符，用于本机 Bearer 认证 |
| MCP_PB_URL | PocketBase 根地址，仅回环地址允许 HTTP |
| MCP_PB_IDENTITY、MCP_PB_PASSWORD | 独立 AI 普通用户的邮箱与密码 |
| MCP_PB_USER_ID | 该用户的 15 位记录 ID，登录结果不匹配时拒绝操作 |

按[集合字段及权限规则](../backend/modules/scratchpad/README.md#草稿-scratchpads)准备专用账号及存储。禁止使用个人或管理员账号。服务启动即清理，之后每小时检查一次，仅删除该 AI 账号下 updated 已满 72 小时的草稿，删除前重新读取。读取不续期，时间无效时跳过，失败后下轮重试。服务停机期间不清理。

## 工具与限制

| 工具 | 参数与结果 |
| --- | --- |
| scratchpad_list | page 从 1 开始，per_page 默认 20、最多 100，按更新时间倒序返回分页摘要 |
| scratchpad_create | title 和 content 必填，返回摘要和 ID |
| scratchpad_read | id，返回含正文的草稿 |
| scratchpad_update | id，title 和 content 至少一项，替换指定字段，返回摘要 |
| scratchpad_append | id 和非空 content，原样追加，返回摘要 |
| scratchpad_delete | id，永久删除，返回 deleted ID |

请求体最多 2 MiB，包含 JSON 和协议开销。只运行一个进程、一个 worker，AI 账号只通过该实例写入。所有写操作和过期删除串行执行，追加在锁内读取最新内容再写回。整段替换以最后一次写入为准。锁无法协调其他实例或直接写入 PocketBase 的客户端。写入超时时先读取核对，重复追加可能造成重复内容。

## 验证和部署边界

运行 `mcp_server/.venv/Scripts/python -m unittest mcp_server.test_server -v` 和 `caddy validate --config Caddyfile`。真实联调还需使用两个独立测试账号验证列表隔离、跨账号 ID 读取和写入被拒绝，以及过期清理不会影响其他账号。

当前仅允许本机 Host，Caddy 也仅转发回环来源的 /mcp。公网接入前需单独验证 ChatGPT 的 OAuth 发现、授权、令牌校验与写入确认，配置允许的域名及来源，再由 HTTPS Caddy 转发至 127.0.0.1:8766。保留单进程和独立受限环境文件，不要直接公开开发端点。
