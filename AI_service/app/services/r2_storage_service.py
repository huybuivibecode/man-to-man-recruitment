from pathlib import PurePosixPath

import boto3

from app.config import Settings


class R2StorageService:
    """Stores private CV objects in Cloudflare R2 through the S3 API."""

    def __init__(self, settings: Settings) -> None:
        if not all((settings.r2_endpoint, settings.r2_access_key_id, settings.r2_secret_access_key)):
            raise RuntimeError("R2 credentials are incomplete")
        self.bucket = settings.r2_bucket
        self.client = boto3.client("s3", endpoint_url=settings.r2_endpoint,
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key, region_name="auto")

    def upload_cv(self, application_id: str, filename: str, content: bytes, content_type: str) -> dict[str, str]:
        safe_name = PurePosixPath(filename.replace("\\", "/")).name or "cv.bin"
        key = f"applications/{application_id}/{safe_name}"
        result = self.client.put_object(Bucket=self.bucket, Key=key, Body=content,
            ContentType=content_type or "application/octet-stream")
        return {"bucket": self.bucket, "key": key, "etag": str(result.get("ETag", "")).strip('"')}
