import asyncio
import os
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


class StorageError(Exception):
    """仅携带可安全返回给客户端的错误信息。"""


@dataclass(frozen=True, repr=False)
class Settings:
    url: str
    identity: str
    password: str
    owner: str
    token: str

    @classmethod
    def load(cls):
        settings = cls(*(os.environ.get('MCP_' + key, '') for key in (
            'PB_URL', 'PB_IDENTITY', 'PB_PASSWORD', 'PB_USER_ID', 'DEV_TOKEN'
        )))
        url = urlsplit(settings.url)
        if not url.hostname or url.username or url.query or url.fragment or url.path.strip('/'):
            raise ValueError('MCP_PB_URL 必须是 PocketBase 服务地址')
        if url.scheme != 'https' and not (
            url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1', '::1')
        ):
            raise ValueError('仅回环地址允许 HTTP')
        if not settings.identity or not settings.password or not re.fullmatch('[a-z0-9]{15}', settings.owner):
            raise ValueError('请配置 AI 专用普通用户的身份、密码和用户 ID')
        if not re.fullmatch('[A-Za-z0-9_-]{32,}', settings.token):
            raise ValueError('请设置至少 32 位的随机 MCP_DEV_TOKEN')
        return settings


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
                raise StorageError('草稿不存在或无权访问')
            if response.status_code in (400, 413):
                raise StorageError('存储服务拒绝参数或内容过大')
            response.raise_for_status()
            return None if method == 'DELETE' else response.json()
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise StorageError('存储服务异常，请核对草稿状态后再试') from None
