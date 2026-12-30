import asyncio
import json
import os
import unittest
from dataclasses import replace
from datetime import datetime, timezone

import httpx
import uvicorn
from starlette.testclient import TestClient

from .main import MAX_BODY, create_app
from .pocketbase import PocketBase, Settings, StorageError
from .scratchpad import PATH, Scratchpad

OWNER = 'a' * 15
ID = 'b' * 15
SETTINGS = Settings('http://localhost', 'test', 'test', OWNER, 't' * 32)
HEADERS = {'Authorization': 'Bearer ' + SETTINGS.token, 'Accept': 'application/json, text/event-stream'}
NOW = '2026-12-30 12:00:00.000Z'


class MemoryStore:
    def __init__(self):
        self.rows = {}
        self.next_id = 1
        self.user = OWNER
        self.fail = False
        self.logins = 0

    async def __call__(self, request):
        path = request.url.path
        if self.fail:
            raise httpx.ConnectError('private upstream details')
        if path == '/api/collections/users/auth-with-password':
            self.logins += 1
            return httpx.Response(200, json={'token': 'session', 'record': {
                'id': self.user, 'collectionName': 'users'}})
        if request.headers.get('authorization') != 'session':
            return httpx.Response(401)
        data = json.loads(request.content or b'{}')
        now = datetime.now(timezone.utc).isoformat()
        if path == PATH:
            if request.method == 'GET':
                page = int(request.url.params['page'])
                size = int(request.url.params['perPage'])
                rows = [r for r in self.rows.values() if r['owner'] == OWNER]
                return httpx.Response(200, json={
                    'items': rows[(page-1)*size:page*size], 'page': page, 'perPage': size,
                    'totalItems': len(rows), 'totalPages': (len(rows)+size-1)//size,
                })
            id = str(self.next_id).zfill(15)
            self.next_id += 1
            self.rows[id] = dict(data, id=id, created=now, updated=now)
        else:
            id = path.removeprefix(PATH + '/')
            if id not in self.rows:
                return httpx.Response(404)
            if request.method == 'DELETE':
                del self.rows[id]
                return httpx.Response(204)
            if request.method == 'PATCH':
                self.rows[id].update(data, updated=now)
        # 故意允许按 ID 返回其他用户的记录，验证应用层也会拒绝。
        result = httpx.Response(200, json=self.rows[id])
        await asyncio.sleep(0)
        return result


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        app = create_app(SETTINGS, httpx.MockTransport(self.store))
        self.client = self.enterContext(TestClient(app, base_url='http://127.0.0.1:8766'))

    def rpc(self, method, **params):
        response = self.client.post('/mcp', headers=HEADERS, json={
            'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params,
        })
        self.assertEqual(response.status_code, 200, response.text[:200])
        return response.json()['result']

    def call(self, action, error=False, **args):
        result = self.rpc('tools/call', name='scratchpad_' + action, arguments=args)
        self.assertEqual(result['isError'], error, str(result)[:200])
        return result['content'][0]['text'] if error else result['structuredContent']

    def test_auth_and_size(self):
        for auth in ('', 'Bearer incorrect'):
            self.assertEqual(self.client.post('/mcp', headers={'Authorization': auth}).status_code, 401)
        self.assertEqual(self.client.post('/mcp', headers=HEADERS, content=b'x'*(MAX_BODY+1)).status_code, 413)

    def test_tools(self):
        self.assertEqual(len(self.rpc('tools/list')['tools']), 6)
        id = self.call('create', title='日记', content='一')['id']
        self.assertEqual(self.store.rows[id]['owner'], OWNER)
        self.call('create', title='其他', content='')
        page = self.call('list', page=2, per_page=1)
        self.assertEqual(page['totalPages'], 2)
        self.assertNotIn('content', page['items'][0])
        self.call('update', id=id, title='新标题')
        self.call('append', id=id, content='二')
        self.assertEqual(self.call('read', id=id)['content'], '一二')
        self.call('delete', id=id)
        self.call('read', error=True, id=id)

    def test_isolation_and_validation(self):
        self.store.rows[ID] = {'id': ID, 'owner': 'personal'}
        for action in ('read', 'delete', 'append', 'update'):
            extra = {'content': 'x'} if action in ('append', 'update') else {}
            self.call(action, error=True, id=ID, **extra)
        self.assertEqual(self.store.rows[ID], {'id': ID, 'owner': 'personal'})
        self.call('create', error=True, title='', content='', owner=OWNER)
        self.call('list', error=True, per_page=101)
        self.call('read', error=True, id='../')
        self.call('create', error=True, title='x'*501, content='')

    def test_unavailable(self):
        self.store.fail = True
        self.assertNotIn('private', self.call('list', error=True))

    def test_partial_update(self):
        id = self.call('create', title='keep', content='initial')['id']
        self.call('update', id=id, error=True)
        self.call('update', id=id, content='')
        record = self.call('read', id=id)
        self.assertEqual((record['title'], record['content']), ('keep', ''))


class StorageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = MemoryStore()
        client = await self.enterAsyncContext(httpx.AsyncClient(
            base_url=SETTINGS.url, transport=httpx.MockTransport(self.store)))
        self.db = PocketBase(SETTINGS, client)
        self.pad = Scratchpad(self.db)

    async def test_account_and_refresh(self):
        self.store.user = 'personal'
        with self.assertRaises(StorageError):
            await self.pad.page()
        self.store.user = OWNER
        self.db.token = 'expired'
        await self.pad.page()
        self.assertEqual(self.store.logins, 2)

    async def test_append(self):
        record = await self.pad.call('scratchpad_create', {'title': '', 'content': ''})
        await asyncio.gather(*(self.pad.call('scratchpad_append', {
            'id': record['id'], 'content': c}) for c in 'abcdef'))
        self.assertCountEqual((await self.pad.read(record['id']))['content'], 'abcdef')

    async def test_cleanup(self):
        for n in range(101):
            id = str(n).zfill(15)
            self.store.rows[id] = dict(id=id, owner=OWNER, updated='2026-12-27 12:00:00.000Z')
        for id, updated in [('c'*15, NOW), ('d'*15, 'bad'), ('e'*15, '2026-12-27 12:00:00.001Z')]:
            self.store.rows[id] = dict(id=id, owner=OWNER, updated=updated)
        self.store.rows[ID] = dict(id=ID, owner='personal', updated='2020-01-01 00:00:00Z')
        await self.pad.clean(datetime(2026, 12, 30, 12, tzinfo=timezone.utc))
        self.assertEqual(set(self.store.rows), {ID, 'c'*15, 'd'*15, 'e'*15})


if __name__ == '__main__':
    # 单独的离线联调入口，绝不回退到真实存储。
    token = os.environ.get('MCP_DEV_TOKEN', '')
    if len(token) < 32 or not token.isascii():
        raise SystemExit('请先设置随机 MCP_DEV_TOKEN')
    app = create_app(replace(SETTINGS, token=token), httpx.MockTransport(MemoryStore()))
    uvicorn.run(app, host='127.0.0.1', port=8766, access_log=False)
