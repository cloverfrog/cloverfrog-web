import asyncio
from contextlib import asynccontextmanager, suppress

from mcp.types import Tool, ToolAnnotations

from .service import MAX_CONTENT, Scratchpad

ID = {'type': 'string', 'pattern': '^[a-z0-9]{15}$', 'maxLength': 15}
TITLE = {'type': 'string', 'maxLength': 500}
CONTENT = {'type': 'string', 'maxLength': MAX_CONTENT}


def tool(action, description, fields, required=()):
    return Tool(
        name='scratchpad_' + action, description=description,
        inputSchema={'type': 'object', 'properties': fields, 'required': list(required),
                     'additionalProperties': False},
        annotations=ToolAnnotations(readOnlyHint=action in ('list', 'read'),
                                    destructiveHint=action in ('delete', 'update'),
                                    openWorldHint=False),
    )


TOOLS = [
    tool('list', '按最近保存时间倒序列出 AI 草稿摘要，不含正文。', {
        'page': {'type': 'integer', 'minimum': 1, 'maximum': 1000000, 'default': 1},
        'per_page': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 20},
    }),
    tool('create', '创建临时草稿，最后保存 72 小时后过期。', {
        'title': TITLE, 'content': CONTENT,
    }, ['title', 'content']),
    tool('read', '按 ID 读取完整草稿，读取不续期。', {'id': ID}, ['id']),
    tool('update', '替换标题或正文，至少提供一项，未提供的字段保持不变。', {
        'id': ID, 'title': TITLE, 'content': CONTENT,
    }, ['id']),
    tool('append', '原样追加非空文本，不自动换行。结果不确定时先读取确认，避免重复追加。', {
        'id': ID, 'content': {**CONTENT, 'minLength': 1},
    }, ['id', 'content']),
    tool('delete', '按 ID 永久删除 AI 草稿，不可撤销。', {'id': ID}, ['id']),
]


def register(registry, db):
    service = Scratchpad(db)
    registry.include(TOOLS, service.call)
    return lifespan(service)


@asynccontextmanager
async def lifespan(service):
    cleanup = asyncio.create_task(service.cleanup_loop())
    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup
