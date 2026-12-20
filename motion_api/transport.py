"""Shared bounded upstream transport and deterministic stream cleanup."""
import asyncio

from anyio import CancelScope
from fastapi.responses import StreamingResponse

# Long generation requests (up to one hour) may return a full motion spec.
# Leave room for that existing contract, but do not accept unlimited responses.
MAX_RESPONSE = 128 * 1024**2
MAX_CONTROL_RESPONSE = 1024**2


class ResponseTooLarge(ValueError):
    pass


async def read_limited(response, limit=MAX_RESPONSE):
    data = bytearray()
    async for chunk in response.aiter_bytes():
        if len(data) + len(chunk) > limit:
            raise ResponseTooLarge('Upstream response too large')
        data.extend(chunk)
    return bytes(data)


async def lines_limited(response, limit=MAX_RESPONSE):
    """NDJSON/SSE lines with an explicit byte bound, including split CRLF."""
    pending = bytearray()
    async for chunk in response.aiter_bytes():
        for i, part in enumerate(chunk.split(b'\n')):
            if i:
                yield pending.rstrip(b'\r').decode('utf-8')
                pending.clear()
            if len(pending) + len(part) > limit:
                raise ResponseTooLarge('Upstream stream line too large')
            pending.extend(part)
    if pending:
        yield pending.rstrip(b'\r').decode('utf-8')


async def close_response(response):
    # Starlette may cancel the streaming task when a client disconnects.
    with CancelScope(shield=True):
        await response.aclose()


async def read_and_close(response, limit=MAX_RESPONSE):
    try:
        return await read_limited(response, limit)
    finally:
        await close_response(response)


class UpstreamStream(StreamingResponse):
    def __init__(self, upstream, content, **kwargs):
        super().__init__(content, **kwargs)
        self.upstream = upstream

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Also cover disconnect before first iteration or during downstream send.
            with CancelScope(shield=True):
                try:
                    close = getattr(self.body_iterator, 'aclose', None)
                    if close is not None:
                        await close()
                finally:
                    await self.upstream.aclose()


async def relay_pair(upload, download):
    """Stop the other half of a duplex relay as soon as either half ends."""
    tasks = [asyncio.create_task(upload()), asyncio.create_task(download())]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)
