"""MinIO object storage.

Three buckets, and the split is the governance boundary:
  pfg-quarantine  everything lands here, nothing may be queried from here
  pfg-governed    promoted only after classification succeeds
  pfg-derived     parquet extracts, read by DuckDB
"""
from __future__ import annotations

import io
import time
from typing import Any

from minio import Minio
from minio.error import S3Error

from . import config

_CLIENT: Minio | None = None
BUCKETS = [config.BUCKET_QUARANTINE, config.BUCKET_GOVERNED, config.BUCKET_DERIVED]


def client() -> Minio:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = Minio(
            config.MINIO_ENDPOINT,
            access_key=config.MINIO_ACCESS_KEY,
            secret_key=config.MINIO_SECRET_KEY,
            secure=config.MINIO_SECURE,
        )
    return _CLIENT


def wait_ready(timeout: int = 90) -> bool:
    """MinIO starts alongside the app in the same container, so wait for it."""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            client().list_buckets()
            return True
        except Exception as exc:          # noqa: BLE001
            last = exc
            time.sleep(1.5)
    raise RuntimeError(f"MinIO not ready after {timeout}s: {last}")


def ensure_buckets() -> None:
    c = client()
    for b in BUCKETS:
        if not c.bucket_exists(b):
            c.make_bucket(b)


def put_bytes(bucket: str, key: str, data: bytes, content_type: str) -> None:
    client().put_object(bucket, key, io.BytesIO(data), length=len(data),
                        content_type=content_type or "application/octet-stream")


def put_file(bucket: str, key: str, path: str, content_type: str) -> None:
    client().fput_object(bucket, key, path,
                         content_type=content_type or "application/octet-stream")


def get_bytes(bucket: str, key: str) -> bytes:
    resp = client().get_object(bucket, key)
    try:
        return resp.read()
    finally:
        resp.close()
        resp.release_conn()


def fget(bucket: str, key: str, dest: str) -> str:
    client().fget_object(bucket, key, dest)
    return dest


def move(src_bucket: str, dst_bucket: str, key: str) -> None:
    """Promote an object from quarantine to governed, then remove the original."""
    from minio.commonconfig import CopySource
    c = client()
    c.copy_object(dst_bucket, key, CopySource(src_bucket, key))
    c.remove_object(src_bucket, key)


def exists(bucket: str, key: str) -> bool:
    """Used by the ledger reconciler to decide whether a pending object intent
    actually landed before the process died."""
    try:
        client().stat_object(bucket, key)
        return True
    except S3Error:
        return False


def remove(bucket: str, key: str) -> bool:
    try:
        client().remove_object(bucket, key)
        return True
    except S3Error:
        return False


def stat(bucket: str, key: str) -> dict[str, Any]:
    try:
        st = client().stat_object(bucket, key)
        return {"size": st.size, "etag": st.etag,
                "last_modified": st.last_modified.isoformat() if st.last_modified else None}
    except S3Error:
        return {}
