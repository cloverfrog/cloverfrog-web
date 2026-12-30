import asyncio

import httpx

from .config import Settings


class StorageError(Exception):
    """仅携带可安全返回给客户端的错误信息。"""


class PocketBase:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client
        self.token = ''
        self.login_lock = asyncio.Lock()

    async def login(self):
        response = await self.client.post('/api/collections/users/auth-with-password', json={
            'identity': self.settings.identity, 'password': self.settings.password,
        })
        response.raise_for_status()
        data = response.json()
        user = data['record']
        if user['collectionName'] != 'users' or user['id'] != self.settings.owner or not data['token']:
            raise StorageError('AI 存储账号不匹配')
        self.token = data['token']

    async def request(self, method, path, **kwargs):
        try:
            for attempt in range(2):
                async with self.login_lock:
                    if not self.token:
                        await self.login()
                    token = self.token
                response = await self.client.request(
                    method, path, headers={'Authorization': token}, **kwargs
                )
                if response.status_code != 401 or attempt:
                    break
                if self.token == token:
                    self.token = ''
            if response.status_code in (403, 404):
                raise StorageError('记录不存在或无权访问')
            if response.status_code in (400, 413):
                raise StorageError('存储服务拒绝参数或内容过大')
            response.raise_for_status()
            return None if method == 'DELETE' else response.json()
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise StorageError('存储服务异常，请核对记录状态后再试') from None
