"""Private S3-compatible image storage."""

from io import BytesIO

import urllib3
from minio import Minio
from minio.error import S3Error

from .settings import Settings


class Images:
    def __init__(self, settings: Settings):
        self.bucket = settings.bucket
        self.client = Minio(
            settings.object_endpoint,
            access_key=settings.object_access_key or None,
            secret_key=settings.object_secret_key or None,
            secure=settings.object_secure,
            region=settings.object_region or None,
            http_client=urllib3.PoolManager(
                timeout=urllib3.Timeout(connect=2, read=8), retries=False
            ),
        )

    def ensure_bucket(self) -> None:
        if not self.client.bucket_exists(self.bucket):
            try:
                self.client.make_bucket(self.bucket)
            except S3Error as exc:
                if exc.code != "BucketAlreadyOwnedByYou":
                    raise

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(self.bucket, key, BytesIO(data), len(data), content_type=content_type)

    def open(self, key: str):
        return self.client.get_object(self.bucket, key)

    def remove_job(self, record_id: str) -> None:
        for variant in ("original", "processed.png"):
            self.client.remove_object(self.bucket, f"{record_id}/{variant}")

    def read(self, key: str) -> bytes:
        response = self.open(key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()
