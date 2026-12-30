"""只登录和查看列表，绝不启动清理任务。"""
import asyncio

import httpx

from ...config import Settings
from ...pocketbase import PocketBase, StorageError
from .service import Scratchpad


async def check(settings, transport=None):
    async with httpx.AsyncClient(
        base_url=settings.url, timeout=15, trust_env=False, transport=transport
    ) as client:
        result = await Scratchpad(PocketBase(settings, client)).page(per_page=1)
        return result['totalItems']


if __name__ == '__main__':
    try:
        count = asyncio.run(check(Settings.load()))
    except (ValueError, StorageError) as error:
        raise SystemExit(str(error)) from None
    print(f'普通用户 ID 匹配，当前可见草稿数为 {count}。未启动清理。')
