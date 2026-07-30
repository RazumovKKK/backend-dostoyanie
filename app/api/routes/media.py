"""
Public serving of uploaded files from object storage (MinIO).

Unlike homework (which is private and served through the access-checking
endpoint in gradebook), these are public images - news images and footer
photos. MinIO is not exposed publicly, so files are streamed through the API.
Access is restricted to "public" key prefixes only, so private homework
materials/submissions never leak through here.
"""
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

from app.core.config import settings
from app.services import storage_service

router = APIRouter()

PUBLIC_PREFIXES = ("news/", "footer/", "curriculum/")

@router.get("/media/{key:path}")
async def get_public_media(key: str):
    if not key.startswith(PUBLIC_PREFIXES):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл не найден")
    try:
        chunks, content_type, _length = await storage_service.stream_object(
            key, bucket=settings.S3_PUBLIC_BUCKET,
        )
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл не найден")
    headers = {
        "Cache-Control": "public, max-age=2592000",
        "Content-Disposition": "inline",
    }
    return StreamingResponse(
        chunks,
        media_type=content_type or "application/octet-stream",
        headers=headers,
    )
