from dataclasses import replace

import httpx
import uvicorn

from ..config import load_dev_token
from ..main import create_app
from .memory import SETTINGS, MemoryStore


if __name__ == '__main__':
    # 单独的离线联调入口，绝不回退到真实存储。
    token = load_dev_token()
    app = create_app(replace(SETTINGS, token=token), httpx.MockTransport(MemoryStore()))
    uvicorn.run(app, host='127.0.0.1', port=8766, access_log=False)
