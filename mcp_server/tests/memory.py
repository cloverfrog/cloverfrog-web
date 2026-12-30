import asyncio
import json
from datetime import datetime, timezone

import httpx

from ..config import Settings
from ..modules.scratchpad.service import PATH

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
