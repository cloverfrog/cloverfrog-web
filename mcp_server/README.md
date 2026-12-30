# MCP 聚合服务

独立 Python 进程，所有业务工具共用 Streamable HTTP 端点 /mcp。请求体上限 2 MiB，包含 JSON 和协议开销。

- main.py 组装模块和共享 HTTP 客户端，管理服务生命周期。
- [auth/](auth/README.md) 负责客户端认证，config.py 加载环境变量。
- pocketbase.py 使用普通用户登录并校验身份，统一处理存储请求。
- registry.py 负责工具发现、校验、分发和重名检测。
- modules/ 按业务组织，见 [Scratchpad](modules/scratchpad/README.md)。
- tests/ 包含公共服务和业务测试、离线演示入口。

接入模块时，在模块内定义带业务前缀的工具和异步处理函数，通过 registry.include(tools, handler) 注册。handler 接收工具名和已校验参数，返回字典。模块的 register 返回异步生命周期上下文，在 main.py 的 modules 中显式组装。模块自行管理后台任务，模块之间不互相导入。

## 配置

以下命令在仓库根目录执行，使用 PowerShell、uv、Python 3.11+。已有虚拟环境时跳过第一行。

~~~powershell
uv venv mcp_server/.venv
uv pip install --python mcp_server/.venv -r mcp_server/requirements.txt
if (!(Test-Path mcp_server/.env)) { Copy-Item mcp_server/.env.example mcp_server/.env }
~~~

先按[认证说明](auth/README.md)生成并填写 MCP_DEV_TOKEN。配置保存在 mcp_server/.env，进程环境变量优先。不要提交凭据。真实存储启用前先完成[账号准备与只读检查](modules/scratchpad/README.md#真实-pocketbase-接入)。

| 变量 | 用途 |
| --- | --- |
| MCP_DEV_TOKEN | 至少 32 位随机字母、数字、下划线或短横线，用于本机 Bearer 认证 |
| MCP_PB_URL | PocketBase 根地址，仅回环地址允许 HTTP |
| MCP_PB_IDENTITY、MCP_PB_PASSWORD | 独立 AI 普通用户的邮箱与密码 |
| MCP_PB_USER_ID | 该用户的 15 位记录 ID，登录结果不匹配时拒绝操作 |

## 启动与联调

每次只启动一个进程。真实存储使用以下命令，前台运行，Ctrl+C 停止。

~~~powershell
mcp_server/.venv/Scripts/python -m mcp_server.main
~~~

离线演示可改用以下命令。只使用内存模拟存储，重启清空，不验证真实集合权限或排序。

~~~powershell
mcp_server/.venv/Scripts/python -m mcp_server.tests.demo
~~~

按[客户端认证说明](auth/README.md)在另一个终端接入 Codex。直连地址为 http://127.0.0.1:8766/mcp，也可启动[本地 Caddy](../README.md#本地联调)使用 http://127.0.0.1:8080/mcp。

## 验证和部署边界

~~~powershell
mcp_server/.venv/Scripts/python -m unittest discover -s mcp_server/tests -t . -v
caddy validate --config Caddyfile
~~~

当前仅允许本机 Host，Caddy 也仅转发回环来源的 /mcp。公网接入前需单独验证 ChatGPT 的 OAuth 发现、授权、令牌校验与写入确认，配置允许的域名及来源，再由 HTTPS Caddy 转发至 127.0.0.1:8766。保留单进程和独立受限环境文件，不要直接公开开发端点。
