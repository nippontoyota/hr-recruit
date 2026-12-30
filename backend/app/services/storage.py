"""Supabase Storage REST client (service role)."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi import HTTPException, status

from app.core.config import settings

_client: httpx.Client | None = None
_signed_url_cache: dict[str, tuple[str, float]] = {}


def _get_client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=12.0)
    return _client


def _request_with_retry(method: str, url: str, **kwargs) -> httpx.Response:
    """Execute a Storage HTTP call with 1 fast retry on transient network drops."""
    last_exc: httpx.HTTPError | None = None
    for attempt in range(2):
        try:
            response = _get_client().request(method, url, **kwargs)
            if response.status_code >= 500 and attempt == 0:
                time.sleep(0.25)
                continue
            return response
        except httpx.TransportError as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.25)
                continue
            raise
    assert last_exc is not None
    raise last_exc


def _require_storage_config() -> tuple[str, str, str]:
    base = settings.supabase_url.rstrip("/")
    key = settings.supabase_service_role_key
    bucket = settings.supabase_storage_bucket
    if not base or not key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase Storage is not configured.",
        )
    return base, key, bucket


def _headers(key: str, *, content_type: str | None = None) -> dict[str, str]:
    headers = {
        "apikey": key,
    }
    # Supabase new secret keys (sb_secret_...) are opaque API tokens and must
    # NOT be sent in Authorization: Bearer, which Kong tries to parse as a JWT.
    # Legacy service_role keys (starting with 'ey') are JWTs and can be sent as Bearer.
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _storage_failure(action: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Storage {action} failed.",
    )


def upload_object(path: str, data: bytes, content_type: str, *, upsert: bool = True) -> None:
    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/{bucket}/{path}"
    headers = _headers(key, content_type=content_type)
    if upsert:
        headers["x-upsert"] = "true"
    try:
        response = _request_with_retry("POST", url, content=data, headers=headers)
    except httpx.HTTPError as exc:
        raise _storage_failure("upload") from exc
    if response.status_code >= 400:
        raise _storage_failure("upload")


def create_signed_upload_url(path: str) -> dict[str, str]:
    """Create a short-lived Supabase signed upload URL for browser uploads."""
    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/upload/sign/{bucket}/{path}"
    try:
        response = _request_with_retry("POST", url, json={}, headers=_headers(key))
    except httpx.HTTPError as exc:
        raise _storage_failure("sign upload") from exc
    if response.status_code >= 400:
        raise _storage_failure("sign upload")
    payload = response.json()
    relative_url = payload.get("url")
    if not relative_url:
        raise _storage_failure("sign upload")
    raw_url = str(relative_url)
    if raw_url.startswith("http://") or raw_url.startswith("https://"):
        signed_url = raw_url
    elif raw_url.startswith("/storage/v1/"):
        signed_url = f"{base}{raw_url}"
    else:
        # Supabase returns `/object/upload/sign/...` from this REST endpoint,
        # while the public URL includes the `/storage/v1` prefix.
        signed_url = f"{base}/storage/v1{raw_url if raw_url.startswith('/') else '/' + raw_url}"
    token = parse_qs(urlparse(signed_url).query).get("token", [""])[0]
    if not token:
        raise _storage_failure("sign upload")
    return {"signed_url": signed_url, "token": token}


def object_exists(path: str) -> bool:
    """Verify that a browser upload reached Storage before recording it."""
    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/{bucket}/{path}"
    try:
        response = _request_with_retry("HEAD", url, headers=_headers(key))
    except httpx.HTTPError as exc:
        raise _storage_failure("verify upload") from exc
    if response.status_code == 404:
        return False
    if response.status_code >= 400:
        raise _storage_failure("verify upload")
    return True


def delete_object(path: str) -> None:
    """Best-effort delete; ignores failures."""
    delete_objects([path])


def delete_objects(paths: list[str]) -> None:
    """Best-effort bulk delete; ignores failures."""
    if not paths:
        return
    try:
        base, key, bucket = _require_storage_config()
    except HTTPException:
        return
    url = f"{base}/storage/v1/object/{bucket}"
    try:
        _get_client().request(
            "DELETE",
            url,
            headers=_headers(key, content_type="application/json"),
            json={"prefixes": paths},
        )
    except httpx.HTTPError:
        return


def list_objects(prefix: str = "") -> list[str]:
    """List every object below a prefix using the Storage API."""
    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/list/{bucket}"
    paths: list[str] = []
    offset = 0
    limit = 1000

    while True:
        try:
            response = _get_client().post(
                url,
                headers=_headers(key, content_type="application/json"),
                json={
                    "prefix": prefix,
                    "limit": limit,
                    "offset": offset,
                    "sortBy": {"column": "name", "order": "asc"},
                },
            )
        except httpx.HTTPError as exc:
            raise _storage_failure("list") from exc
        if response.status_code >= 400:
            raise _storage_failure("list")

        try:
            entries = response.json()
        except ValueError as exc:
            raise _storage_failure("list") from exc
        if not isinstance(entries, list):
            raise _storage_failure("list")

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            # The list endpoint returns folders as entries without an id. Walk
            # those folders recursively; files have an id and can be deleted.
            if entry.get("id") is None:
                child_prefix = f"{prefix.rstrip('/')}/{name}/" if prefix else f"{name}/"
                paths.extend(list_objects(child_prefix))
            else:
                paths.append(f"{prefix.rstrip('/')}/{name}" if prefix else name)

        if len(entries) < limit:
            break
        offset += limit

    return paths


def delete_objects_strict(paths: list[str]) -> None:
    """Delete objects and raise if Supabase does not confirm every request."""
    unique_paths = list(dict.fromkeys(path.strip("/") for path in paths if path and path.strip("/")))
    if not unique_paths:
        return

    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/{bucket}"
    # Supabase Storage accepts at most 1000 paths per remove call.
    for start in range(0, len(unique_paths), 1000):
        chunk = unique_paths[start : start + 1000]
        try:
            response = _get_client().request(
                "DELETE",
                url,
                headers=_headers(key, content_type="application/json"),
                json={"prefixes": chunk},
            )
        except httpx.HTTPError as exc:
            raise _storage_failure("delete") from exc
        if response.status_code >= 400:
            raise _storage_failure("delete")


def download_object(path: str) -> tuple[bytes, str | None]:
    """Fetch object bytes via service role (avoids signed-URL round trip)."""
    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/{bucket}/{path}"
    try:
        response = _request_with_retry("GET", url, headers=_headers(key))
    except httpx.HTTPError as exc:
        raise _storage_failure("download") from exc
    if response.status_code >= 400:
        raise _storage_failure("download")
    return response.content, response.headers.get("content-type")


def create_signed_url(path: str, expires_in: int | None = None) -> str:
    expires = expires_in if expires_in is not None else settings.resume_signed_url_expires_seconds
    cached = _signed_url_cache.get(path)
    if cached:
        signed, until = cached
        if until > time.monotonic() + 30:
            return signed

    base, key, bucket = _require_storage_config()
    url = f"{base}/storage/v1/object/sign/{bucket}/{path}"
    try:
        response = _get_client().post(
            url,
            headers=_headers(key, content_type="application/json"),
            json={"expiresIn": expires},
        )
    except httpx.HTTPError as exc:
        raise _storage_failure("sign") from exc
    if response.status_code >= 400:
        raise _storage_failure("sign")
    payload = response.json()
    signed = payload.get("signedURL") or payload.get("signedUrl")
    if not signed:
        raise _storage_failure("sign")
    if not signed.startswith("http"):
        if signed.startswith("/storage/v1/"):
            signed = f"{base}{signed}"
        else:
            signed = f"{base}/storage/v1{signed if signed.startswith('/') else '/' + signed}"
    _signed_url_cache[path] = (signed, time.monotonic() + max(expires - 60, 60))
    return signed
