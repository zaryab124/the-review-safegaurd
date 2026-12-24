"""Evidence upload validation: file types, magic bytes, sizes, and malware risk scanning."""
from __future__ import annotations

import hashlib
import io
import re
import zipfile

from .contracts import FileValidationResult, MalwareScanVerdict

DEFAULT_MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

# Strictly allowlisted MIME types -> permitted lowercase extensions
ALLOWED_MIME_EXTENSIONS: dict[str, frozenset[str]] = {
    "image/png": frozenset({".png"}),
    "image/jpeg": frozenset({".jpg", ".jpeg"}),
    "image/webp": frozenset({".webp"}),
    "application/pdf": frozenset({".pdf"}),
    "text/plain": frozenset({".txt"}),
    "text/csv": frozenset({".csv"}),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": frozenset(
        {".docx"}
    ),
}

SCREENSHOT_MIME_TYPES: frozenset[str] = frozenset(
    {"image/png", "image/jpeg", "image/webp"}
)

DANGEROUS_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".exe", ".dll", ".bat", ".cmd", ".ps1", ".sh", ".vbs", ".js", ".mjs",
        ".jar", ".msi", ".com", ".scr", ".pif", ".php", ".py", ".rb", ".pl",
        ".html", ".htm", ".svg", ".hta", ".docm", ".xlsm", ".pptm",
    }
)

# Standard EICAR antivirus test pattern (safely assembled so scanners don't flag source code)
_EICAR_PREFIX = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}"
_EICAR_SUFFIX = b"$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
_EICAR_SIGNATURE = _EICAR_PREFIX + _EICAR_SUFFIX

_PDF_ACTIVE_TOKENS: tuple[bytes, ...] = (
    b"/javascript",
    b"/js ",
    b"/js\n",
    b"/js(",
    b"/launch",
    b"/openaction",
    b"/aa ",
    b"/embeddedfile",
    b"/richmedia",
)

_SCRIPT_SIGNATURES: tuple[bytes, ...] = (
    b"<script",
    b"javascript:",
    b"onerror=",
    b"onload=",
    b"<?php",
    b"powershell ",
    b"cmd.exe",
)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-]")


def sanitize_filename(raw_name: str) -> tuple[str, list[str]]:
    findings: list[str] = []
    if not raw_name or "\x00" in raw_name:
        findings.append("Filename is empty or contains illegal null bytes.")
        return "invalid", findings

    if "/" in raw_name or "\\" in raw_name or ".." in raw_name:
        findings.append("Filename contains path traversal characters.")
        return "invalid", findings

    cleaned = _SAFE_FILENAME_RE.sub("_", raw_name.strip())
    if not cleaned or cleaned.startswith("."):
        findings.append("Filename must not be empty or hidden.")
        return "invalid", findings

    parts = cleaned.lower().split(".")
    if len(parts) < 2:
        findings.append("Filename must include a valid file extension.")
        return cleaned, findings

    # Check for dangerous extensions anywhere in a double-extension chain (e.g. receipt.pdf.exe)
    for part in parts[1:]:
        ext = f".{part}"
        if ext in DANGEROUS_EXTENSIONS:
            findings.append(f"Blocked potentially dangerous executable or script extension '{ext}'.")
            return cleaned, findings

    return cleaned[:160], findings


def _verify_magic_bytes(content_type: str, data: bytes) -> list[str]:
    findings: list[str] = []
    if content_type == "image/png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            findings.append("File signature does not match valid PNG magic bytes.")
    elif content_type == "image/jpeg":
        if not data.startswith(b"\xff\xd8\xff"):
            findings.append("File signature does not match valid JPEG magic bytes.")
    elif content_type == "image/webp":
        if not (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
            findings.append("File signature does not match valid WEBP container headers.")
    elif content_type == "application/pdf":
        if not data.startswith(b"%PDF-"):
            findings.append("File signature does not match valid PDF header (%PDF-).")
    elif content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        if not data.startswith(b"PK\x03\x04"):
            findings.append("File signature does not match valid DOCX/OOXML archive header.")
        else:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    names = zf.namelist()
                    if not any(n.startswith("word/") for n in names):
                        findings.append("ZIP archive does not contain a valid DOCX word/ directory.")
                    if any("vbaproject.bin" in n.lower() for n in names):
                        findings.append("Blocked macro-enabled Office archive (vbaProject.bin detected).")
                    total_uncompressed = sum(info.file_size for info in zf.infolist())
                    if total_uncompressed > 50 * 1024 * 1024:
                        findings.append("DOCX archive exceeds safe uncompressed size threshold (possible zip bomb).")
            except zipfile.BadZipFile:
                findings.append("Corrupted DOCX zip container.")
    elif content_type in {"text/plain", "text/csv"}:
        if b"\x00" in data:
            findings.append("Binary null bytes found inside text/CSV document.")
        else:
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                findings.append("Text/CSV upload must be valid UTF-8 encoded text.")
    return findings


def _scan_malware_risks(content_type: str, data: bytes) -> list[str]:
    findings: list[str] = []

    # 1. Standard EICAR test signature
    if _EICAR_SIGNATURE in data:
        findings.append("Malware risk detected: EICAR test signature matched.")

    # 2. Executable binary headers (Windows PE, Linux ELF, Mach-O, shell shebang)
    if data.startswith((b"MZ", b"\x7fELF")) or data[:4] in {
        b"\xfe\xed\xfa\xce",
        b"\xce\xfa\xed\xfe",
        b"\xfe\xed\xfa\xcf",
        b"\xcf\xfa\xed\xfe",
    }:
        findings.append("Malware risk detected: executable binary header found in uploaded file.")

    if data.startswith(b"#!"):
        findings.append("Malware risk detected: executable script shebang found.")

    lowered = data.lower()

    # 3. Embedded active script / XSS polyglots in text or images
    for sig in _SCRIPT_SIGNATURES:
        if sig in lowered:
            findings.append(
                f"Malware/script risk detected: active payload marker '{sig.decode('ascii', errors='ignore')}'."
            )
            break

    # 4. Active scripting / launch actions inside PDF uploads
    if content_type == "application/pdf":
        for token in _PDF_ACTIVE_TOKENS:
            if token in lowered:
                findings.append(
                    f"Malware risk detected: PDF contains active or executable directive '{token.decode('ascii', errors='ignore').strip()}'."
                )
                break

    return findings


def validate_and_scan_evidence_file(
    *,
    filename: str,
    content_type: str,
    data: bytes,
    max_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    require_image_only: bool = False,
) -> FileValidationResult:
    """Validate filename, MIME allowlist, size, magic bytes, and scan for malware risks."""
    sha256 = hashlib.sha256(data).hexdigest()
    size = len(data)
    normalized_mime = (content_type or "").split(";")[0].strip().lower()

    sanitized, name_findings = sanitize_filename(filename)
    ext = "." + sanitized.rsplit(".", 1)[-1].lower() if "." in sanitized else ""

    findings: list[str] = list(name_findings)

    if size == 0:
        findings.append("Uploaded file is empty (0 bytes).")
    elif size > max_size_bytes:
        findings.append(
            f"Uploaded file ({size} bytes) exceeds maximum permitted size ({max_size_bytes} bytes)."
        )

    allowed_exts = ALLOWED_MIME_EXTENSIONS.get(normalized_mime)
    if allowed_exts is None:
        findings.append(
            f"Unsupported content type '{normalized_mime}'. Allowed types: "
            f"{', '.join(sorted(ALLOWED_MIME_EXTENSIONS.keys()))}."
        )
    elif require_image_only and normalized_mime not in SCREENSHOT_MIME_TYPES:
        findings.append(
            f"Screenshot uploads require an image type ({', '.join(sorted(SCREENSHOT_MIME_TYPES))})."
        )
    elif ext not in allowed_exts:
        findings.append(
            f"File extension '{ext}' does not match content type '{normalized_mime}'."
        )

    malware_findings = _scan_malware_risks(normalized_mime, data)
    findings.extend(malware_findings)

    if allowed_exts is not None and size > 0 and not malware_findings:
        findings.extend(_verify_magic_bytes(normalized_mime, data))

    if malware_findings:
        verdict = MalwareScanVerdict.QUARANTINED
    elif findings:
        verdict = MalwareScanVerdict.REJECTED
    else:
        verdict = MalwareScanVerdict.CLEAN

    return FileValidationResult(
        valid=verdict == MalwareScanVerdict.CLEAN,
        sanitized_filename=sanitized,
        detected_extension=ext,
        content_type=normalized_mime,
        file_size_bytes=size,
        sha256_checksum=sha256,
        scan_verdict=verdict,
        findings=findings,
    )
