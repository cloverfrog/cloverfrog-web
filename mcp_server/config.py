import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


def load_dev_token():
    load_dotenv(Path(__file__).with_name('.env'), interpolate=False)
    token = os.environ.get('MCP_DEV_TOKEN', '')
    if not re.fullmatch('[A-Za-z0-9_-]{32,}', token):
        raise ValueError('请设置至少 32 位的随机 MCP_DEV_TOKEN')
    return token


@dataclass(frozen=True, repr=False)
class Settings:
    url: str
    identity: str
    password: str
    owner: str
    token: str

    @classmethod
    def load(cls):
        token = load_dev_token()
        settings = cls(
            url=os.environ.get('MCP_PB_URL', ''),
            identity=os.environ.get('MCP_PB_IDENTITY', ''),
            password=os.environ.get('MCP_PB_PASSWORD', ''),
            owner=os.environ.get('MCP_PB_USER_ID', ''),
            token=token,
        )
        url = urlsplit(settings.url)
        if not url.hostname or url.username or url.query or url.fragment or url.path.strip('/'):
            raise ValueError('MCP_PB_URL 必须是 PocketBase 服务地址')
        if url.scheme != 'https' and not (
            url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1', '::1')
        ):
            raise ValueError('仅回环地址允许 HTTP')
        if not settings.identity or not settings.password or not re.fullmatch('[a-z0-9]{15}', settings.owner):
            raise ValueError('请配置 AI 专用普通用户的身份、密码和用户 ID')
        return settings
