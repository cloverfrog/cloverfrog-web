import unittest

import httpx
from mcp.types import Tool
from starlette.testclient import TestClient

from ..main import MAX_BODY, create_app
from ..registry import ToolRegistry
from .memory import HEADERS, SETTINGS, MemoryStore


class EndpointTests(unittest.TestCase):
    def setUp(self):
        app = create_app(SETTINGS, httpx.MockTransport(MemoryStore()))
        self.client = self.enterContext(TestClient(app, base_url='http://127.0.0.1:8766'))

    def test_auth_and_size(self):
        for auth in ('', 'Bearer incorrect'):
            self.assertEqual(self.client.post('/mcp', headers={'Authorization': auth}).status_code, 401)
        self.assertEqual(self.client.post('/mcp', headers=HEADERS, content=b'x'*(MAX_BODY+1)).status_code, 413)

class RegistryTests(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch(self):
        registry = ToolRegistry()

        async def first(name, args):
            return {'module': 'one'}

        async def second(name, args):
            return {'module': 'two'}

        one = Tool(name='one_list', inputSchema={'type': 'object'})
        two = Tool(name='two_list', inputSchema={'type': 'object'})
        registry.include([one], first)
        registry.include([two], second)
        self.assertEqual(await registry.list_tools(), [one, two])
        self.assertEqual(await registry.call_tool(one.name, {}), {'module': 'one'})
        self.assertEqual(await registry.call_tool(two.name, {}), {'module': 'two'})
        with self.assertRaises(ValueError):
            registry.include([one], second)
        with self.assertRaises(ValueError):
            await registry.call_tool('unknown', {})
