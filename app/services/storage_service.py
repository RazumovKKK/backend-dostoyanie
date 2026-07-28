"""
S3-compatible object storage (MinIO) via aioboto3.

Objects are private — nothing here is ever exposed as a public URL. Every
read goes through a permission-checked FastAPI route (see
app/api/routes/gradebook.py "files" endpoints) which calls stream_object()
after verifying the caller may see that particular material/attachment.
"""
import pathlib
import uuid
from typing import AsyncIterator, Optional

import aioboto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from app.core.config import settings

_session = aioboto3.Session()


def _client_ctx():
    return _session.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT_URL,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name="us-east-1",
        config=BotoConfig(signature_version="s3v4"),
        use_ssl=settings.S3_USE_SSL,
    )


def _bucket(bucket: Optional[str]) -> str:
    """An explicitly passed bucket, or the default (private, for homework)."""
    return bucket or settings.S3_BUCKET


def build_key(namespace: str, owner_id: int, filename: Optional[str]) -> str:
    ext = pathlib.Path(filename or "").suffix.lower()
    return f"{namespace}/{owner_id}/{uuid.uuid4().hex}{ext}"


def infer_kind(content_type: Optional[str]) -> str:
    ct = content_type or ""
    if ct.startswith("image/"):
        return "photo"
    if ct.startswith("video/"):
        return "video"
    if ct.startswith("audio/"):
        return "audio"
    if ct in (
        "application/pdf",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ):
        return "presentation"
    return "file"


async def upload_fileobj(*, key: str, fileobj, content_type: str, bucket: Optional[str] = None) -> None:
    """`fileobj` should be UploadFile.file — a spooled temp file, not bytes in memory."""
    async with _client_ctx() as s3:
        await s3.upload_fileobj(
            fileobj, _bucket(bucket), key, ExtraArgs={"ContentType": content_type},
        )


async def stream_object(key: str, bucket: Optional[str] = None) -> tuple[AsyncIterator[bytes], Optional[str], Optional[int]]:
    """
    Returns (byte chunk iterator, content_type, content_length). Raises FileNotFoundError.

    HEAD is done with its own short-lived client (existence + headers, needed
    before the caller commits to a 200 response). The actual GET/streaming
    client is opened *inside* the generator, not around it — `async with`
    closes as soon as the enclosing function returns, which happens long
    before a lazily-consumed generator is actually iterated. Doing it the
    other way silently truncates the download mid-stream (browser sees
    ERR_INCOMPLETE_CHUNKED_ENCODING) once the connection is already closed.
    """
    bkt = _bucket(bucket)
    async with _client_ctx() as s3:
        try:
            head = await s3.head_object(Bucket=bkt, Key=key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from exc
            raise
    content_type = head.get("ContentType")
    content_length = head.get("ContentLength")

    async def _iter():
        async with _client_ctx() as s3:
            obj = await s3.get_object(Bucket=bkt, Key=key)
            async for chunk in obj["Body"].iter_chunks():
                yield chunk

    return _iter(), content_type, content_length


async def delete_object(key: str, bucket: Optional[str] = None) -> None:
    async with _client_ctx() as s3:
        await s3.delete_object(Bucket=_bucket(bucket), Key=key)


async def ensure_bucket(bucket: Optional[str] = None) -> None:
    """Idempotent create-if-missing. Wrapped by the caller so a transient MinIO
    hiccup at API startup doesn't take the whole process down."""
    bkt = _bucket(bucket)
    async with _client_ctx() as s3:
        try:
            await s3.head_bucket(Bucket=bkt)
        except ClientError:
            await s3.create_bucket(Bucket=bkt)
