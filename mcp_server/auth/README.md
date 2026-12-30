# 本地 MCP 认证

客户端每次请求发送 Authorization Bearer 凭据。缺失或错误时返回 401。MCP 不读取网站 Cookie。MCP_DEV_TOKEN 与 PocketBase 密码、会话 token 相互独立。只有服务端需要 PocketBase 凭据。

在仓库根目录执行以下命令生成随机值，填入 mcp_server/.env 的 MCP_DEV_TOKEN。不要将它贴到对话中。

~~~powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
~~~

在另一个 PowerShell 终端使用同一个开发 token 启动 Codex CLI。下面仅把 MCP_DEV_TOKEN 传给客户端，使用本次进程的配置，不修改全局注册。

~~~powershell
$env:MCP_DEV_TOKEN = mcp_server/.venv/Scripts/python -c "from mcp_server.config import load_dev_token; print(load_dev_token())"
if ($LASTEXITCODE -ne 0) { throw '请检查 MCP_DEV_TOKEN' }
codex -c 'mcp_servers.cloverfrog.url="http://127.0.0.1:8766/mcp"' -c 'mcp_servers.cloverfrog.bearer_token_env_var="MCP_DEV_TOKEN"'
~~~

用 /mcp 查看工具。退出后关闭该终端，或执行 Remove-Item Env:MCP_DEV_TOKEN。若服务端通过进程环境覆盖了文件，客户端也要使用覆盖后的值。
