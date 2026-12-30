import asyncio
import unittest
from datetime import datetime, timezone

import httpx
from starlette.testclient import TestClient

from ..main import create_app
from ..modules.scratchpad.check import check
from ..modules.scratchpad.service import Scratchpad
from ..pocketbase import PocketBase, StorageError
from .memory import HEADERS, ID, NOW, OWNER, SETTINGS, MemoryStore


class ScratchpadToolTests(unittest.TestCase):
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

    async def test_read_only_check(self):
        self.store.rows[ID] = dict(id=ID, owner=OWNER, updated='2000-01-01 00:00:00Z')
        transport = httpx.MockTransport(self.store)
        self.assertEqual(await check(SETTINGS, transport), 1)
        self.assertIn(ID, self.store.rows)
        self.store.user = 'personal'
        with self.assertRaises(StorageError):
            await check(SETTINGS, transport)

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
