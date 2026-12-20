"""Resident model backend configuration and HTTP dispatch."""
import json
import os
from urllib.parse import urlsplit
import httpx
from fastapi import HTTPException
from .protocol import MODELS
from .transport import MAX_CONTROL_RESPONSE, close_response, read_limited


async def send_request(backend, method, path, *, label='Backend', **kwargs):
    if not backend.url:
        raise HTTPException(503, f'{label} disabled')
    req = backend.client.build_request(method, backend.url + path, headers=backend.headers, **kwargs)
    try:
        return await backend.client.send(req, stream=True)
    except httpx.TimeoutException as exc:
        raise HTTPException(504, f'{label} timeout') from exc
    except httpx.HTTPError as exc:
        raise HTTPException(503, f'{label} unavailable') from exc


class Backend:
    def __init__(self, env, default, token, client, *, url=None, settings=None):
        get = os.getenv if settings is None else settings.get
        self.url = (get(env, default) if url is None else url).strip().rstrip("/")
        parts = urlsplit(self.url)
        if self.url and (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username
            or parts.fragment
            or parts.query
        ):
            raise ValueError(f"Invalid {env}")
        key = get(token, "").strip()
        self.headers = {"Authorization": "Bearer " + key} if key else {}
        self.client = client

    async def probe(self):
        if not self.url:
            return {"status": "disabled", "models": []}
        try:
            async with self.client.stream(
                "GET", self.url + "/health", headers=self.headers, timeout=3
            ) as r:
                r.raise_for_status()
                info = json.loads(await read_limited(r, MAX_CONTROL_RESPONSE))
            if info.get("status") != "ok":
                raise ValueError()
            if "engines" in info:
                names = ["ardy"] if "ardy" in info["engines"] else []
            else:
                names = [m for m, k in MODELS.items() if k in info["models"]]
            return {"status": "ok" if names else "unavailable", "models": names}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return {"status": "unavailable", "models": []}

    async def post(self, path, **kwargs):
        r = await send_request(self, "POST", path, **kwargs)
        if not r.is_success:
            await close_response(r)
            if r.status_code in (400, 409, 413, 415, 422, 429, 503, 504):
                raise HTTPException(
                    r.status_code,
                    "Backend busy"
                    if r.status_code == 429
                    else "Backend rejected request or unavailable",
                )
            raise HTTPException(502, "Backend request failed")
        return r
