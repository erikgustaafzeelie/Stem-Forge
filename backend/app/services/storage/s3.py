from __future__ import annotations

from pathlib import Path


class S3StorageBackend:
    """S3-compatible storage backend extension point.

    Implement using boto3/aioboto3 with presigned URLs or local scratch caching
    for Celery workers when deploying multi-node object storage.
    """

    def __init__(self, bucket: str, prefix: str = "jobs", scratch_dir: Path | None = None) -> None:
        self.bucket = bucket
        self.prefix = prefix
        self.scratch_dir = (scratch_dir or Path("/tmp/stemforge-s3")).resolve()
        raise NotImplementedError(
            "S3StorageBackend is an extension point. Configure LocalStorageBackend for local/Docker deployments."
        )
