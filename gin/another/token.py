import json
import jwt
import asyncio
import aiofiles
from datetime import datetime, timedelta, timezone
from typing import Any


class BaseTokenOperation:
    """Shared logic for token operations (sync + async)."""

    def __init__(self, json_file_path: str):
        self.json = None
        with open(json_file_path, "r") as f:
            self.json = json.loads(f.read())

        if 'key' not in self.json:
            raise ValueError("JSON config must contain a 'key' field")

        self.secret_key: str = self.json['key']
        self.algorithm: str = self.json.get('algorithm', 'HS256')
        self.default_expires: int = self.json.get('expires_in', 3600)  # seconds

    def _build_payload(self, payload: dict, expires_in: int | None = None) -> dict:
        now = datetime.now(tz=timezone.utc)
        exp_delta = timedelta(seconds=expires_in or self.default_expires)

        claims = dict(payload)
        claims.setdefault("iat", int(now.timestamp()))
        claims.setdefault("exp", int((now + exp_delta).timestamp()))
        return claims

    def _create_token(self, payload: dict, expires_in: int | None = None) -> str:
        claims = self._build_payload(payload, expires_in)
        return jwt.encode(claims, self.secret_key, algorithm=self.algorithm)

    def _decode_token(self, token: str) -> dict:
        return jwt.decode(token, self.secret_key, algorithms=[self.algorithm])

    def _verify_token(self, token: str) -> bool:
        try:
            self._decode_token(token)
            return True
        except jwt.PyJWTError:
            return False


class SyncTokenOperation(BaseTokenOperation):
    """Synchronous token operations using PyJWT."""

    def jwt_token_create(self, payload: dict, expires_in: int | None = None) -> str:
        """Create a signed JWT token from the given payload."""
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dict")
        return self._create_token(payload, expires_in)

    def jwt_token_decode(self, token: str) -> dict:
        """Decode and validate a JWT token. Raises jwt.PyJWTError on failure."""
        return self._decode_token(token)

    def jwt_token_verify(self, token: str) -> bool:
        """Return True if the token is valid, False otherwise."""
        return self._verify_token(token)

    def jwt_token_refresh(self, token: str, expires_in: int | None = None) -> str:
        """Issue a fresh token based on a valid existing one (drops old iat/exp)."""
        claims = self._decode_token(token)
        claims.pop("iat", None)
        claims.pop("exp", None)
        return self._create_token(claims, expires_in)


class AsyncTokenOperation(BaseTokenOperation):
    """Asynchronous token operations. Uses to_thread for CPU work and aiofiles for IO."""

    @classmethod
    async def create(cls, json_file_path: str) -> "AsyncTokenOperation":
        """Async constructor — loads config without blocking the event loop."""
        self = cls.__new__(cls)
        self.json = None
        async with aiofiles.open(json_file_path, "r") as f:
            content = await f.read()
        self.json = json.loads(content)

        if 'key' not in self.json:
            raise ValueError("JSON config must contain a 'key' field")

        self.secret_key: str = self.json['key']
        self.algorithm: str = self.json.get('algorithm', 'HS256')
        self.default_expires: int = self.json.get('expires_in', 3600)
        return self

    async def jwt_token_create(self, payload: dict, expires_in: int | None = None) -> str:
        """Create a signed JWT token asynchronously."""
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dict")
        return await asyncio.to_thread(self._create_token, payload, expires_in)

    async def jwt_token_decode(self, token: str) -> dict:
        """Decode and validate a JWT token asynchronously."""
        return await asyncio.to_thread(self._decode_token, token)

    async def jwt_token_verify(self, token: str) -> bool:
        """Return True if the token is valid, False otherwise."""
        return await asyncio.to_thread(self._verify_token, token)

    async def jwt_token_refresh(self, token: str, expires_in: int | None = None) -> str:
        """Issue a fresh token asynchronously based on a valid existing one."""
        claims = await self.jwt_token_decode(token)
        claims.pop("iat", None)
        claims.pop("exp", None)
        return await self.jwt_token_create(claims, expires_in)