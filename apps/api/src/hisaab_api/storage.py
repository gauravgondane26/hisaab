"""S3-compatible object storage (RustFS locally, any S3 bucket in the cloud)."""

from functools import lru_cache

import boto3
from botocore import exceptions as boto_errors
from botocore.config import Config

from hisaab_api.settings import get_settings

# Storage errors worth trying again later: no connection or a timeout, still failing after
# boto3's own retries.
TRANSIENT_ERRORS = (boto_errors.ConnectionError, boto_errors.HTTPClientError)


class ObjectStore:
    def __init__(self, endpoint: str, bucket: str, access_key: str, secret_key: str) -> None:
        self.bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
            config=Config(s3={"addressing_style": "path"}),
        )
        self.missing = self._s3.exceptions.NoSuchKey  # raised by get() for an absent key

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        return self._s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()


@lru_cache
def get_store() -> ObjectStore:
    s = get_settings()
    return ObjectStore(s.s3_endpoint, s.s3_bucket, s.s3_access_key, s.s3_secret_key)
