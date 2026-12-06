"""Optional access controls for a hosted, invite-only workspace."""

import hashlib
import json
import re
from collections.abc import Mapping
from time import time
from urllib.parse import urlsplit

from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

READ_LIMIT = 180
WRITE_LIMIT = 8
GLOBAL_WRITE_LIMIT = 32


def access_config(settings):
    if not settings.cloud_mode:
        return {}, []
    try:
        credentials = json.loads(settings.invite_hashes)
    except ValueError as exc:
        raise RuntimeError("Set CS_INVITE_HASHES to a JSON object of credential digests and owner IDs.") from exc
    if not isinstance(credentials, Mapping) or not credentials or not all(
        re.fullmatch(r"[0-9a-f]{64}", digest)
        and isinstance(owner, str)
        and re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", owner)
        for digest, owner in credentials.items()
    ):
        raise RuntimeError("Cloud mode requires valid invite digests and owner IDs.")
    origins = [part.strip() for part in settings.web_origins.split(",") if part.strip()]
    for origin in origins:
        parsed = urlsplit(origin)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or origin != f"https://{parsed.netloc}":
            raise RuntimeError("Cloud origins must be exact HTTPS origins without paths.")
    if not origins or not 60 <= settings.retention_seconds <= 86400:
        raise RuntimeError("Configure HTTPS origins and a cloud retention period of 60 to 86400 seconds.")
    return credentials, origins


class InviteAccess:
    def __init__(self, app, redis, credentials):
        self.app = app
        self.redis = redis
        self.credentials = credentials

    def allowed(self, owner, write):
        bucket = int(time()) // 60
        keys = [(f"cs:rate:{owner}:read:{bucket}", READ_LIMIT)]
        if write:
            keys.append((f"cs:rate:{owner}:write:{bucket}", WRITE_LIMIT))
        if not self.within_limits(keys):
            return False
        return not write or self.within_limits([(f"cs:rate:global:write:{bucket}", GLOBAL_WRITE_LIMIT)])

    def within_limits(self, keys):
        with self.redis.pipeline() as tx:
            for key, _ in keys:
                tx.incr(key)
                tx.expire(key, 120, nx=True)
            values = tx.execute()
        return all(values[index * 2] <= limit for index, (_, limit) in enumerate(keys))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/api/health/live":
            await self.app(scope, receive, send)
            return
        authorization = Headers(scope=scope).get("authorization", "")
        scheme, _, token = authorization.partition(" ")
        owner = None
        if scheme.lower() == "bearer" and 32 <= len(token) <= 256:
            owner = self.credentials.get(hashlib.sha256(token.encode()).hexdigest())
        if not owner:
            response = JSONResponse({"detail": "An invited workspace key is required."}, 401,
                                    headers={"WWW-Authenticate": "Bearer"})
        else:
            try:
                allowed = await run_in_threadpool(self.allowed, owner, scope["method"] == "POST")
            except RedisError:
                response = JSONResponse({"detail": "Access checks are temporarily unavailable."}, 503)
            else:
                if allowed:
                    scope.setdefault("state", {})["owner"] = owner
                    async def private_send(message):
                        if message["type"] == "http.response.start":
                            headers = message.setdefault("headers", [])
                            headers[:] = [(name, value) for name, value in headers if name.lower() != b"cache-control"]
                            headers.append((b"cache-control", b"private, no-store"))
                        await send(message)
                    await self.app(scope, receive, private_send)
                    return
                response = JSONResponse({"detail": "Request limit reached. Try again shortly."}, 429,
                                        headers={"Retry-After": "60"})
        await response(scope, receive, send)
