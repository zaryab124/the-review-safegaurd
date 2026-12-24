"""Cryptographic utilities for password hashing, token digests, and credential encryption."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

_PASSWORD_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)


def hash_password(plain_password: str) -> str:
    """Hash a password using Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password against an Argon2id hash in constant time."""
    if not password_hash:
        return False
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a URL-safe high-entropy random token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Compute a SHA-256 hex digest for server-side token storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


class CredentialEncryptor:
    """Encrypts sensitive third-party integration credentials at rest.

    Uses Fernet authenticated encryption (AES-128-CBC + HMAC-SHA256) with a
    key derived via SHA-256 from `CREDENTIALS_ENCRYPTION_KEY`, tagged with a
    key-version prefix (`v1:<ciphertext>`) to support future key rotation.
    """

    def __init__(self, master_key: str, key_version: str = "v1") -> None:
        if not master_key:
            raise ValueError("Encryption master key must not be empty.")
        digest = hashlib.sha256(master_key.encode("utf-8")).digest()
        fernet_key = base64.urlsafe_b64encode(digest)
        self._fernet = Fernet(fernet_key)
        self._key_version = key_version

    def encrypt_dict(self, payload: dict[str, Any]) -> str:
        serialized = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        token = self._fernet.encrypt(serialized).decode("utf-8")
        return f"{self._key_version}:{token}"

    def decrypt_dict(self, ciphertext: str) -> dict[str, Any]:
        if ":" in ciphertext:
            _, token = ciphertext.split(":", 1)
        else:
            token = ciphertext
        try:
            decrypted = self._fernet.decrypt(token.encode("utf-8"))
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt integration credentials with current key.") from exc
        parsed = json.loads(decrypted.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise TypeError("Decrypted credentials payload must be a JSON object.")
        return parsed
