import asyncio
import httpx
import pytest
from motion_api.transport import (read_limited, lines_limited, ResponseTooLarge,
                                  UpstreamStream, relay_pair)


class Pieces(httpx.AsyncByteStream):
    def __init__(self, parts):
        self.parts = parts
        self.closed = False
    async def __aiter__(self):
        for chunk in self.parts:
            yield chunk
    async def aclose(self):
        self.closed = True


def test_limited_read_and_fragmented_lines():
    async def run():
        r = httpx.Response(200, stream=Pieces([b'a', b'bc']))
        assert await read_limited(r, 3) == b'abc'
        r = httpx.Response(200, stream=Pieces([b'a', b'bc']))
        with pytest.raises(ResponseTooLarge):
            await read_limited(r, 2)
        await r.aclose()
        r = httpx.Response(200, stream=Pieces([b'a\r', b'\nb\n', b'c']))
        assert [s async for s in lines_limited(r, 3)] == ['a', 'b', 'c']
        r = httpx.Response(200, stream=Pieces([b'aa', b'bb']))
        with pytest.raises(ResponseTooLarge):
            [s async for s in lines_limited(r, 3)]
        await r.aclose()
    asyncio.run(run())


def test_upstream_closed_when_asgi_send_fails_before_first_byte():
    async def run():
        pieces = Pieces([b'abc'])
        r = httpx.Response(200, stream=pieces)
        response = UpstreamStream(r, r.aiter_bytes())
        async def receive():
            await asyncio.sleep(100)
        async def send(message):
            raise OSError('disconnected')
        with pytest.raises(Exception):
            await response({'type':'http', 'asgi':{'spec_version':'2.4'}}, receive, send)
        assert pieces.closed
    asyncio.run(run())


def test_duplex_cancels_peer_and_waits_for_cleanup():
    async def run():
        started = asyncio.Event()
        cleaned = asyncio.Event()
        async def upload():
            await started.wait()
        async def download():
            try:
                started.set()
                await asyncio.sleep(100)
            finally:
                cleaned.set()
        await relay_pair(upload, download)
        assert cleaned.is_set()
    asyncio.run(run())


@pytest.mark.parametrize('limit', [2, 3])
def test_buffered_response_closed_on_success_and_size_error(limit):
    from motion_api.transport import read_and_close
    async def run():
        pieces=Pieces([b'a',b'bc'])
        response=httpx.Response(200,stream=pieces)
        if limit==2:
            with pytest.raises(ResponseTooLarge):
                await read_and_close(response,limit)
        else:
            assert await read_and_close(response,limit)==b'abc'
        assert pieces.closed
    asyncio.run(run())
