import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

from mcp.types import Tool, ToolAnnotations

from .pocketbase import PocketBase, StorageError

PATH = '/api/collections/scratchpads/records'
ID = {'type': 'string', 'pattern': '^[a-z0-9]{15}$', 'maxLength': 15}
TITLE = {'type': 'string', 'maxLength': 500}
CONTENT = {'type': 'string', 'maxLength': 2_000_000}
SUMMARY = ('id', 'title', 'created', 'updated')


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


def expired(record, cutoff):
    try:
        return datetime.fromisoformat(record['updated'].replace('Z', '+00:00')) <= cutoff
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


class Scratchpad:
    def __init__(self, db: PocketBase):
        self.db = db
        self.owner = db.settings.owner
        # 单进程、单 AI 身份，所有写操作和清理共用锁。
        self.write_lock = asyncio.Lock()

    def check(self, record, expected=None):
        if (record.get('owner') != self.owner or not re.fullmatch('[a-z0-9]{15}', record['id'])
                or (expected and record['id'] != expected)):
            raise StorageError('草稿不存在或无权访问')
        return record

    async def read(self, id):
        return self.check(await self.db.request('GET', f'{PATH}/{id}'), id)

    async def page(self, page=1, per_page=20):
        result = await self.db.request('GET', PATH, params={
            'page': int(page), 'perPage': int(per_page), 'sort': '-updated,-id',
            'fields': 'id,title,created,updated,owner',
            'filter': f'owner = "{self.owner}"',
        })
        for record in result['items']:
            self.check(record)
        return result

    async def call(self, name, args):
        if name == 'scratchpad_list':
            result = await self.page(**args)
            return {**{key: result[key] for key in ('page', 'perPage', 'totalPages', 'totalItems')},
                    'items': [{k: r[k] for k in SUMMARY} for r in result['items']]}
        if name == 'scratchpad_read':
            record = await self.read(args['id'])
        else:
            async with self.write_lock:
                record = await self.write(name, **args)
            if name == 'scratchpad_delete':
                return {'deleted': record['id']}
        fields = (*SUMMARY, 'content') if name == 'scratchpad_read' else SUMMARY
        return {key: record[key] for key in fields}

    async def write(self, name, id=None, **fields):
        if name == 'scratchpad_create':
            return self.check(await self.db.request('POST', PATH, json={**fields, 'owner': self.owner}))
        current = await self.read(id)
        path = f'{PATH}/{id}'
        if name == 'scratchpad_delete':
            await self.db.request('DELETE', path)
            return current
        if name == 'scratchpad_append':
            fields['content'] = current['content'] + fields['content']
            if len(fields['content']) > CONTENT['maxLength']:
                raise StorageError('追加后正文超过 200 万字符')
        if not fields:
            raise StorageError('请提供 title 或 content')
        return self.check(await self.db.request('PATCH', path, json=fields), id)

    async def clean(self, now):
        cutoff = now - timedelta(hours=72)
        # 先收集再删除，避免删除导致后续分页偏移。
        candidates = []
        page = 1
        while True:
            data = await self.page(page, 100)
            candidates.extend(r['id'] for r in data['items'] if expired(r, cutoff))
            if page >= data['totalPages']:
                break
            page += 1
        for id in candidates:
            async with self.write_lock:
                try:
                    if expired(await self.read(id), cutoff):
                        await self.db.request('DELETE', f'{PATH}/{id}')
                except StorageError:
                    logging.warning('清理单条 AI 草稿失败，将在下一轮重试')

    async def cleanup_loop(self):
        while True:
            try:
                await self.clean(datetime.now(timezone.utc))
            except Exception:
                logging.warning('AI 草稿清理失败，将在下一轮重试')
            await asyncio.sleep(3600)
