"""
Clean up uploaded media before going to production (removes test data).

Deletes ALL uploaded files from MinIO (both buckets) and the related database
records: homework materials, submission attachments, the submissions themselves,
auto-grades for homework, news images and footer photos. Users, classes, the
schedule and regular grades are NOT touched.

Run (inside the api container, from the /app directory):
    docker compose exec api python scripts/cleanup_media.py --yes

A full reset of the database and storage (everything from scratch, recreating the
superadmin) is NOT this script but a docker command (see README):
    docker compose down -v && docker compose up -d
"""
import asyncio
import sys

import aioboto3
from botocore.config import Config as BotoConfig
from sqlalchemy import delete, update

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models.gradebook import (
    Grade, HomeworkMaterial, HomeworkSubmission, SubmissionAttachment,
)
from app.models.user import SchoolNews
from app.models.footer import FooterContent


async def empty_bucket(bucket: str) -> int:
    """Delete all objects from a MinIO bucket. Returns the number deleted."""
    session = aioboto3.Session()
    deleted = 0
    async with session.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT_URL,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name="us-east-1",
        config=BotoConfig(signature_version="s3v4"),
        use_ssl=settings.S3_USE_SSL,
    ) as s3:
        try:
            paginator = s3.get_paginator("list_objects_v2")
            async for page in paginator.paginate(Bucket=bucket):
                objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
                if objs:
                    await s3.delete_objects(Bucket=bucket, Delete={"Objects": objs})
                    deleted += len(objs)
        except Exception as exc:  # noqa: BLE001 - the bucket may not exist
            print(f"  ! bucket '{bucket}': {exc}")
    return deleted


async def main(confirm: bool) -> None:
    if not confirm:
        print("This will delete ALL uploaded files and related records. "
              "Re-run with the --yes flag if you are sure.")
        return

    # 1) MinIO - both buckets
    for bucket in {settings.S3_BUCKET, settings.S3_PUBLIC_BUCKET}:
        n = await empty_bucket(bucket)
        print(f"MinIO: deleted {n} objects from bucket '{bucket}'")

    # 2) Database - dependent records first, then the parents
    async with AsyncSessionLocal() as db:
        await db.execute(delete(Grade).where(Grade.submission_id.isnot(None)))  # auto-grades for homework
        await db.execute(delete(SubmissionAttachment))
        await db.execute(delete(HomeworkSubmission))
        await db.execute(delete(HomeworkMaterial))
        await db.execute(update(SchoolNews).values(path_to_file=None))          # news images
        await db.execute(update(FooterContent).values(photos=[]))              # footer photos
        await db.commit()
    print("DB: cleared materials, attachments, submissions, homework auto-grades, "
          "news images and footer photos.")
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main("--yes" in sys.argv))
