import secrets

from starlette.requests import Request
from starlette.responses import PlainTextResponse


class BearerEndpoint:
    def __init__(self, endpoint, token):
        self.endpoint = endpoint
        self.authorization = b'Bearer ' + token.encode('ascii')

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        auth = request.headers.get('authorization', '').encode('latin1')
        if not secrets.compare_digest(auth, self.authorization):
            response = PlainTextResponse('Unauthorized', 401, headers={'WWW-Authenticate': 'Bearer'})
            return await response(scope, receive, send)
        await self.endpoint(scope, receive, send)
