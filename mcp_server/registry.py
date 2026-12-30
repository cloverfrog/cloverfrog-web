from collections.abc import Awaitable, Callable, Iterable

from jsonschema import ValidationError, validate
from mcp.server import Server
from mcp.types import Tool

from .pocketbase import StorageError

Handler = Callable[[str, dict], Awaitable[dict]]


class ToolRegistry:
    """工具发现和调用共用同一份映射，启动时拒绝重名工具。"""

    def __init__(self):
        self.entries: dict[str, tuple[Tool, Handler]] = {}

    def include(self, tools: Iterable[Tool], handler: Handler):
        for tool in tools:
            if tool.name in self.entries:
                raise ValueError(f'工具名重复 {tool.name}')
            self.entries[tool.name] = tool, handler

    async def list_tools(self):
        return [tool for tool, _ in self.entries.values()]

    async def call_tool(self, name, arguments):
        if name not in self.entries:
            raise ValueError('未知工具')
        tool, handler = self.entries[name]
        try:
            validate(arguments, tool.inputSchema)
        except ValidationError as error:
            raise ValueError(f'参数不符合要求，请检查 {error.json_path}') from None
        try:
            return await handler(name, arguments)
        except StorageError as error:
            raise ValueError(str(error)) from None
        except Exception:
            raise ValueError('处理失败，请核对操作结果') from None

    def server(self):
        server = Server('cloverfrog')
        server.list_tools()(self.list_tools)
        # 自行校验以避免 SDK 将包含原始参数的异常返回给客户端。
        server.call_tool(validate_input=False)(self.call_tool)
        return server
