"""Gateway for the optional video-to-vrma service."""
import asyncio
import hmac
import json
import re
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from .backend import send_request
from .transport import (MAX_CONTROL_RESPONSE, UpstreamStream, close_response,
                        read_and_close, relay_pair, ResponseTooLarge)

PREFIX = '/v1/motions/captures'
CAMERA_PATH = re.compile(PREFIX + r'/[0-9a-f]{32}/camera')
MAX_JPEG = 2 * 1024**2


class CaptureStart(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    source: str = Field('browser-camera', min_length=1, max_length=128)
    fps: int = Field(30, ge=5, le=60, strict=True)
    chunk_duration: float = Field(.5, ge=.1, le=5)
    root_motion: StrictBool = False
    record: StrictBool = True
    max_duration: float = Field(300, ge=0, le=600)
    preview: StrictBool = True
    initialPose: dict | None = None
    session_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


def capture_id(value):
    if not re.fullmatch(r'[0-9a-f]{32}', value):
        raise HTTPException(404, 'Unknown capture')
    return value


def camera_origin_ok(headers):
    origin = headers.get('origin')
    if origin is None:
        return True  # native clients authenticate the handshake
    try:
        u = urlsplit(origin)
        return (u.scheme in ('http', 'https') and not u.path and not u.query
                and not u.fragment and u.username is None
                and u.netloc.lower() == headers.get('host', '').lower())
    except ValueError:
        return False


def websocket_auth_mode(headers, expected):
    """Bearer handshake for native clients; same-origin WebUI fallback only.

    An invalid explicit Authorization header must never fall back to JSON auth.
    The fallback still requires a valid API key before any backend is contacted.
    """
    if not camera_origin_ok(headers):
        return None
    if 'authorization' in headers:
        return 'bearer' if hmac.compare_digest(
            headers['authorization'].encode(), expected) else None
    return 'browser' if 'origin' in headers else None


class CaptureBackend:
    def __init__(self, backend):
        self.backend = backend

    async def probe(self):
        if not self.backend.url:
            return {'status': 'disabled', 'models': []}
        try:
            info = await self.json('GET', '/health', timeout=3)
            return {'status': 'ok' if info.get('ready') else 'unavailable',
                    'models': ['instanthmr-' + info['model']] if info.get('ready') else []}
        except (HTTPException, KeyError, TypeError, AttributeError):
            return {'status': 'unavailable', 'models': []}

    async def request(self, method, suffix='', payload=None, timeout=None):
        options = {}
        if payload is not None:
            options['json'] = payload
        if timeout is not None:
            options['timeout'] = timeout
        # A live capture may wait indefinitely for the next frame; keepalives
        # and downstream disconnects govern the streaming lifetime.
        if suffix.endswith('/stream'):
            options['timeout'] = httpx.Timeout(None, connect=5)
        r = await send_request(self.backend, method, PREFIX + suffix, label='Capture backend', **options)
        if not r.is_success:
            try:
                detail = json.loads(await read_and_close(r, MAX_CONTROL_RESPONSE)).get('detail')
            except (ValueError, httpx.HTTPError, AttributeError):
                detail = None
            code = r.status_code if r.status_code in (400,404,409,413,415,422,429,503,504) else 502
            raise HTTPException(code, detail if isinstance(detail,str) else 'Capture backend rejected request')
        return r

    async def json(self, method, suffix='', payload=None, timeout=None):
        r = await self.request(method, suffix, payload, timeout)
        try:
            data = json.loads(await read_and_close(r, MAX_CONTROL_RESPONSE))
            if data is not None and not isinstance(data, dict):
                raise ValueError('Expected object')
            return data
        except (ValueError,httpx.HTTPError) as e:
            raise HTTPException(502, 'Invalid capture backend response') from e

    async def file(self, id, limit):
        r = await self.request('GET', '/' + capture_id(id) + '/file')
        try:
            return await read_and_close(r, limit)
        except ResponseTooLarge as exc:
            raise HTTPException(413, 'VRMA exceeds storage limit') from exc


def create_capture_router():
    router = APIRouter(prefix=PREFIX)

    def backend(request):
        return request.app.state.capture

    @router.get('/health')
    async def health(request: Request):
        return await backend(request).json('GET', '/health', timeout=5)

    @router.get('/current')
    async def current(request: Request):
        return await backend(request).json('GET', '/current')

    @router.post('', status_code=202)
    async def start(body: CaptureStart, request: Request):
        if body.record and body.max_duration == 0:
            raise HTTPException(400, 'Unlimited capture requires record=false')
        from .pose import resolve
        payload=body.model_dump(exclude={'session_id','initialPose'})
        from .settings import current
        config=current()
        for field,key,cast in [('fps','CAPTURE_FPS',int),('root_motion','CAPTURE_ROOT_MOTION',lambda x:x=='1'),('chunk_duration','CAPTURE_CHUNK_DURATION',float)]:
            if field not in body.model_fields_set:payload[field]=cast(config[key])
        initial=resolve(getattr(request.app.state,'poses',None),body.initialPose,body.session_id)
        if initial is not None:payload['initialPose']=initial
        return await backend(request).json('POST', payload=payload)

    @router.get('/{id}')
    async def status(id: str, request: Request):
        return await backend(request).json('GET', '/' + capture_id(id))

    @router.post('/{id}/stop')
    async def stop(id: str, request: Request):
        return await backend(request).json('POST', '/' + capture_id(id) + '/stop')

    @router.get('/{id}/pose')
    async def pose(id: str, request: Request):
        return await backend(request).json('GET', '/' + capture_id(id) + '/pose')

    async def relay(request, id, kind, media):
        r = await backend(request).request('GET', '/' + capture_id(id) + '/' + kind)
        async def body():
            try:
                async for piece in r.aiter_bytes():
                    yield piece
            finally:
                await close_response(r)
        headers = {'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'}
        if kind == 'file':
            headers['Content-Disposition'] = 'attachment; filename="capture.vrma"'
        return UpstreamStream(r, body(), media_type=media, headers=headers)

    @router.get('/{id}/preview')
    async def preview(id: str, request: Request):
        return await relay(request,id,'preview','image/jpeg')

    @router.get('/{id}/file')
    async def file(id: str, request: Request):
        return await relay(request,id,'file','model/gltf-binary')

    @router.get('/{id}/stream')
    async def stream(id: str, request: Request):
        return await relay(request,id,'stream','text/event-stream')

    @router.websocket('/{id}/camera')
    async def camera(ws: WebSocket, id: str):
        auth_mode = websocket_auth_mode(ws.headers, ws.app.state.auth)
        if auth_mode is None:
            await ws.close(1008)
            return
        await ws.accept()
        try:
            if auth_mode == 'browser':
                try:
                    hello = await asyncio.wait_for(ws.receive_json(), 5)
                except (ValueError, TypeError, KeyError, TimeoutError):
                    await ws.close(1008, 'Authentication required'); return
                token = hello.get('api_key') if isinstance(hello,dict) else None
                if not isinstance(token,str) or not hmac.compare_digest(
                    ('Bearer ' + token).encode(), ws.app.state.auth):
                    await ws.close(1008,'Invalid API key'); return
            b = ws.app.state.capture.backend
            if not b.url or not b.headers.get('Authorization'):
                await ws.close(1011,'Capture backend disabled or not configured'); return
            url = 'ws' + b.url[4:] + PREFIX + '/' + capture_id(id) + '/camera'
            async with connect(url, proxy=None, open_timeout=5, close_timeout=2,
                               max_size=MAX_JPEG, max_queue=2) as remote:
                await remote.send(json.dumps({'api_key': b.headers['Authorization'][7:]}))
                async def upload():
                    while True:
                        msg = await ws.receive()
                        if msg['type'] == 'websocket.disconnect': return
                        data = msg.get('bytes')
                        if data is None or len(data) > MAX_JPEG:
                            await ws.close(1009,'Expected JPEG up to 2 MiB'); return
                        await remote.send(data)
                async def download():
                    async for message in remote:
                        if not isinstance(message,str):
                            raise ValueError('Invalid camera response')
                        await ws.send_text(message)
                    await ws.close(1000)
                await relay_pair(upload, download)
        except WebSocketDisconnect:
            return
        except (ValueError,TypeError,KeyError,TimeoutError,OSError,WebSocketException,HTTPException,RuntimeError):
            try: await ws.close(1011,'Camera connection failed')
            except (RuntimeError,WebSocketDisconnect): pass

    return router
