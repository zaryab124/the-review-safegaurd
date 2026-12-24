"""CSV review importer for development mode & offline onboarding.

Clearly tags every parsed record with `data_origin = DataOrigin.CSV_IMPORT` so
imported CSV data is never confused with live Google Business Profile API data.
Uses deterministic stable external IDs when `google_review_id` is omitted so
re-importing the same CSV does not create duplicate review records.
"""
from __future__ import annotations

import csv
import hashlib
import io
from datetime import UTC, datetime

from pydantic import BaseModel

from .gbp_contracts import DataOrigin, GbpOwnerReply, GbpReview


class CsvImportParseResult(BaseModel):
    reviews: list[GbpReview]
    skipped_rows: int
    errors: list[str]
    data_origin: DataOrigin = DataOrigin.CSV_IMPORT


def _parse_date(raw: str | None) -> datetime:
    if not raw or not raw.strip():
        return datetime.now(UTC)
    text = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        dt = datetime.strptime(text[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_reviews_csv(
    csv_text: str,
    *,
    google_location_id: str,
) -> CsvImportParseResult:
    """Parse UTF-8 CSV text into deduplication-safe `GbpReview` items."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    reviews: list[GbpReview] = []
    errors: list[str] = []
    skipped = 0

    if not reader.fieldnames:
        return CsvImportParseResult(
            reviews=[],
            skipped_rows=0,
            errors=["CSV header row is missing."],
        )

    for row_num, row in enumerate(reader, start=2):
        normalized = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        rating_raw = normalized.get("star_rating") or normalized.get("rating") or ""
        try:
            rating = int(float(rating_raw))
            if not (1 <= rating <= 5):
                raise ValueError("Rating outside 1..5")
        except ValueError:
            skipped += 1
            errors.append(f"Row {row_num}: invalid rating '{rating_raw}'.")
            continue

        reviewer_name = (
            normalized.get("reviewer_display_name")
            or normalized.get("reviewer")
            or normalized.get("author")
            or None
        )
        comment = normalized.get("comment") or normalized.get("body") or normalized.get("review") or ""
        created_at = _parse_date(normalized.get("created_at") or normalized.get("date"))
        updated_at = _parse_date(normalized.get("updated_at") or normalized.get("created_at") or normalized.get("date"))

        ext_id = normalized.get("google_review_id") or normalized.get("external_review_id")
        if not ext_id:
            fingerprint = f"{google_location_id}|{reviewer_name or ''}|{rating}|{created_at.date().isoformat()}|{comment}"
            ext_id = f"csv-{hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:20]}"

        reply_comment = normalized.get("owner_reply") or normalized.get("reply_comment") or ""
        owner_reply: GbpOwnerReply | None = None
        if reply_comment:
            owner_reply = GbpOwnerReply(
                comment=reply_comment,
                updated_at=_parse_date(normalized.get("owner_reply_updated_at")),
                moderation_status=normalized.get("reply_moderation_status") or "APPROVED",
            )

        reviews.append(
            GbpReview(
                google_review_id=ext_id,
                google_location_id=google_location_id,
                resource_name=f"locations/{google_location_id}/reviews/{ext_id}",
                reviewer_display_name=reviewer_name,
                star_rating=rating,
                comment=comment,
                created_at=created_at,
                updated_at=updated_at,
                owner_reply=owner_reply,
                data_origin=DataOrigin.CSV_IMPORT,
            )
        )

    return CsvImportParseResult(
        reviews=reviews,
        skipped_rows=skipped,
        errors=errors,
    )
