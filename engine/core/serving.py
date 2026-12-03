from __future__ import annotations
import gzip
import os
import re
from fastapi import Request
from fastapi.encoders import jsonable_encoder
from starlette.datastructures import URL
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse, RedirectResponse

def _accepts_gzip(value: str) -> bool:
    for part in value.lower().split(','):
        name, *parameters = part.strip().split(';')
        if name != 'gzip':
            continue
        quality = 1.0
        for parameter in parameters:
            key, _, raw = parameter.strip().partition('=')
            if key == 'q':
                try:
                    quality = float(raw)
                except ValueError:
                    quality = 0
        return quality > 0
    return False

def json_payload(data, request: Request | None=None):
    if request is None:
        return data
    response = JSONResponse(jsonable_encoder(data), headers={'Vary': 'Accept-Encoding', 'Content-Encoding': 'identity'})
    if len(response.body) >= 1024 and _accepts_gzip(request.headers.get('accept-encoding', '')):
        response.body = gzip.compress(response.body, compresslevel=1, mtime=0)
        response.headers['Content-Encoding'] = 'gzip'
        response.headers['Content-Length'] = str(len(response.body))
    return response

class ServingMiddleware:

    def __init__(self, app):
        self.app = app
        self.compressed = GZipMiddleware(app, minimum_size=1024, compresslevel=1)
        self.media_origin = os.environ.get('CASTDEN_MEDIA_ORIGIN', '').rstrip('/')
        if self.media_origin:
            if re.fullmatch(':\\d{1,5}', self.media_origin):
                if not 1 <= int(self.media_origin[1:]) <= 65535:
                    raise ValueError('CASTDEN_MEDIA_ORIGIN port must be between 1 and 65535')
            else:
                url = URL(self.media_origin)
                if url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
                    raise ValueError('CASTDEN_MEDIA_ORIGIN must be :PORT or an http(s) origin')

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope.get('path', '').startswith('/media/'):
            if self.media_origin and scope['method'] in {'GET', 'HEAD'}:
                url = URL(scope=scope)
                if self.media_origin.startswith(':'):
                    url = url.replace(port=int(self.media_origin[1:]))
                else:
                    origin = URL(self.media_origin)
                    url = url.replace(scheme=origin.scheme, netloc=origin.netloc)
                await RedirectResponse(str(url), status_code=307)(scope, receive, send)
                return
            await self.app(scope, receive, send)
            return
        await self.compressed(scope, receive, send)
