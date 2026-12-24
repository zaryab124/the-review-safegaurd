"""Tenant-isolated evidence blob storage: Private S3-compatible object storage + local dev backend."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.core.config import Settings


class TenantEvidenceStorage(Protocol):
    def save_bytes(
        self,
        *,
        tenant_id: UUID,
        review_id: UUID,
        sanitized_filename: str,
        data: bytes,
    ) -> str: ...

    def read_bytes(self, *, tenant_id: UUID, storage_uri: str) -> bytes: ...

    def delete_blob(self, *, tenant_id: UUID, storage_uri: str) -> None: ...


class LocalTenantEvidenceStorage:
    """Stores validated evidence files under strict `<root>/<tenant_id>/<review_id>/` isolation."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, relative_uri: str) -> Path:
        candidate = (self._root / relative_uri).resolve()
        if not candidate.is_relative_to(self._root):
            raise ValueError("Refused unsafe storage path outside evidence root.")
        return candidate

    def save_bytes(
        self,
        *,
        tenant_id: UUID,
        review_id: UUID,
        sanitized_filename: str,
        data: bytes,
    ) -> str:
        rel_dir = Path(str(tenant_id)) / str(review_id)
        unique_name = f"{uuid4().hex}_{sanitized_filename}"
        rel_path = (rel_dir / unique_name).as_posix()
        abs_path = self._safe_resolve(rel_path)
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_bytes(data)
        return rel_path

    def read_bytes(self, *, tenant_id: UUID, storage_uri: str) -> bytes:
        # Enforce tenant prefix ownership in addition to DB RLS
        prefix = f"{tenant_id}/"
        if not storage_uri.startswith(prefix):
            raise PermissionError("Storage URI does not belong to the active tenant.")
        abs_path = self._safe_resolve(storage_uri)
        if not abs_path.is_file():
            raise FileNotFoundError(f"Evidence file not found at '{storage_uri}'.")
        return abs_path.read_bytes()

    def delete_blob(self, *, tenant_id: UUID, storage_uri: str) -> None:
        prefix = f"{tenant_id}/"
        if not storage_uri.startswith(prefix):
            raise PermissionError("Storage URI does not belong to the active tenant.")
        abs_path = self._safe_resolve(storage_uri)
        if abs_path.is_file():
            abs_path.unlink()


class S3CompatibleTenantEvidenceStorage:
    """Private S3-compatible object storage (AWS S3, Cloudflare R2, DigitalOcean Spaces, MinIO).

    Enforces:
    - Strict key prefix isolation (`<tenant_id>/<review_id>/<uuid>_<filename>`)
    - Path traversal rejection (`..`, leading `/`, null bytes)
    - Private object storage with AES256 server-side encryption (no public ACLs)
    """

    def __init__(
        self,
        *,
        bucket_name: str,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        s3_client: Any | None = None,
    ) -> None:
        if not bucket_name:
            raise ValueError("S3_BUCKET_NAME is required for S3 evidence storage.")
        self._bucket = bucket_name
        self._region = region
        self._endpoint_url = endpoint_url or None
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key
        self._client = s3_client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import boto3  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required when EVIDENCE_STORAGE_BACKEND=s3. Install boto3 in production."
            ) from exc
        self._client = boto3.client(
            "s3",
            region_name=self._region,
            endpoint_url=self._endpoint_url,
            aws_access_key_id=self._access_key_id,
            aws_secret_access_key=self._secret_access_key,
        )
        return self._client

    @staticmethod
    def _validate_tenant_key(tenant_id: UUID, key: str) -> str:
        if ".." in key or key.startswith("/") or "\x00" in key:
            raise ValueError("Unsafe S3 object key rejected.")
        expected_prefix = f"{tenant_id}/"
        if not key.startswith(expected_prefix):
            raise PermissionError("S3 storage key does not belong to the active tenant.")
        return key

    def save_bytes(
        self,
        *,
        tenant_id: UUID,
        review_id: UUID,
        sanitized_filename: str,
        data: bytes,
    ) -> str:
        clean_name = Path(sanitized_filename).name
        key = self._validate_tenant_key(
            tenant_id, f"{tenant_id}/{review_id}/{uuid4().hex}_{clean_name}"
        )
        self._get_client().put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ServerSideEncryption="AES256",
            ACL="private",
        )
        return key

    def read_bytes(self, *, tenant_id: UUID, storage_uri: str) -> bytes:
        key = self._validate_tenant_key(tenant_id, storage_uri)
        obj = self._get_client().get_object(Bucket=self._bucket, Key=key)
        return obj["Body"].read()

    def delete_blob(self, *, tenant_id: UUID, storage_uri: str) -> None:
        key = self._validate_tenant_key(tenant_id, storage_uri)
        self._get_client().delete_object(Bucket=self._bucket, Key=key)


_storage_override: TenantEvidenceStorage | None = None


def set_evidence_storage_override(storage: TenantEvidenceStorage | None) -> None:
    global _storage_override
    _storage_override = storage


def get_evidence_storage(settings: Settings) -> TenantEvidenceStorage:
    if _storage_override is not None:
        return _storage_override
    if settings.evidence_storage_backend == "s3":
        return S3CompatibleTenantEvidenceStorage(
            bucket_name=settings.s3_bucket_name,
            region=settings.s3_region,
            endpoint_url=settings.s3_endpoint_url or None,
            access_key_id=settings.s3_access_key_id,
            secret_access_key=settings.s3_secret_access_key,
        )
    return LocalTenantEvidenceStorage(settings.evidence_storage_dir)
