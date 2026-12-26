"""Bulk Location Auto-Classifier & 1-Click Batch Appeal API (`/api/v1/bulk-automation`).

Designed for non-technical business owners and agency staff who want ONE fast
automated workflow:
1. Enter a business website URL, Google Maps location link, or business name/address
   (plus load reviews via official Google Business Profile sync, official Google
   Places API when configured, CSV/Google Takeout JSON upload, or bulk pasted text).
2. Automatically classify ALL reviews in bulk into 1-Star, 2-Star, 3-Star, 4-Star,
   and 5-Star buckets with AI policy-violation detection, appeal letters, and replies.
3. Prepare, copy, export (PDF/CSV/TXT dossier), and track bulk appeals by star
   group (e.g. All 1-Star, All 2-Star, All 3-Star, or All 1-3 Star) in ONE click.

Compliance guarantees:
- Strictly tenant-isolated across every query and mutation.
- Zero unauthorized Google Maps HTML scraping or browser automation bots.
- Never fakes or simulates an official Google review deletion submission; prepares
  official policy-backed appeal dossiers and links directly to Google's official
  Review Removal Tool and Google Business Profile Bulk Support portal.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import urlparse
from uuid import UUID

import httpx
from ai_intelligence import (
    VIOLATION_CATEGORIES,
    ClassificationCategory,
    ResponseLength,
    ResponseTone,
)
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from reporting import ReportWorkflowState
from review_ingestion import GbpLocation
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.quick_check import (
    _PLAIN_ENGLISH_CATEGORY,
    OFFICIAL_GOOGLE_REMOVAL_URL,
    _build_plain_appeal_letter,
    _compute_simple_verdict,
    extract_business_name_from_google_url,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError, AuthorizationError, ResourceNotFoundError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.base import utcnow
from app.db.models import (
    Integration,
    Location,
    Report,
    Review,
    ReviewAnalysis,
    ReviewResponse,
    Tenant,
)
from app.db.session import get_db_session
from app.services import (
    gbp_sync_service,
    intelligence_service,
    reporting_service,
    response_studio_service,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/bulk-automation", tags=["Bulk Location Automation & Batch Appeals"])

OFFICIAL_GOOGLE_BULK_SUPPORT_URL = "https://support.google.com/business/gethelp"
MAX_BULK_REVIEWS_PER_IMPORT = 250

_STAR_WORD_MAP = {
    "ONE": 1,
    "TWO": 2,
    "THREE": 3,
    "FOUR": 4,
    "FIVE": 5,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
}

_STAR_PREFIX_RE = re.compile(
    r"^\s*(?:rating\s*[:=-]?\s*)?(?:\[?\s*([1-5])\s*(?:/\s*5|\s*stars?|\s*★|\s*\*)\s*\]?|(★{1,5}))"
    r"(?:\s*[-:|,–—]\s*|\s+)(.+)$",
    re.IGNORECASE,
)
_INLINE_STAR_RE = re.compile(
    r"\b([1-5])\s*(?:/\s*5|stars?|★)\b",
    re.IGNORECASE,
)


@dataclass
class ParsedBulkReview:
    rating: int
    body: str
    reviewer_name: str
    published_at: datetime
    google_review_url: str | None = None
    external_id: str | None = None
    data_origin: str = "csv_import"


def _parse_star_value(raw: Any, default: int = 1) -> int:
    if raw is None:
        return default
    if isinstance(raw, (int, float)):
        val = round(raw)
        return max(1, min(5, val))
    text = str(raw).strip().upper()
    if text in _STAR_WORD_MAP:
        return _STAR_WORD_MAP[text]
    stars_count = text.count("★")
    if 1 <= stars_count <= 5:
        return stars_count
    m = re.search(r"([1-5])", text)
    if m:
        return int(m.group(1))
    return default


def _parse_optional_datetime(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
    if isinstance(raw, str) and raw.strip():
        cleaned = raw.strip().replace("Z", "+00:00")
        for candidate in (cleaned, cleaned[:10]):
            try:
                parsed = datetime.fromisoformat(candidate)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
            except ValueError:
                continue
    return utcnow()


def _extract_domain_business_name(url: str) -> str | None:
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not host or "google." in host or "goo.gl" in host:
            return None
        host = re.sub(r"^www\.", "", host)
        label = host.split(".")[0]
        if not label:
            return None
        return re.sub(r"[-_]+", " ", label).strip().title()
    except ValueError:
        return None


def resolve_business_input(raw_input: str) -> dict[str, str | None]:
    """Safely parse a website URL, Google Maps link, or plain location name (zero scraping)."""
    cleaned = raw_input.strip()
    is_url = cleaned.lower().startswith(("http://", "https://"))
    google_maps_url: str | None = None
    website_url: str | None = None
    address_hint: str | None = None
    business_name: str | None = None

    if is_url:
        parsed = urlparse(cleaned)
        host = (parsed.hostname or "").lower()
        if "google." in host or "goo.gl" in host or "g.page" in host:
            google_maps_url = cleaned
            business_name = extract_business_name_from_google_url(cleaned) or "Google Business Location"
        else:
            website_url = cleaned
            business_name = _extract_domain_business_name(cleaned) or host
    else:
        if "," in cleaned:
            parts = [p.strip() for p in cleaned.split(",") if p.strip()]
            business_name = parts[0][:140]
            address_hint = ", ".join(parts[1:])[:250] if len(parts) > 1 else None
        else:
            business_name = cleaned[:140]

    return {
        "business_name": business_name or "My Business Location",
        "address_hint": address_hint,
        "google_maps_url": google_maps_url,
        "website_url": website_url,
    }


def parse_bulk_reviews_payload(
    *,
    csv_or_json_content: str | None = None,
    plain_text_block: str | None = None,
    default_rating: int = 1,
) -> list[ParsedBulkReview]:
    """Parse Google Takeout JSON, CSV exports, or multi-review pasted text into structured reviews."""
    results: list[ParsedBulkReview] = []
    now = utcnow()

    if csv_or_json_content and csv_or_json_content.strip():
        raw = csv_or_json_content.strip().lstrip("\ufeff")
        # 1. Google Takeout / JSON array format
        if raw.startswith(("{", "[")):
            try:
                loaded = json.loads(raw)
                items = (
                    loaded
                    if isinstance(loaded, list)
                    else loaded.get("reviews")
                    or loaded.get("items")
                    or loaded.get("data")
                    or []
                )
                if isinstance(items, list):
                    for item in items[:MAX_BULK_REVIEWS_PER_IMPORT]:
                        if not isinstance(item, dict):
                            continue
                        comment = (
                            item.get("comment")
                            or item.get("review_text")
                            or item.get("text")
                            or item.get("body")
                            or ""
                        )
                        if not isinstance(comment, str) or len(comment.strip()) < 2:
                            continue
                        reviewer_obj = item.get("reviewer")
                        reviewer_name = (
                            reviewer_obj.get("displayName")
                            if isinstance(reviewer_obj, dict)
                            else None
                        ) or item.get("reviewer_name") or item.get("author") or "Google Reviewer"
                        rating = _parse_star_value(
                            item.get("starRating")
                            or item.get("rating")
                            or item.get("stars")
                            or item.get("score"),
                            default=default_rating,
                        )
                        ext_id = item.get("reviewId") or item.get("external_review_id") or item.get("id")
                        url = item.get("review_url") or item.get("google_review_url") or item.get("url")
                        results.append(
                            ParsedBulkReview(
                                rating=rating,
                                body=comment.strip()[:10_000],
                                reviewer_name=str(reviewer_name).strip()[:120] or "Google Reviewer",
                                published_at=_parse_optional_datetime(
                                    item.get("createTime") or item.get("created_at") or item.get("date")
                                ),
                                google_review_url=str(url).strip()[:2000] if url else None,
                                external_id=str(ext_id).strip()[:200] if ext_id else None,
                                data_origin="csv_import",
                            )
                        )
                    return results
            except json.JSONDecodeError:
                pass

        # 2. CSV format
        reader = csv.DictReader(io.StringIO(raw))
        if reader.fieldnames:
            for row in reader:
                if len(results) >= MAX_BULK_REVIEWS_PER_IMPORT:
                    break
                norm = {
                    (k or "").strip().lower().replace(" ", "_"): (v or "").strip()
                    for k, v in row.items()
                }
                comment = (
                    norm.get("review_text")
                    or norm.get("comment")
                    or norm.get("review")
                    or norm.get("text")
                    or norm.get("body")
                    or norm.get("content")
                    or ""
                )
                if len(comment) < 2:
                    continue
                rating_raw = (
                    norm.get("rating")
                    or norm.get("stars")
                    or norm.get("star_rating")
                    or norm.get("score")
                )
                reviewer = (
                    norm.get("reviewer_name")
                    or norm.get("reviewer")
                    or norm.get("author")
                    or norm.get("name")
                    or "Google Reviewer"
                )
                url = (
                    norm.get("google_review_url")
                    or norm.get("review_url")
                    or norm.get("url")
                    or norm.get("link")
                    or None
                )
                ext_id = (
                    norm.get("external_review_id")
                    or norm.get("google_review_id")
                    or norm.get("review_id")
                    or norm.get("id")
                    or None
                )
                results.append(
                    ParsedBulkReview(
                        rating=_parse_star_value(rating_raw, default=default_rating),
                        body=comment[:10_000],
                        reviewer_name=reviewer[:120] or "Google Reviewer",
                        published_at=_parse_optional_datetime(
                            norm.get("published_at") or norm.get("created_at") or norm.get("date")
                        ),
                        google_review_url=url[:2000] if url and url.startswith(("http://", "https://")) else None,
                        external_id=ext_id[:200] if ext_id else None,
                        data_origin="csv_import",
                    )
                )

    # 3. Smart Multi-Review Plain Text Block parser (e.g. pasted list of 1-5 star reviews)
    if plain_text_block and plain_text_block.strip():
        text = plain_text_block.strip()
        # Split on explicit dividers (`---`) or blank lines; if single block with star-prefixed lines, split per line
        raw_blocks = re.split(r"\n\s*---+\s*\n|\n\s*\n", text)
        expanded_entries: list[str] = []
        for blk in raw_blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if len(lines) > 1 and sum(1 for ln in lines if _STAR_PREFIX_RE.match(ln)) >= 2:
                expanded_entries.extend(lines)
            elif lines:
                expanded_entries.append("\n".join(lines))

        for idx, entry in enumerate(expanded_entries):
            if len(results) >= MAX_BULK_REVIEWS_PER_IMPORT:
                break
            reviewer = f"Google Reviewer #{idx + 1}"
            rating = default_rating
            body = entry.strip()
            google_url: str | None = None

            # Extract any inline URL cleanly
            url_match = re.search(r"https?://\S+", body)
            if url_match:
                google_url = url_match.group(0).rstrip(").,;\"'")

            # Check pipe-delimited shorthand: "1 star | Alex M | Review text" or "Alex M | 2 stars | Review text"
            if "|" in body and len(body.splitlines()) == 1:
                parts = [p.strip() for p in body.split("|") if p.strip()]
                if len(parts) >= 2:
                    if _INLINE_STAR_RE.search(parts[0]) or parts[0].strip() in {"1", "2", "3", "4", "5"}:
                        rating = _parse_star_value(parts[0], default=default_rating)
                        if len(parts) >= 3:
                            reviewer = parts[1][:120]
                            body = " | ".join(parts[2:])
                        else:
                            body = parts[1]
                    elif _INLINE_STAR_RE.search(parts[1]) or parts[1].strip() in {"1", "2", "3", "4", "5"}:
                        reviewer = parts[0][:120]
                        rating = _parse_star_value(parts[1], default=default_rating)
                        body = " | ".join(parts[2:]) if len(parts) >= 3 else parts[0]
            else:
                first_line, *rest_lines = body.splitlines()
                m = _STAR_PREFIX_RE.match(first_line)
                if m:
                    rating = _parse_star_value(m.group(1) or m.group(2), default=default_rating)
                    remainder = m.group(3).strip()
                    body = "\n".join([remainder, *rest_lines]).strip()
                else:
                    inline_m = _INLINE_STAR_RE.search(first_line)
                    if inline_m:
                        rating = int(inline_m.group(1))
                        # Check if first line is purely metadata like "John D. - 1 star"
                        cleaned_first = _INLINE_STAR_RE.sub("", first_line).strip(" -:|–—")
                        if rest_lines and len(cleaned_first) <= 60:
                            if cleaned_first:
                                reviewer = cleaned_first
                            body = "\n".join(rest_lines).strip()

            if len(body.strip()) >= 2:
                results.append(
                    ParsedBulkReview(
                        rating=max(1, min(5, rating)),
                        body=body.strip()[:10_000],
                        reviewer_name=reviewer,
                        published_at=now,
                        google_review_url=google_url,
                        data_origin="manual",
                    )
                )

    return results


async def _lookup_official_google_places(
    query: str,
    api_key: str,
    *,
    fallback_query: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Official Google Places API (New) text search (lawful API, zero scraping)."""
    if not api_key:
        return None, "not_configured"
    search_q = (query or "").strip()
    if not search_q:
        return None, "no_match"
    url = "https://places.googleapis.com/v1/places:searchText"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": (
            "places.id,places.displayName,places.formattedAddress,"
            "places.websiteUri,places.googleMapsUri,places.rating,"
            "places.userRatingCount,places.reviews"
        ),
    }
    candidates = [search_q]
    if fallback_query and fallback_query.strip() and fallback_query.strip() != search_q:
        candidates.append(fallback_query.strip())

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            last_error = "no_match"
            for candidate_q in candidates:
                resp = await client.post(
                    url,
                    json={"textQuery": candidate_q[:200]},
                    headers=headers,
                )
                if resp.status_code != 200:
                    try:
                        err_msg = (resp.json().get("error") or {}).get("message") or f"HTTP {resp.status_code}"
                    except ValueError:
                        err_msg = f"HTTP {resp.status_code}"
                    last_error = f"api_error:{err_msg[:180]}"
                    continue
                data = resp.json()
                places = data.get("places") or []
                if not places:
                    last_error = "no_match"
                    continue
                top = places[0]
                display_name = (top.get("displayName") or {}).get("text")
                place_id = top.get("id")
                reviews_out: list[ParsedBulkReview] = []
                for rev in top.get("reviews") or []:
                    text_obj = rev.get("originalText") or rev.get("text") or {}
                    comment = (text_obj.get("text") or "").strip()
                    if len(comment) < 2:
                        continue
                    author = (
                        (rev.get("authorAttribution") or {}).get("displayName")
                        or "Google Reviewer"
                    ).strip()
                    author_uri = (rev.get("authorAttribution") or {}).get("uri")
                    rev_name = rev.get("name") or ""
                    ext_id = f"places-{place_id}-{hashlib.sha256((rev_name + comment).encode('utf-8')).hexdigest()[:16]}"
                    reviews_out.append(
                        ParsedBulkReview(
                            rating=_parse_star_value(rev.get("rating"), default=1),
                            body=comment[:10_000],
                            reviewer_name=author[:120],
                            published_at=_parse_optional_datetime(rev.get("publishTime")),
                            google_review_url=author_uri or top.get("googleMapsUri"),
                            external_id=ext_id,
                            data_origin="google_gbp",
                        )
                    )
                return (
                    {
                        "place_id": place_id,
                        "business_name": display_name,
                        "formatted_address": top.get("formattedAddress"),
                        "website_url": top.get("websiteUri"),
                        "google_maps_url": top.get("googleMapsUri"),
                        "rating": top.get("rating"),
                        "user_rating_count": top.get("userRatingCount"),
                        "reviews": reviews_out,
                    },
                    "ok",
                )
            return None, last_error
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return None, f"api_error:{str(exc)[:140]}"


def _pdf_escape(text: str) -> str:
    safe = (
        text.replace("\u2014", "--")
        .replace("\u2013", "-")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2605", "*")
    )
    ascii_only = safe.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_only.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_ascii(text: str, width: int = 86) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def build_bulk_appeal_pdf_bytes(
    *,
    business_name: str,
    location_hint: str | None,
    star_summary: dict[str, int],
    cases: list[dict[str, Any]],
) -> bytes:
    """Build a crisp, multi-page printable PDF Bulk Google Appeal Dossier (zero external deps)."""
    pages: list[list[str]] = []
    cur: list[str] = []
    y = 740.0

    def start_page(page_num: int) -> None:
        nonlocal cur, y
        cur = [
            "0.06 0.14 0.28 rg",
            "0 755 612 37 re f",
            "BT /F2 12 Tf 1 1 1 rg 36 770 Td (AI REVIEWGUARD | BULK GOOGLE REVIEW APPEAL DOSSIER) Tj ET",
            f"BT /F1 8.5 Tf 0.80 0.87 0.96 rg 495 770 Td (Page {page_num}) Tj ET",
            "0.85 0.88 0.92 RG 0.6 w 36 38 m 576 38 l S",
            "BT /F1 8 Tf 0.42 0.47 0.54 rg 36 25 Td (Prepared via AI ReviewGuard by IMPACT Enterprise | Submit via Google Business Profile Support) Tj ET",
        ]
        y = 735.0

    def ensure_space(needed: float) -> None:
        nonlocal cur, y
        if y - needed < 56.0:
            pages.append(cur)
            start_page(len(pages) + 1)

    def add_line(text: str, *, font: str = "F1", size: float = 9.5, color: str = "0.14 0.19 0.27", x: float = 36.0, dy: float = 13.0) -> None:
        nonlocal y
        ensure_space(dy + 4.0)
        cur.append(f"BT /{font} {size} Tf {color} rg {x:.1f} {y:.1f} Td ({_pdf_escape(text)}) Tj ET")
        y -= dy

    start_page(1)
    add_line(f"Business Profile: {business_name}", font="F2", size=13.5, color="0.06 0.14 0.28", dy=18.0)
    if location_hint:
        add_line(f"Location / Link: {location_hint}", size=9.5, color="0.30 0.36 0.44", dy=14.0)
    add_line(
        f"Prepared Date (UTC): {utcnow().strftime('%Y-%m-%d %H:%M UTC')}  |  Total Reviews in Appeal Pack: {len(cases)}",
        size=9.0,
        color="0.30 0.36 0.44",
        dy=16.0,
    )
    breakdown_parts = [f"{s}-Star: {cnt}" for s, cnt in sorted(star_summary.items()) if cnt > 0]
    if breakdown_parts:
        add_line("Star Breakdown: " + "  |  ".join(breakdown_parts), font="F2", size=9.5, color="0.11 0.31 0.85", dy=16.0)

    for intro_line in _wrap_ascii(
        "Official Escalation Summary: We respectfully request Google Business Profile Support to review the "
        "following reviews grouped by star rating against Google Maps User-Contributed Content Policies "
        "(Spam, Fake Engagement, Conflict of Interest, Harassment, Hate Speech, or Misrepresentation).",
        width=92,
    ):
        add_line(intro_line, size=9.0, color="0.22 0.27 0.35", dy=12.5)
    y -= 6.0

    for idx, case in enumerate(cases, start=1):
        ensure_space(92.0)
        # Subtle divider bar
        cur.append(f"0.86 0.90 0.96 RG 0.7 w 36 {y + 6:.1f} m 576 {y + 6:.1f} l S")
        y -= 6.0
        add_line(
            f"Case #{idx}  |  {case['rating']}-Star Review  |  Reviewer: {case['reviewer_name']}  |  Policy: {case['policy_name']}",
            font="F2",
            size=9.5,
            color="0.07 0.15 0.30",
            dy=13.5,
        )
        if case.get("google_review_url"):
            add_line(f"Review Link: {case['google_review_url']}", size=8.5, color="0.11 0.31 0.85", x=44.0, dy=12.0)
        add_line(
            f"Assessment: {case['plain_category']} (Internal Policy Likelihood: {case['violation_likelihood']}/100)",
            size=8.5,
            color="0.32 0.38 0.46",
            x=44.0,
            dy=12.0,
        )
        snippet = str(case.get("review_text") or "").strip()
        if len(snippet) > 360:
            snippet = snippet[:357] + "..."
        for ln in _wrap_ascii(f"Exact Review Text: \"{snippet}\"", width=88):
            add_line(ln, size=8.8, color="0.18 0.22 0.28", x=44.0, dy=11.8)
        for ln in _wrap_ascii(f"Why It Violates Policy: {case.get('explanation') or ''}", width=88):
            add_line(ln, size=8.8, color="0.26 0.32 0.40", x=44.0, dy=11.8)
        y -= 6.0

    pages.append(cur)

    # Assemble valid PDF 1.4 binary with exact xref byte offsets
    objs: list[bytes] = []
    # 1: Catalog, 2: Pages, 3: F1 Helvetica, 4: F2 Helvetica-Bold, then pairs of (Page, Content)
    page_obj_nums: list[int] = []
    for i in range(len(pages)):
        page_obj_nums.append(5 + i * 2)

    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{n} 0 R" for n in page_obj_nums).encode("ascii")
    objs.append(b"<< /Type /Pages /Kids [" + kids + b"] /Count " + str(len(pages)).encode("ascii") + b" >>")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    for i, cmds in enumerate(pages):
        page_num = 5 + i * 2
        content_num = page_num + 1
        stream_bytes = "\n".join(cmds).encode("latin-1", errors="replace")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_num} 0 R >>".encode("ascii")
        )
        objs.append(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _build_master_bulk_appeal_text(
    *,
    business_name: str,
    location_hint: str | None,
    cases: list[dict[str, Any]],
    not_real_customers_note: str | None = None,
) -> str:
    by_star: dict[int, list[dict[str, Any]]] = {}
    for c in cases:
        by_star.setdefault(int(c["rating"]), []).append(c)

    star_labels = ", ".join(f"{s}-Star ({len(by_star[s])})" for s in sorted(by_star.keys()))
    lines = [
        f"Subject: Bulk Policy Removal Appeal ({len(cases)} Reviews: {star_labels}) — {business_name}",
        "",
        "Hello Google Business Profile Support Team,",
        "",
        f"We are submitting a consolidated policy review request for {len(cases)} reviews posted on our Google Business Profile ({business_name}).",
    ]
    if location_hint:
        lines.append(f"Business Location / Profile Reference: {location_hint}")
    if not_real_customers_note and not_real_customers_note.strip():
        lines.append(f"Business Verification Note: {not_real_customers_note.strip()}")

    lines.append("")
    lines.append("Below is the structured breakdown grouped by star rating with the specific Google policy concern for each review:")

    for star in sorted(by_star.keys()):
        group = by_star[star]
        lines.append("")
        lines.append(f"=== {star}-STAR REVIEWS ({len(group)}) ===")
        for idx, c in enumerate(group, start=1):
            snippet = str(c["review_text"]).strip()
            if len(snippet) > 320:
                snippet = snippet[:317] + "..."
            lines.append(f"{idx}. Reviewer: {c['reviewer_name']} ({star} Star)")
            if c.get("google_review_url"):
                lines.append(f"   Link: {c['google_review_url']}")
            lines.append(f"   Google Policy: {c['policy_name']}")
            lines.append(f"   Reason: {c['explanation']}")
            lines.append(f"   Review Text: \"{snippet}\"")

    lines.extend(
        [
            "",
            "Please evaluate each listed review against Google Maps User-Contributed Content Policies and remove any confirmed policy violations.",
            "",
            "Thank you for your assistance,",
            f"{business_name} Management",
        ]
    )
    return "\n".join(lines)


async def _serialize_location_buckets(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    location: Location,
    settings: Settings,
) -> dict[str, Any]:
    reviews = (
        await session.execute(
            select(Review)
            .where(Review.tenant_id == tenant_id, Review.location_id == location.id)
            .order_by(Review.rating.asc(), Review.created_at.desc())
            .limit(300)
        )
    ).scalars().all()

    gbp_connected = (
        await session.execute(
            select(func.count(Integration.id)).where(
                Integration.tenant_id == tenant_id,
                Integration.oauth_purpose == "google_business_profile",
                Integration.status.in_(("connected", "dev_adapter")),
            )
        )
    ).scalar_one() > 0

    review_ids = [r.id for r in reviews]
    report_by_review: dict[UUID, Report] = {}
    analysis_by_review: dict[UUID, ReviewAnalysis] = {}
    response_by_review: dict[UUID, ReviewResponse] = {}

    if review_ids:
        for rep in (
            await session.execute(
                select(Report)
                .where(Report.tenant_id == tenant_id, Report.review_id.in_(review_ids))
                .order_by(Report.created_at.desc())
            )
        ).scalars().all():
            report_by_review.setdefault(rep.review_id, rep)

        for an in (
            await session.execute(
                select(ReviewAnalysis)
                .where(ReviewAnalysis.tenant_id == tenant_id, ReviewAnalysis.review_id.in_(review_ids))
                .order_by(ReviewAnalysis.created_at.desc())
            )
        ).scalars().all():
            analysis_by_review.setdefault(an.review_id, an)

        for resp in (
            await session.execute(
                select(ReviewResponse)
                .where(ReviewResponse.tenant_id == tenant_id, ReviewResponse.review_id.in_(review_ids))
                .order_by(ReviewResponse.created_at.desc())
            )
        ).scalars().all():
            response_by_review.setdefault(resp.review_id, resp)

    buckets: dict[str, list[dict[str, Any]]] = {str(s): [] for s in range(1, 6)}
    by_star: dict[str, dict[str, int]] = {
        str(s): {"total": 0, "appealable": 0, "genuine": 0, "submitted": 0, "removed": 0}
        for s in range(1, 6)
    }

    total_appealable = 0
    rating_sum = 0

    for rev in reviews:
        star_key = str(max(1, min(5, int(rev.rating))))
        rating_sum += int(rev.rating)
        rep = report_by_review.get(rev.id)
        an = analysis_by_review.get(rev.id)
        resp = response_by_review.get(rev.id)
        meta = rev.metadata_json or {}

        primary_val = an.primary_category if an else ClassificationCategory.UNCERTAIN.value
        try:
            primary_enum = ClassificationCategory(primary_val)
        except ValueError:
            primary_enum = ClassificationCategory.UNCERTAIN

        violation_score = int(an.violation_likelihood) if an else 0
        plain_label, plain_summary = _PLAIN_ENGLISH_CATEGORY.get(
            primary_val, (primary_val.replace("_", " ").title(), "")
        )
        verdict_level, verdict_headline, _ = _compute_simple_verdict(
            primary=primary_enum,
            violation_likelihood=violation_score,
            rating=rev.rating,
            not_a_customer=(meta.get("was_real_customer") == "no"),
        )
        appeal_eligible = primary_enum in VIOLATION_CATEGORIES or verdict_level in {
            "strong_removal_case",
            "needs_proof",
        }
        policy_name = (
            rep.suspected_policy_category.replace("_", " ").title()
            if rep and rep.suspected_policy_category
            else plain_label
        )
        explanation = (an.summary if an else None) or plain_summary
        google_url = meta.get("google_review_url") or rev.reviewer_profile_url
        report_status = rep.status if rep else "NOT_STARTED"

        appeal_letter = _build_plain_appeal_letter(
            business_name=location.name,
            google_review_url=google_url,
            reviewer_name=rev.reviewer_name or "Google Reviewer",
            rating=rev.rating,
            review_text=rev.body,
            policy_name=policy_name,
            explanation=explanation,
            not_a_customer_note=(meta.get("was_real_customer") == "no"),
        )

        item = {
            "review_id": str(rev.id),
            "report_id": str(rep.id) if rep else None,
            "response_id": str(resp.id) if resp else None,
            "reviewer_name": rev.reviewer_name or "Google Reviewer",
            "rating": int(rev.rating),
            "review_text": rev.body,
            "published_at": rev.published_at.isoformat() if rev.published_at else rev.created_at.isoformat(),
            "google_review_url": google_url,
            "verdict_level": verdict_level,
            "verdict_headline": verdict_headline,
            "plain_category": plain_label,
            "policy_name": policy_name,
            "explanation": explanation,
            "violation_likelihood": violation_score,
            "appeal_eligible": appeal_eligible,
            "report_status": report_status,
            "appeal_letter": appeal_letter,
            "customer_reply": (resp.published_body or resp.draft_body) if resp else None,
        }
        buckets[star_key].append(item)

        stats_bucket = by_star[star_key]
        stats_bucket["total"] += 1
        if appeal_eligible:
            stats_bucket["appealable"] += 1
            total_appealable += 1
        else:
            stats_bucket["genuine"] += 1
        if report_status in {"SUBMITTED_EXTERNALLY", "UNDER_REVIEW", "APPEALED"}:
            stats_bucket["submitted"] += 1
        if report_status == "REMOVED":
            stats_bucket["removed"] += 1

    total = len(reviews)
    avg = round(rating_sum / total, 2) if total else 0.0

    loc_profiles = location.platform_profiles or {}
    return {
        "location": {
            "id": str(location.id),
            "name": location.name,
            "address": location.address_line1,
            "city": location.city,
            "country_code": location.country_code,
            "website_url": loc_profiles.get("website_url") if isinstance(loc_profiles, dict) else None,
            "google_maps_url": loc_profiles.get("google_maps_url") if isinstance(loc_profiles, dict) else None,
            "google_place_id": location.external_place_id,
            "gbp_connected": gbp_connected,
            "gbp_oauth_configured": settings.google_gbp_configured and settings.google_gbp_mode == "production",
            "places_api_configured": settings.google_places_configured,
        },
        "summary": {
            "total_reviews": total,
            "average_rating": avg,
            "total_appealable": total_appealable,
            "by_star": by_star,
        },
        "buckets": buckets,
        "official_google_removal_tool_url": OFFICIAL_GOOGLE_REMOVAL_URL,
        "official_google_bulk_support_url": OFFICIAL_GOOGLE_BULK_SUPPORT_URL,
    }


class LoadLocationBulkRequest(BaseModel):
    business_input: str | None = Field(default=None, max_length=1500)
    existing_location_id: UUID | None = None
    csv_or_json_content: str | None = Field(default=None, max_length=2_000_000)
    plain_text_reviews: str | None = Field(default=None, max_length=500_000)
    default_rating: int = Field(default=1, ge=1, le=5)
    auto_analyze: bool = True


class BulkAppealPackRequest(BaseModel):
    location_id: UUID
    star_ratings: list[int] = Field(default_factory=lambda: [1, 2, 3])
    review_ids: list[UUID] | None = None
    only_policy_violations: bool = False
    not_real_customers_note: str | None = Field(default=None, max_length=1000)

    @field_validator("star_ratings")
    @classmethod
    def _validate_stars(cls, values: list[int]) -> list[int]:
        cleaned = sorted({int(v) for v in values if 1 <= int(v) <= 5})
        if not cleaned:
            raise ValueError("Select at least one star rating between 1 and 5.")
        return cleaned


class BulkAppealExportRequest(BulkAppealPackRequest):
    format: Literal["pdf", "csv", "txt"] = "pdf"


class BulkStatusUpdateRequest(BaseModel):
    report_ids: list[UUID] = Field(min_length=1, max_length=250)
    simple_status: Literal["submitted", "removed", "not_removed", "appealed"]
    note: str | None = Field(default=None, max_length=500)


@router.get(
    "/workspace",
    summary="Load all tenant locations and 1-5 star classified review buckets",
)
async def get_bulk_workspace(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    location_id: Annotated[UUID | None, Query()] = None,
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    locations = (
        await session.execute(
            select(Location)
            .where(Location.tenant_id == principal.tenant_id, Location.is_active.is_(True))
            .order_by(Location.created_at.desc())
            .limit(50)
        )
    ).scalars().all()

    gbp_connected = (
        await session.execute(
            select(func.count(Integration.id)).where(
                Integration.tenant_id == principal.tenant_id,
                Integration.oauth_purpose == "google_business_profile",
                Integration.status.in_(("connected", "dev_adapter")),
            )
        )
    ).scalar_one() > 0
    gbp_oauth_ready = settings.google_gbp_configured and settings.google_gbp_mode == "production"

    loc_list = [
        {
            "id": str(loc.id),
            "name": loc.name,
            "address": loc.address_line1,
            "review_total_count": int(loc.review_total_count or 0),
            "review_average_rating": float(loc.review_average_rating)
            if loc.review_average_rating is not None
            else None,
        }
        for loc in locations
    ]

    selected: Location | None = None
    if location_id is not None:
        selected = next((loc for loc in locations if loc.id == location_id), None)
        if selected is None:
            raise ResourceNotFoundError("Location", str(location_id))
    elif locations:
        # Prefer location with the most reviews so returning users land straight on their classified data
        selected = max(locations, key=lambda item: int(item.review_total_count or 0))

    if selected is None:
        return {
            "locations": [],
            "active": None,
            "gbp_connected": gbp_connected,
            "gbp_oauth_configured": gbp_oauth_ready,
            "gbp_redirect_uri": settings.google_gbp_redirect_uri,
            "places_api_configured": settings.google_places_configured,
            "official_google_removal_tool_url": OFFICIAL_GOOGLE_REMOVAL_URL,
            "official_google_bulk_support_url": OFFICIAL_GOOGLE_BULK_SUPPORT_URL,
        }

    active_payload = await _serialize_location_buckets(
        session,
        tenant_id=principal.tenant_id,
        location=selected,
        settings=settings,
    )
    return {
        "locations": loc_list,
        "active": active_payload,
        "gbp_connected": gbp_connected,
        "gbp_oauth_configured": gbp_oauth_ready,
        "gbp_redirect_uri": settings.google_gbp_redirect_uri,
        "places_api_configured": settings.google_places_configured,
        "official_google_removal_tool_url": OFFICIAL_GOOGLE_REMOVAL_URL,
        "official_google_bulk_support_url": OFFICIAL_GOOGLE_BULK_SUPPORT_URL,
    }


@router.post(
    "/load-location",
    status_code=status.HTTP_201_CREATED,
    summary="Resolve business/location link, bulk-import reviews, and auto-classify into 1-5 star buckets",
)
async def load_location_and_classify_bulk(
    payload: LoadLocationBulkRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_TRIAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    if not payload.existing_location_id and not (payload.business_input or "").strip():
        raise AppError(
            code="VALIDATION_ERROR",
            message="Please enter your business website link, Google Maps link, or business location name.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one_or_none()
    fallback_name = tenant.name if tenant else "My Business"

    # 1. Resolve or load Location
    location: Location | None = None
    places_result: dict[str, Any] | None = None
    parsed_identity = (
        resolve_business_input(payload.business_input)
        if payload.business_input and payload.business_input.strip()
        else {"business_name": fallback_name, "address_hint": None, "google_maps_url": None, "website_url": None}
    )

    if payload.existing_location_id is not None:
        location = (
            await session.execute(
                select(Location).where(
                    Location.id == payload.existing_location_id,
                    Location.tenant_id == principal.tenant_id,
                )
            )
        ).scalar_one_or_none()
        if location is None:
            raise ResourceNotFoundError("Location", str(payload.existing_location_id))

    places_status = "not_configured"
    if payload.business_input and payload.business_input.strip() and settings.google_places_configured:
        clean_query = parsed_identity["business_name"] or payload.business_input.strip()
        if parsed_identity["address_hint"]:
            clean_query = f"{clean_query}, {parsed_identity['address_hint']}"
        elif parsed_identity["website_url"]:
            host = (urlparse(parsed_identity["website_url"]).hostname or "").replace("www.", "")
            clean_query = f"{clean_query} {host}".strip()
        places_result, places_status = await _lookup_official_google_places(
            clean_query,
            settings.google_places_api_key,
            fallback_query=payload.business_input.strip(),
        )

    resolved_name = (
        (places_result or {}).get("business_name")
        or parsed_identity["business_name"]
        or fallback_name
    )
    resolved_address = (places_result or {}).get("formatted_address") or parsed_identity["address_hint"]

    profile_updates: dict[str, Any] = {}
    if (places_result or {}).get("website_url") or parsed_identity["website_url"]:
        profile_updates["website_url"] = (places_result or {}).get("website_url") or parsed_identity["website_url"]
    if (places_result or {}).get("google_maps_url") or parsed_identity["google_maps_url"]:
        profile_updates["google_maps_url"] = (places_result or {}).get("google_maps_url") or parsed_identity["google_maps_url"]

    if location is None:
        # Reuse existing location with exact same case-insensitive name to prevent duplicates
        existing_same = (
            await session.execute(
                select(Location).where(
                    Location.tenant_id == principal.tenant_id,
                    func.lower(Location.name) == resolved_name.lower(),
                )
            )
        ).scalar_one_or_none()
        if existing_same is not None:
            location = existing_same
            if resolved_address and not location.address_line1:
                location.address_line1 = resolved_address[:255]
            if profile_updates:
                merged = dict(location.platform_profiles or {})
                merged.update(profile_updates)
                location.platform_profiles = merged
        else:
            location = Location(
                tenant_id=principal.tenant_id,
                name=resolved_name[:200],
                address_line1=resolved_address[:255] if resolved_address else None,
                external_place_id=(places_result or {}).get("place_id"),
                platform_profiles=profile_updates,
                data_origin="google_gbp" if places_result else "manual",
                timezone="UTC",
                is_active=True,
            )
            session.add(location)
            await session.flush()
    elif profile_updates:
        merged = dict(location.platform_profiles or {})
        merged.update(profile_updates)
        location.platform_profiles = merged

    # 2. Gather reviews from official Google Places (if configured) + uploaded CSV/JSON + pasted bulk text
    incoming: list[ParsedBulkReview] = []
    if places_result and places_result.get("reviews"):
        incoming.extend(places_result["reviews"])

    incoming.extend(
        parse_bulk_reviews_payload(
            csv_or_json_content=payload.csv_or_json_content,
            plain_text_block=payload.plain_text_reviews,
            default_rating=payload.default_rating,
        )
    )

    now = utcnow()
    imported_count = 0
    duplicate_count = 0
    newly_created_ids: list[UUID] = []

    for item in incoming[:MAX_BULK_REVIEWS_PER_IMPORT]:
        fingerprint = f"{location.id}|{item.rating}|{item.reviewer_name.lower()}|{item.body.strip().lower()[:180]}"
        ext_id = item.external_id or f"bulk-{hashlib.sha256(fingerprint.encode('utf-8')).hexdigest()[:20]}"

        existing_rev = (
            await session.execute(
                select(Review.id).where(
                    Review.tenant_id == principal.tenant_id,
                    Review.platform == "google_business_profile",
                    Review.external_review_id == ext_id,
                )
            )
        ).scalar_one_or_none()
        if existing_rev is not None:
            duplicate_count += 1
            continue

        sentiment = "positive" if item.rating >= 4 else "negative" if item.rating <= 2 else "neutral"
        rev = Review(
            tenant_id=principal.tenant_id,
            location_id=location.id,
            platform="google_business_profile",
            external_review_id=ext_id,
            data_origin=item.data_origin,
            reviewer_name=item.reviewer_name,
            reviewer_profile_url=item.google_review_url or parsed_identity["google_maps_url"],
            rating=item.rating,
            body=item.body,
            sentiment=sentiment,
            workflow_status="new",
            published_at=item.published_at,
            external_updated_at=item.published_at,
            last_synced_at=now,
            metadata_json={
                "google_review_url": item.google_review_url or parsed_identity["google_maps_url"],
                "website_url": parsed_identity["website_url"],
                "business_name": location.name,
            },
        )
        session.add(rev)
        await session.flush()
        newly_created_ids.append(rev.id)
        imported_count += 1

    # 3. Bulk-classify all unanalyzed reviews for this location + auto-prepare Reports & Replies
    classified_count = 0
    if payload.auto_analyze:
        all_loc_reviews = (
            await session.execute(
                select(Review)
                .where(Review.tenant_id == principal.tenant_id, Review.location_id == location.id)
                .order_by(Review.created_at.desc())
                .limit(250)
            )
        ).scalars().all()

        existing_analyzed_ids = set(
            (
                await session.execute(
                    select(ReviewAnalysis.review_id).where(
                        ReviewAnalysis.tenant_id == principal.tenant_id,
                        ReviewAnalysis.review_id.in_([r.id for r in all_loc_reviews]),
                    )
                )
            ).scalars().all()
        ) if all_loc_reviews else set()

        existing_report_ids = set(
            (
                await session.execute(
                    select(Report.review_id).where(
                        Report.tenant_id == principal.tenant_id,
                        Report.review_id.in_([r.id for r in all_loc_reviews]),
                    )
                )
            ).scalars().all()
        ) if all_loc_reviews else set()

        existing_response_ids = set(
            (
                await session.execute(
                    select(ReviewResponse.review_id).where(
                        ReviewResponse.tenant_id == principal.tenant_id,
                        ReviewResponse.review_id.in_([r.id for r in all_loc_reviews]),
                    )
                )
            ).scalars().all()
        ) if all_loc_reviews else set()

        for rev in all_loc_reviews:
            if rev.id not in existing_analyzed_ids:
                analysis_res, _ = await intelligence_service.analyze_stored_review(
                    session,
                    tenant_id=principal.tenant_id,
                    review_id=rev.id,
                    settings=settings,
                    actor_user_id=principal.user_id,
                    force_reanalysis=False,
                )
                classified_count += 1
                is_violation = analysis_res.primary_classification in VIOLATION_CATEGORIES
            else:
                is_violation = False

            if rev.id not in existing_report_ids and (rev.rating <= 3 or is_violation):
                await reporting_service.prepare_ai_report(
                    session,
                    tenant_id=principal.tenant_id,
                    review_id=rev.id,
                    actor_user_id=principal.user_id,
                    business_name_override=location.name,
                    initial_status=ReportWorkflowState.READY_FOR_APPROVAL,
                )

            if rev.id not in existing_response_ids:
                tone = ResponseTone.EMPATHETIC if rev.rating <= 2 else ResponseTone.FRIENDLY
                await response_studio_service.generate_review_response(
                    session,
                    tenant_id=principal.tenant_id,
                    review_id=rev.id,
                    settings=settings,
                    actor_user_id=principal.user_id,
                    tone=tone,
                    preferred_length=ResponseLength.MEDIUM,
                )

    # Refresh location counts
    stats = (
        await session.execute(
            select(func.count(Review.id), func.avg(Review.rating)).where(
                Review.tenant_id == principal.tenant_id,
                Review.location_id == location.id,
            )
        )
    ).one()
    location.review_total_count = int(stats[0] or 0)
    location.review_average_rating = (
        Decimal(str(round(float(stats[1]), 2))) if stats[1] is not None else None
    )
    location.last_synced_at = now

    await record_audit_event(
        session,
        action="bulk_automation.location_loaded",
        resource_type="location",
        resource_id=str(location.id),
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        request=request,
        details={
            "location_name": location.name,
            "imported_count": imported_count,
            "duplicate_count": duplicate_count,
            "classified_count": classified_count,
            "used_google_places_api": bool(places_result),
        },
    )
    await session.commit()

    workspace_active = await _serialize_location_buckets(
        session,
        tenant_id=principal.tenant_id,
        location=location,
        settings=settings,
    )

    if imported_count > 0:
        extra_places_note = (
            " (Official Google Places API returns up to 5 public reviews; connect Google Business Profile or upload CSV/Takeout to pull 100% of historical reviews.)"
            if places_result and not payload.csv_or_json_content and not payload.plain_text_reviews
            else ""
        )
        notice = (
            f"Loaded {imported_count} review(s) for {location.name} and automatically classified all reviews into 1-Star through 5-Star buckets.{extra_places_note}"
        )
    elif workspace_active["summary"]["total_reviews"] > 0:
        notice = (
            f"Opened {location.name} with {workspace_active['summary']['total_reviews']} classified reviews across 1-Star through 5-Star buckets."
        )
    elif places_status.startswith("api_error:"):
        notice = (
            f"Saved '{location.name}', but Google Places API returned an error ({places_status.removeprefix('api_error:')}). Check that Places API (New) and billing are enabled in Google Cloud, or paste/upload reviews below."
        )
    elif not settings.google_places_configured:
        notice = (
            f"Saved your business location '{location.name}', but no Google API key is connected on the server yet so reviews cannot auto-fetch from a URL alone. Add GOOGLE_PLACES_API_KEY (or connect Google Business Profile OAuth) in Vercel — OR paste your reviews / upload a CSV or Google Takeout file below right now."
        )
    else:
        notice = (
            f"Saved '{location.name}', but Google Places did not return reviews for that query. Try entering the exact Business Name + City (e.g. 'Al Noor Dental, Lahore'), or paste/upload your reviews below."
        )

    return {
        "imported_count": imported_count,
        "duplicate_count": duplicate_count,
        "classified_count": classified_count,
        "honest_sync_notice": notice,
        "active": workspace_active,
    }


async def _collect_bulk_appeal_cases(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
    payload: BulkAppealPackRequest,
    settings: Settings,
    approve_reports: bool,
) -> tuple[Location, list[dict[str, Any]], int]:
    location = (
        await session.execute(
            select(Location).where(
                Location.id == payload.location_id,
                Location.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise ResourceNotFoundError("Location", str(payload.location_id))

    active_data = await _serialize_location_buckets(
        session,
        tenant_id=tenant_id,
        location=location,
        settings=settings,
    )

    explicit_ids = {str(rid) for rid in payload.review_ids} if payload.review_ids else None
    selected_items: list[dict[str, Any]] = []

    for star in sorted(payload.star_ratings):
        for item in active_data["buckets"].get(str(star), []):
            if explicit_ids is not None and item["review_id"] not in explicit_ids:
                continue
            if payload.only_policy_violations and not item["appeal_eligible"]:
                continue
            selected_items.append(item)

    if not selected_items:
        raise AppError(
            code="NO_MATCHING_REVIEWS",
            message="No matching reviews were found in the selected star rating(s). Try turning off 'Only rule-breaking reviews' or loading reviews first.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    genuine_warning_count = 0
    for item in selected_items:
        if not item["appeal_eligible"]:
            genuine_warning_count += 1
        review_uuid = UUID(item["review_id"])
        report_id_str = item.get("report_id")

        if report_id_str is None:
            rep_dict = await reporting_service.prepare_ai_report(
                session,
                tenant_id=tenant_id,
                review_id=review_uuid,
                actor_user_id=actor_user_id,
                business_name_override=location.name,
                initial_status=ReportWorkflowState.READY_FOR_APPROVAL,
            )
            report_id_str = rep_dict["id"]
            item["report_id"] = report_id_str
            item["report_status"] = rep_dict["status"]

        if approve_reports and item["report_status"] in {
            "DETECTED",
            "INVESTIGATING",
            "NEEDS_EVIDENCE",
            "READY_FOR_APPROVAL",
        }:
            approved = await reporting_service.approve_report(
                session,
                tenant_id=tenant_id,
                report_id=UUID(report_id_str),
                actor_user_id=actor_user_id,
                approval_note="Approved in 1-click Bulk Appeal Pack.",
            )
            item["report_status"] = approved["status"]

    return location, selected_items, genuine_warning_count


@router.post(
    "/bulk-appeal",
    summary="Prepare and approve a 1-click Master Bulk Appeal Pack for selected star ratings (e.g. 1-Star, 2-Star, 3-Star)",
)
async def prepare_bulk_appeal_pack(
    payload: BulkAppealPackRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    location, cases, genuine_warning_count = await _collect_bulk_appeal_cases(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        payload=payload,
        settings=settings,
        approve_reports=True,
    )

    star_breakdown: dict[str, int] = {}
    for c in cases:
        k = str(c["rating"])
        star_breakdown[k] = star_breakdown.get(k, 0) + 1

    location_hint = location.address_line1 or location.external_place_id
    master_text = _build_master_bulk_appeal_text(
        business_name=location.name,
        location_hint=location_hint,
        cases=cases,
        not_real_customers_note=payload.not_real_customers_note,
    )

    await record_audit_event(
        session,
        action="bulk_automation.bulk_appeal_prepared",
        resource_type="location",
        resource_id=str(location.id),
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        request=request,
        details={
            "case_count": len(cases),
            "star_ratings": payload.star_ratings,
            "star_breakdown": star_breakdown,
        },
    )
    await session.commit()

    compliance_note = (
        f"Note: {genuine_warning_count} of the {len(cases)} selected review(s) were detected as genuine customer opinions rather than clear Google policy violations. Google typically removes only policy-violating reviews — consider posting a calm public reply to genuine feedback too."
        if genuine_warning_count > 0
        else "All selected reviews show potential Google policy concerns and are ready for your official bulk escalation."
    )

    return {
        "location_id": str(location.id),
        "business_name": location.name,
        "case_count": len(cases),
        "star_breakdown": star_breakdown,
        "report_ids": [c["report_id"] for c in cases if c.get("report_id")],
        "master_appeal_text": master_text,
        "compliance_note": compliance_note,
        "official_google_removal_tool_url": OFFICIAL_GOOGLE_REMOVAL_URL,
        "official_google_bulk_support_url": OFFICIAL_GOOGLE_BULK_SUPPORT_URL,
        "cases": cases,
    }


@router.post(
    "/bulk-appeal/export",
    summary="Download official Bulk Appeal Dossier (PDF, CSV, or TXT) for one-time Google submission",
)
async def export_bulk_appeal_pack(
    payload: BulkAppealExportRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    location, cases, _ = await _collect_bulk_appeal_cases(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        payload=payload,
        settings=settings,
        approve_reports=False,
    )
    await session.commit()

    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", location.name.lower()).strip("-") or "business"
    star_slug = "-".join(str(s) for s in sorted(payload.star_ratings))

    if payload.format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "Star Rating",
                "Reviewer Name",
                "Date",
                "Review Link",
                "AI Classification",
                "Google Policy Violated",
                "Policy Likelihood (0-100)",
                "Review Text",
                "Appeal Justification",
                "Status",
            ]
        )
        for c in cases:
            writer.writerow(
                [
                    c["rating"],
                    c["reviewer_name"],
                    c["published_at"][:10],
                    c.get("google_review_url") or "",
                    c["plain_category"],
                    c["policy_name"],
                    c["violation_likelihood"],
                    c["review_text"],
                    c["explanation"],
                    c["report_status"],
                ]
            )
        return Response(
            content=buf.getvalue().encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="bulk-appeal-{safe_slug}-{star_slug}star.csv"'
            },
        )

    if payload.format == "txt":
        master = _build_master_bulk_appeal_text(
            business_name=location.name,
            location_hint=location.address_line1,
            cases=cases,
            not_real_customers_note=payload.not_real_customers_note,
        )
        return Response(
            content=master.encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="bulk-appeal-{safe_slug}-{star_slug}star.txt"'
            },
        )

    star_summary: dict[str, int] = {}
    for c in cases:
        k = str(c["rating"])
        star_summary[k] = star_summary.get(k, 0) + 1

    pdf_bytes = build_bulk_appeal_pdf_bytes(
        business_name=location.name,
        location_hint=location.address_line1,
        star_summary=star_summary,
        cases=cases,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="bulk-appeal-{safe_slug}-{star_slug}star.pdf"'
        },
    )


@router.post(
    "/bulk-status",
    summary="Update Google appeal status for an entire batch of reviews in 1 click",
)
async def bulk_update_appeal_status(
    payload: BulkStatusUpdateRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    reports = (
        await session.execute(
            select(Report).where(
                Report.tenant_id == principal.tenant_id,
                Report.id.in_(payload.report_ids),
            )
        )
    ).scalars().all()

    if not reports:
        raise ResourceNotFoundError("Reports", "selected batch")

    now = utcnow()
    note = (payload.note or "").strip()
    updated_count = 0

    for rep in reports:
        if payload.simple_status == "submitted":
            if rep.status in {"DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"}:
                await reporting_service.approve_report(
                    session,
                    tenant_id=principal.tenant_id,
                    report_id=rep.id,
                    actor_user_id=principal.user_id,
                    approval_note="Approved in 1-click bulk submission.",
                )
            if rep.status != "SUBMITTED_EXTERNALLY":
                try:
                    await reporting_service.record_external_submission(
                        session,
                        tenant_id=principal.tenant_id,
                        report_id=rep.id,
                        actor_user_id=principal.user_id,
                        human_submission_confirmed=True,
                        submitted_externally_at=now,
                        submission_note=note or "Submitted to Google in 1-click Bulk Appeal Pack.",
                    )
                    updated_count += 1
                except AppError:
                    continue
            else:
                updated_count += 1
        else:
            if rep.status in {"DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"}:
                await reporting_service.approve_report(
                    session,
                    tenant_id=principal.tenant_id,
                    report_id=rep.id,
                    actor_user_id=principal.user_id,
                    approval_note="Auto-approved prior to bulk Google outcome update.",
                )
            if rep.status in {"DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL", "APPROVED"}:
                await reporting_service.record_external_submission(
                    session,
                    tenant_id=principal.tenant_id,
                    report_id=rep.id,
                    actor_user_id=principal.user_id,
                    human_submission_confirmed=True,
                    submitted_externally_at=now,
                    submission_note="Confirmed submitted to Google prior to bulk outcome update.",
                )
            outcome_map = {
                "removed": ReportWorkflowState.REMOVED,
                "not_removed": ReportWorkflowState.NOT_REMOVED,
                "appealed": ReportWorkflowState.APPEALED,
            }
            target = outcome_map[payload.simple_status]
            try:
                await reporting_service.record_google_outcome(
                    session,
                    tenant_id=principal.tenant_id,
                    report_id=rep.id,
                    actor_user_id=principal.user_id,
                    outcome_status=target,
                    google_response_summary=note or f"Bulk marked as {target.value}.",
                )
                updated_count += 1
            except AppError:
                continue

    await record_audit_event(
        session,
        action="bulk_automation.bulk_status_updated",
        resource_type="report",
        resource_id=str(reports[0].id),
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        request=request,
        details={
            "requested_count": len(payload.report_ids),
            "updated_count": updated_count,
            "simple_status": payload.simple_status,
        },
    )
    await session.commit()
    return {"updated_count": updated_count, "simple_status": payload.simple_status}


@router.post(
    "/sync-gbp",
    summary="One-click official Google Business Profile auto-discover, full review sync & 1-5 star bulk classification",
)
async def sync_connected_gbp_and_classify_all(
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_TRIAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    integration = (
        await session.execute(
            select(Integration)
            .where(
                Integration.tenant_id == principal.tenant_id,
                Integration.oauth_purpose == "google_business_profile",
                Integration.status.in_(("connected", "dev_adapter")),
            )
            .order_by(Integration.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if integration is None:
        raise AppError(
            code="GBP_NOT_CONNECTED",
            message="Connect your Google Business Profile account first before running full Google review sync.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    # 1. Auto-discover all authorized Google Business Profile accounts & locations
    accounts = await gbp_sync_service.list_authorized_accounts(
        session, integration=integration, settings=settings
    )
    connected_locations: list[Location] = []
    for acct in accounts[:10]:
        page = await gbp_sync_service.list_accessible_locations(
            session,
            integration=integration,
            settings=settings,
            account_name=acct.account_name,
            page_size=50,
        )
        raw_locs = page.get("items") or []
        if raw_locs:
            parsed_locs = [GbpLocation.model_validate(item) for item in raw_locs]
            saved_locs = await gbp_sync_service.connect_gbp_locations(
                session,
                tenant_id=principal.tenant_id,
                integration=integration,
                locations_to_connect=parsed_locs,
                actor_user_id=principal.user_id,
                request=request,
            )
            connected_locations.extend(saved_locs)

    if not connected_locations:
        connected_locations = list(
            (
                await session.execute(
                    select(Location).where(
                        Location.tenant_id == principal.tenant_id,
                        Location.integration_id == integration.id,
                        Location.is_active.is_(True),
                    )
                )
            ).scalars().all()
        )

    # 2. Sync ALL reviews across every connected Google Business location + auto-classify into 1-5 star buckets
    total_created = 0
    total_updated = 0
    total_classified = 0

    for loc in connected_locations:
        run = await gbp_sync_service.sync_location_reviews(
            session,
            tenant_id=principal.tenant_id,
            location=loc,
            integration=integration,
            settings=settings,
            sync_mode="incremental",
            page_size=50,
            max_pages=10,
            actor_user_id=principal.user_id,
            request=request,
        )
        total_created += int(run.reviews_created or 0)
        total_updated += int(run.reviews_updated or 0)

        loc_reviews = (
            await session.execute(
                select(Review)
                .where(Review.tenant_id == principal.tenant_id, Review.location_id == loc.id)
                .order_by(Review.created_at.desc())
                .limit(250)
            )
        ).scalars().all()
        if not loc_reviews:
            continue

        rev_ids = [r.id for r in loc_reviews]
        analyzed_ids = set(
            (
                await session.execute(
                    select(ReviewAnalysis.review_id).where(
                        ReviewAnalysis.tenant_id == principal.tenant_id,
                        ReviewAnalysis.review_id.in_(rev_ids),
                    )
                )
            ).scalars().all()
        )
        report_ids = set(
            (
                await session.execute(
                    select(Report.review_id).where(
                        Report.tenant_id == principal.tenant_id,
                        Report.review_id.in_(rev_ids),
                    )
                )
            ).scalars().all()
        )
        response_ids = set(
            (
                await session.execute(
                    select(ReviewResponse.review_id).where(
                        ReviewResponse.tenant_id == principal.tenant_id,
                        ReviewResponse.review_id.in_(rev_ids),
                    )
                )
            ).scalars().all()
        )

        for rev in loc_reviews:
            is_violation = False
            if rev.id not in analyzed_ids:
                analysis_res, _ = await intelligence_service.analyze_stored_review(
                    session,
                    tenant_id=principal.tenant_id,
                    review_id=rev.id,
                    settings=settings,
                    actor_user_id=principal.user_id,
                    force_reanalysis=False,
                )
                total_classified += 1
                is_violation = analysis_res.primary_classification in VIOLATION_CATEGORIES

            if rev.id not in report_ids and (rev.rating <= 3 or is_violation):
                await reporting_service.prepare_ai_report(
                    session,
                    tenant_id=principal.tenant_id,
                    review_id=rev.id,
                    actor_user_id=principal.user_id,
                    business_name_override=loc.name,
                    initial_status=ReportWorkflowState.READY_FOR_APPROVAL,
                )

            if rev.id not in response_ids:
                tone = ResponseTone.EMPATHETIC if rev.rating <= 2 else ResponseTone.FRIENDLY
                await response_studio_service.generate_review_response(
                    session,
                    tenant_id=principal.tenant_id,
                    review_id=rev.id,
                    settings=settings,
                    actor_user_id=principal.user_id,
                    tone=tone,
                    preferred_length=ResponseLength.MEDIUM,
                )

    await record_audit_event(
        session,
        action="bulk_automation.gbp_full_sync_completed",
        resource_type="integration",
        resource_id=str(integration.id),
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        request=request,
        details={
            "locations_synced": len(connected_locations),
            "reviews_created": total_created,
            "reviews_updated": total_updated,
            "classified_count": total_classified,
        },
    )
    await session.commit()

    primary_loc = (
        max(connected_locations, key=lambda item: int(item.review_total_count or 0))
        if connected_locations
        else None
    )
    active_payload = (
        await _serialize_location_buckets(
            session,
            tenant_id=principal.tenant_id,
            location=primary_loc,
            settings=settings,
        )
        if primary_loc is not None
        else None
    )
    return {
        "locations_synced": len(connected_locations),
        "reviews_created": total_created,
        "reviews_updated": total_updated,
        "classified_count": total_classified,
        "active": active_payload,
    }


@router.get(
    "/sample-template",
    summary="Download clean CSV template for bulk review upload",
)
async def download_bulk_csv_template() -> Response:
    csv_body = (
        "rating,reviewer_name,review_text,date,google_review_url\n"
        '1,Example Reviewer,"Paste your real 1-star review text here",2026-12-01,https://maps.google.com/\n'
    )
    return Response(
        content=csv_body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="reviewguard-bulk-upload-template.csv"'},
    )
