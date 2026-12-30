import asyncio
import secrets
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from jsonschema import ValidationError, validate
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from .pocketbase import PocketBase, Settings, StorageError
from .scratchpad import TOOLS, Scratchpad

MAX_BODY = 2 * 1024 * 1024


class LocalEndpoint:
    def __init__(self, manager, token):
        self.manager = manager
        self.authorization = b'Bearer ' + token.encode('ascii')

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        auth = request.headers.get('authorization', '').encode('latin1')
        if not secrets.compare_digest(auth, self.authorization):
            response = PlainTextResponse('Unauthorized', 401, headers={'WWW-Authenticate': 'Bearer'})
            return await response(scope, receive, send)
        await self.manager.handle_request(scope, receive, send)


def create_app(settings, transport=None):
    client = httpx.AsyncClient(base_url=settings.url, timeout=15, trust_env=False, transport=transport)
    scratchpad = Scratchpad(PocketBase(settings, client))
    server = Server('cloverfrog')
    tools = {tool.name: tool for tool in TOOLS}

    @server.list_tools()
    async def list_tools():
        return list(tools.values())

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        if name not in tools:
            raise ValueError('未知工具')
        try:
            validate(arguments, tools[name].inputSchema)
            return await scratchpad.call(name, arguments)
        except ValidationError as error:
            raise ValueError(f'参数不符合要求，请检查 {error.json_path}') from None
        except StorageError as error:
            raise ValueError(str(error)) from None
        except Exception:
            raise ValueError('处理失败，请核对草稿状态') from None

    manager = StreamableHTTPSessionManager(
        server, stateless=True, json_response=True, max_request_body_size=MAX_BODY,
        security_settings=TransportSecuritySettings(
            allowed_hosts=['localhost:*', '127.0.0.1:*'],
            allowed_origins=['http://localhost:*', 'http://127.0.0.1:*'],
        ),
    )

    @asynccontextmanager
    async def lifespan(app):
        async with client, manager.run():
            cleanup = asyncio.create_task(scratchpad.cleanup_loop())
            try:
                yield
            finally:
                cleanup.cancel()
                with suppress(asyncio.CancelledError):
                    await cleanup

    return Starlette(routes=[Route('/mcp', LocalEndpoint(manager, settings.token))], lifespan=lifespan)


if __name__ == '__main__':
    load_dotenv(Path(__file__).with_name('.env'))
    uvicorn.run(create_app(Settings.load()), host='127.0.0.1', port=8766, access_log=False)
