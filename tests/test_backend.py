import asyncio
import httpx
import pytest
from fastapi import HTTPException
from motion_api.backend import Backend


def test_backend_health_and_failure(monkeypatch):
    monkeypatch.setenv('GEN_TEST_URL', 'http://gen')
    monkeypatch.setenv('GEN_TEST_TOKEN', 'secret')
    async def run():
        def handler(req):
            assert req.headers['authorization'] == 'Bearer secret'
            if req.url.path == '/health':
                return httpx.Response(200, json={'status':'ok', 'engines':['ardy']})
            return httpx.Response(429, content=b'private')
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            backend = Backend('GEN_TEST_URL', '', 'GEN_TEST_TOKEN', client)
            assert await backend.probe() == {'status':'ok', 'models':['ardy']}
            with pytest.raises(HTTPException) as exc:
                await backend.post('/v1/motions', json={'prompt':'wave'})
            assert exc.value.status_code == 429 and 'private' not in str(exc.value.detail)
    asyncio.run(run())


def test_health_response_size(monkeypatch):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda req: httpx.Response(200, content=b'x' * (1024**2 + 1)))) as client:
            backend = Backend('GEN_TEST_URL', 'http://gen', 'GEN_TEST_TOKEN', client)
            assert await backend.probe() == {'status':'unavailable', 'models':[]}
    monkeypatch.delenv('GEN_TEST_URL', raising=False)
    asyncio.run(run())


@pytest.mark.parametrize('failure,code,detail', [(httpx.ReadTimeout,504,'timeout'),(httpx.ConnectError,503,'unavailable')])
def test_shared_request_failure_mapping(failure,code,detail):
    from motion_api.capture import CaptureBackend
    async def run():
        def handler(req):
            assert req.headers['authorization']=='Bearer key'
            raise failure('private upstream error')
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            backend=Backend('URL','http://backend','KEY',client,settings={'KEY':'key'})
            for call,label in [(backend.post('/motion'),'Backend'),(CaptureBackend(backend).request('GET','/health'),'Capture backend')]:
                with pytest.raises(HTTPException) as exc:
                    await call
                assert exc.value.status_code==code and exc.value.detail==f'{label} {detail}'
    asyncio.run(run())
