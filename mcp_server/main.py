from contextlib import AsyncExitStack, asynccontextmanager

import httpx
import uvicorn
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.routing import Route

from .auth import BearerEndpoint
from .config import Settings
from .modules import scratchpad
from .pocketbase import PocketBase
from .registry import ToolRegistry

MAX_BODY = 2 * 1024 * 1024


def create_app(settings, transport=None):
    client = httpx.AsyncClient(base_url=settings.url, timeout=15, trust_env=False, transport=transport)
    db = PocketBase(settings, client)
    registry = ToolRegistry()
    modules = [scratchpad.register(registry, db)]

    manager = StreamableHTTPSessionManager(
        registry.server(), stateless=True, json_response=True, max_request_body_size=MAX_BODY,
        security_settings=TransportSecuritySettings(
            allowed_hosts=['localhost:*', '127.0.0.1:*'],
            allowed_origins=['http://localhost:*', 'http://127.0.0.1:*'],
        ),
    )

    @asynccontextmanager
    async def lifespan(app):
        async with client, AsyncExitStack() as stack:
            for module in modules:
                await stack.enter_async_context(module)
            async with manager.run():
                yield

    endpoint = BearerEndpoint(manager.handle_request, settings.token)
    return Starlette(routes=[Route('/mcp', endpoint)], lifespan=lifespan)


if __name__ == '__main__':
    uvicorn.run(create_app(Settings.load()), host='127.0.0.1', port=8766, access_log=False)
