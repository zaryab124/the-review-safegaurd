"""Phase 7 — Review Analytics, Business Intelligence & Grounded AI Insights Engine.

Computes:
- Dashboard analytics (count, avg rating, distribution, growth, sentiment, policy violations,
  location comparison, response rate, avg response time, unresolved customer complaints)
- Advanced analytics (top complaints, product & service feedback extraction, satisfaction
  trends, emerging complaint detection, review similarity clusters, volume anomalies)
- Agency analytics (multi-client & multi-location comparisons, client-specific rollups)
- Grounded AI Insights (every recommendation strictly backed by actual review counts & IDs)
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any


@dataclass(frozen=True)
class AnalyticsReviewRecord:
    review_id: str
    location_id: str
    location_name: str
    client_id: str | None
    client_name: str | None
    rating: int
    sentiment: str  # positive | neutral | negative
    body: str
    published_at: datetime
    owner_reply_text: str | None = None
    owner_reply_updated_at: datetime | None = None
    primary_violation_category: str | None = None
    workflow_status: str = "new"


@dataclass(frozen=True)
class _ThemeSpec:
    theme_key: str
    label: str
    dimension: str  # "service" | "product"
    pattern: re.Pattern[str]
    insight_phrase_negative: str
    insight_phrase_positive: str


_THEMES: tuple[_ThemeSpec, ...] = (
    _ThemeSpec(
        theme_key="slow_delivery",
        label="Delivery & Shipping Speed",
        dimension="service",
        pattern=re.compile(
            r"\b(deliver(?:y|ed|ing)?|shipping|shipped|courier|package|parcel|arrived\s+late|on[\-\s]?time\s+delivery|env[ií]o|entrega|livraison|lieferung)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="slow or delayed delivery",
        insight_phrase_positive="fast, reliable delivery",
    ),
    _ThemeSpec(
        theme_key="staff_communication",
        label="Staff Communication & Hospitality",
        dimension="service",
        pattern=re.compile(
            r"\b(staff|team|communication|rude|friendly|helpful|reception|front\s+desk|server|waiter|manager|unprofessional|courteous|attentive|atenci[oó]n|kundenservice)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="staff communication",
        insight_phrase_positive="friendly and attentive staff communication",
    ),
    _ThemeSpec(
        theme_key="wait_time",
        label="Wait Times & Scheduling",
        dimension="service",
        pattern=re.compile(
            r"\b(wait(?:ed|ing)?|delay(?:ed)?|appointment|on\s+time|punctual|slow\s+service|queue|line|lento|demorado)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="long wait times and scheduling delays",
        insight_phrase_positive="prompt, on-time appointments",
    ),
    _ThemeSpec(
        theme_key="billing_pricing",
        label="Pricing & Billing Transparency",
        dimension="service",
        pattern=re.compile(
            r"\b(price|pricing|overpriced|overcharged|hidden\s+fee|billing|invoice|refund|expensive|transparent\s+pricing|value|caro|factura|teuer)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="pricing and billing transparency",
        insight_phrase_positive="fair and transparent pricing",
    ),
    _ThemeSpec(
        theme_key="product_quality",
        label="Product & Food Quality",
        dimension="product",
        pattern=re.compile(
            r"\b(product|quality|broken|defective|damaged|durable|craftsmanship|fresh|delicious|cold\s+food|stale|taste|materials|design|calidad|qualit[eé]|qualit[aä]t)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="product quality issues",
        insight_phrase_positive="product quality",
    ),
    _ThemeSpec(
        theme_key="cleanliness_facility",
        label="Cleanliness & Environment",
        dimension="product",
        pattern=re.compile(
            r"\b(clean|spotless|dirty|filthy|hygiene|hygienic|sanitized|ambiance|atmosphere|room\s+condition|sucio|limpio|sauber)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="facility cleanliness",
        insight_phrase_positive="cleanliness and spotless facilities",
    ),
    _ThemeSpec(
        theme_key="support_followup",
        label="Customer Support & Follow-Up",
        dimension="service",
        pattern=re.compile(
            r"\b(support|follow[\-\s]?up|callback|no\s+response|unresolved|ticket|ignored|called\s+back|resolved|responsive)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="unresponsive follow-up and unresolved issues",
        insight_phrase_positive="responsive customer support",
    ),
    _ThemeSpec(
        theme_key="order_accuracy",
        label="Order & Service Accuracy",
        dimension="product",
        pattern=re.compile(
            r"\b(wrong\s+order|missing\s+item|mistake|incorrect|accurate|exact|wrong\s+size|order\s+was\s+right)\b",
            re.IGNORECASE,
        ),
        insight_phrase_negative="order accuracy mistakes",
        insight_phrase_positive="order accuracy",
    ),
)

_VIOLATION_CATEGORIES = frozenset(
    {
        "POTENTIAL_FAKE_ENGAGEMENT",
        "POTENTIAL_SPAM",
        "POTENTIAL_COMPETITOR_CONFLICT",
        "POTENTIAL_CONFLICT_OF_INTEREST",
        "HARASSMENT_OR_THREATS",
        "HATE_OR_DISCRIMINATORY_CONTENT",
        "UNSUPPORTED_FACTUAL_ALLEGATION",
    }
)


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]{2,}", text.lower(), flags=re.UNICODE)


def _bigrams(tokens: list[str]) -> set[str]:
    if len(tokens) < 2:
        return set()
    return {f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)}


def _similarity(toks_a: list[str], toks_b: list[str]) -> float:
    if not toks_a or not toks_b:
        return 0.0
    set_a, set_b = set(toks_a), set(toks_b)
    jacc = len(set_a & set_b) / max(1, len(set_a | set_b))
    bi_a, bi_b = _bigrams(toks_a), _bigrams(toks_b)
    if bi_a and bi_b:
        dice = (2 * len(bi_a & bi_b)) / (len(bi_a) + len(bi_b))
        return round(0.5 * jacc + 0.5 * dice, 4)
    return round(jacc, 4)


def _is_unresolved_complaint(rec: AnalyticsReviewRecord) -> bool:
    has_reply = bool((rec.owner_reply_text or "").strip())
    if has_reply and rec.workflow_status in {"resolved", "dismissed"}:
        return False
    if rec.rating <= 2 and not has_reply:
        return True
    if rec.sentiment == "negative" and not has_reply:
        return True
    return bool(
        not has_reply
        and re.search(
            r"\b(still\s+waiting|unresolved|no\s+response|never\s+called\s+back|sin\s+respuesta)\b",
            rec.body,
            re.IGNORECASE,
        )
    )


def _detect_similarity_clusters(
    records: list[AnalyticsReviewRecord],
) -> list[dict[str, Any]]:
    """Group reviews with high textual similarity (>= 0.62) into anomaly clusters."""
    # Cap pairwise check to latest 150 non-empty reviews for fast bounded runtime
    candidates = [r for r in records if len(_tokens(r.body)) >= 5][:150]
    tokenized = [(r, _tokens(r.body)) for r in candidates]
    visited: set[int] = set()
    clusters: list[dict[str, Any]] = []

    for i in range(len(tokenized)):
        if i in visited:
            continue
        _rec_i, tok_i = tokenized[i]
        group_indices = [i]
        sims: list[float] = []
        for j in range(i + 1, len(tokenized)):
            if j in visited:
                continue
            _rec_j, tok_j = tokenized[j]
            sim = _similarity(tok_i, tok_j)
            if sim >= 0.62:
                group_indices.append(j)
                sims.append(sim)
        if len(group_indices) >= 2:
            for idx in group_indices:
                visited.add(idx)
            members = [tokenized[idx][0] for idx in group_indices]
            shared_trigrams: Counter[str] = Counter()
            for idx in group_indices:
                toks = tokenized[idx][1]
                for k in range(max(0, len(toks) - 2)):
                    shared_trigrams[" ".join(toks[k : k + 3])] += 1
            top_phrases = [
                phrase for phrase, cnt in shared_trigrams.most_common(4) if cnt >= 2
            ]
            clusters.append(
                {
                    "cluster_id": f"clu-{len(clusters) + 1:03d}",
                    "review_count": len(members),
                    "avg_similarity": round(sum(sims) / max(1, len(sims)), 3),
                    "affected_locations": sorted({m.location_name for m in members}),
                    "avg_rating": round(
                        sum(m.rating for m in members) / len(members), 2
                    ),
                    "shared_phrases": top_phrases,
                    "sample_excerpt": members[0].body[:160],
                    "review_ids": [m.review_id for m in members],
                }
            )
    clusters.sort(key=lambda c: (c["review_count"], c["avg_similarity"]), reverse=True)
    return clusters[:10]


def _detect_volume_anomalies(
    records: list[AnalyticsReviewRecord],
) -> list[dict[str, Any]]:
    """Detect sudden daily review-volume spikes via z-score & baseline multiplier."""
    if len(records) < 4:
        return []
    by_day: dict[str, list[AnalyticsReviewRecord]] = defaultdict(list)
    for r in records:
        by_day[_ensure_utc(r.published_at).strftime("%Y-%m-%d")].append(r)

    counts = [len(v) for v in by_day.values()]
    if len(counts) < 3:
        return []

    mean = sum(counts) / len(counts)
    variance = sum((c - mean) ** 2 for c in counts) / len(counts)
    std_dev = math.sqrt(variance)

    anomalies: list[dict[str, Any]] = []
    for day_key in sorted(by_day.keys()):
        day_revs = by_day[day_key]
        cnt = len(day_revs)
        z = round((cnt - mean) / std_dev, 2) if std_dev > 0 else 0.0
        ratio = round(cnt / mean, 2) if mean > 0 else 0.0
        if cnt >= 3 and (z >= 1.6 or ratio >= 2.2):
            neg_cnt = sum(1 for r in day_revs if r.sentiment == "negative" or r.rating <= 2)
            neg_pct = round((neg_cnt / cnt) * 100.0, 1)
            anomalies.append(
                {
                    "date": day_key,
                    "review_count": cnt,
                    "baseline_daily_avg": round(mean, 2),
                    "multiplier": ratio,
                    "z_score": z,
                    "negative_share_pct": neg_pct,
                    "affected_locations": sorted({r.location_name for r in day_revs}),
                    "severity": "high" if (z >= 2.2 or neg_pct >= 70.0) else "medium",
                    "review_ids": [r.review_id for r in day_revs],
                }
            )
    anomalies.sort(key=lambda a: a["date"], reverse=True)
    return anomalies


@dataclass
class _EntityAgg:
    entity_id: str
    entity_name: str
    parent_name: str | None = None
    review_count: int = 0
    rating_sum: int = 0
    positive_count: int = 0
    neutral_count: int = 0
    negative_count: int = 0
    violation_count: int = 0
    answered_count: int = 0
    unresolved_count: int = 0
    response_hours: list[float] = field(default_factory=list)
    location_ids: set[str] = field(default_factory=set)
    complaint_counts: Counter[str] = field(default_factory=Counter)

    def add(self, rec: AnalyticsReviewRecord) -> None:
        self.review_count += 1
        self.rating_sum += rec.rating
        self.location_ids.add(rec.location_id)
        if rec.sentiment == "positive":
            self.positive_count += 1
        elif rec.sentiment == "negative":
            self.negative_count += 1
        else:
            self.neutral_count += 1

        if rec.primary_violation_category in _VIOLATION_CATEGORIES:
            self.violation_count += 1

        if (rec.owner_reply_text or "").strip():
            self.answered_count += 1
            if rec.owner_reply_updated_at is not None:
                delta_h = (
                    _ensure_utc(rec.owner_reply_updated_at) - _ensure_utc(rec.published_at)
                ).total_seconds() / 3600.0
                self.response_hours.append(max(0.0, round(delta_h, 2)))

        if _is_unresolved_complaint(rec):
            self.unresolved_count += 1

        if rec.sentiment == "negative" or rec.rating <= 2:
            for theme in _THEMES:
                if theme.pattern.search(rec.body):
                    self.complaint_counts[theme.label] += 1

    def to_dict(self, *, prior_count: int | None = None) -> dict[str, Any]:
        avg_rating = round(self.rating_sum / self.review_count, 2) if self.review_count else 0.0
        pos_pct = (
            round((self.positive_count / self.review_count) * 100.0, 1)
            if self.review_count
            else 0.0
        )
        neg_pct = (
            round((self.negative_count / self.review_count) * 100.0, 1)
            if self.review_count
            else 0.0
        )
        resp_rate = (
            round((self.answered_count / self.review_count) * 100.0, 1)
            if self.review_count
            else 0.0
        )
        viol_rate = (
            round((self.violation_count / self.review_count) * 100.0, 1)
            if self.review_count
            else 0.0
        )
        avg_resp_h = (
            round(sum(self.response_hours) / len(self.response_hours), 2)
            if self.response_hours
            else None
        )
        top_complaint = (
            self.complaint_counts.most_common(1)[0][0]
            if self.complaint_counts
            else None
        )
        growth_pct: float | None = None
        if prior_count is not None:
            if prior_count > 0:
                growth_pct = round(((self.review_count - prior_count) / prior_count) * 100.0, 1)
            elif self.review_count > 0:
                growth_pct = 100.0
            else:
                growth_pct = 0.0

        out: dict[str, Any] = {
            "id": self.entity_id,
            "name": self.entity_name,
            "review_count": self.review_count,
            "average_rating": avg_rating,
            "positive_pct": pos_pct,
            "negative_pct": neg_pct,
            "policy_violation_count": self.violation_count,
            "policy_violation_rate_pct": viol_rate,
            "response_rate_pct": resp_rate,
            "average_response_time_hours": avg_resp_h,
            "unresolved_complaints": self.unresolved_count,
            "top_complaint": top_complaint,
        }
        if self.parent_name is not None:
            out["client_name"] = self.parent_name
        if prior_count is not None:
            out["location_count"] = len(self.location_ids)
            out["review_growth_pct"] = growth_pct
        return out


def compute_business_and_agency_analytics(
    *,
    current_records: list[AnalyticsReviewRecord],
    prior_records: list[AnalyticsReviewRecord],
    scope_label: str,
    start_date: datetime | None,
    end_date: datetime | None,
    location_filter_id: str | None = None,
    client_filter_id: str | None = None,
) -> dict[str, Any]:
    """Compute complete Phase 7 dashboard, advanced, agency analytics & grounded AI insights."""
    total = len(current_records)
    prior_total = len(prior_records)
    growth_delta = total - prior_total
    if prior_total > 0:
        growth_pct = round((growth_delta / prior_total) * 100.0, 1)
    elif total > 0:
        growth_pct = 100.0
    else:
        growth_pct = 0.0

    avg_rating = round(sum(r.rating for r in current_records) / total, 2) if total else 0.0

    # Rating distribution 1..5
    rating_counts = Counter(r.rating for r in current_records)
    rating_distribution = [
        {
            "stars": star,
            "count": rating_counts.get(star, 0),
            "percentage": round((rating_counts.get(star, 0) / total) * 100.0, 1)
            if total
            else 0.0,
        }
        for star in (5, 4, 3, 2, 1)
    ]

    # Sentiment distribution
    sent_counts = Counter(r.sentiment for r in current_records)
    sentiment_distribution = [
        {
            "sentiment": s,
            "count": sent_counts.get(s, 0),
            "percentage": round((sent_counts.get(s, 0) / total) * 100.0, 1)
            if total
            else 0.0,
        }
        for s in ("positive", "neutral", "negative")
    ]

    # Potential policy violation distribution
    viol_counts: Counter[str] = Counter()
    for r in current_records:
        if r.primary_violation_category in _VIOLATION_CATEGORIES:
            viol_counts[r.primary_violation_category] += 1
    total_violations = sum(viol_counts.values())
    policy_violation_distribution = [
        {
            "category": cat,
            "count": cnt,
            "percentage_of_reviews": round((cnt / total) * 100.0, 1) if total else 0.0,
        }
        for cat, cnt in viol_counts.most_common()
    ]

    # Response rate, avg response time & unresolved complaints
    answered_records = [r for r in current_records if (r.owner_reply_text or "").strip()]
    response_rate_pct = round((len(answered_records) / total) * 100.0, 1) if total else 0.0
    response_hours: list[float] = []
    for r in answered_records:
        if r.owner_reply_updated_at is not None:
            delta_h = (
                _ensure_utc(r.owner_reply_updated_at) - _ensure_utc(r.published_at)
            ).total_seconds() / 3600.0
            response_hours.append(max(0.0, round(delta_h, 2)))
    avg_response_time = (
        round(sum(response_hours) / len(response_hours), 2) if response_hours else None
    )
    med_response_time = (
        round(float(median(response_hours)), 2) if response_hours else None
    )

    unresolved_list = [r for r in current_records if _is_unresolved_complaint(r)]
    unresolved_list.sort(key=lambda r: _ensure_utc(r.published_at))

    # Location & Client Comparisons
    loc_aggs: dict[str, _EntityAgg] = {}
    client_aggs: dict[str, _EntityAgg] = {}
    prior_by_client: Counter[str] = Counter()
    for pr in prior_records:
        if pr.client_id:
            prior_by_client[pr.client_id] += 1

    for r in current_records:
        if r.location_id not in loc_aggs:
            loc_aggs[r.location_id] = _EntityAgg(
                entity_id=r.location_id,
                entity_name=r.location_name,
                parent_name=r.client_name,
            )
        loc_aggs[r.location_id].add(r)

        if r.client_id and r.client_name:
            if r.client_id not in client_aggs:
                client_aggs[r.client_id] = _EntityAgg(
                    entity_id=r.client_id,
                    entity_name=r.client_name,
                )
            client_aggs[r.client_id].add(r)

    location_comparison = sorted(
        [agg.to_dict() for agg in loc_aggs.values()],
        key=lambda x: (-x["review_count"], -x["average_rating"]),
    )
    client_comparison = sorted(
        [
            agg.to_dict(prior_count=prior_by_client.get(cid, 0))
            for cid, agg in client_aggs.items()
        ],
        key=lambda x: (-x["review_count"], -x["average_rating"]),
    )

    # Advanced Analytics: Theme Extraction (Complaints + Product vs Service Feedback)
    neg_records = [r for r in current_records if r.sentiment == "negative" or r.rating <= 2]
    neg_total = len(neg_records)

    # Split current window at midpoint for emerging complaint & positive momentum detection
    if current_records:
        sorted_by_time = sorted(current_records, key=lambda r: _ensure_utc(r.published_at))
        t_min = _ensure_utc(sorted_by_time[0].published_at)
        t_max = _ensure_utc(sorted_by_time[-1].published_at)
        midpoint = t_min + (t_max - t_min) / 2
    else:
        midpoint = datetime.now(UTC)

    top_complaints: list[dict[str, Any]] = []
    emerging_complaints: list[dict[str, Any]] = []
    product_service_feedback: list[dict[str, Any]] = []
    rising_positive_themes: list[tuple[_ThemeSpec, int, int, float, list[str]]] = []

    for theme in _THEMES:
        neg_matches = [r for r in neg_records if theme.pattern.search(r.body)]
        pos_matches = [
            r
            for r in current_records
            if (r.sentiment == "positive" or r.rating >= 4) and theme.pattern.search(r.body)
        ]

        if neg_matches:
            affected_locs = sorted({r.location_name for r in neg_matches})
            top_complaints.append(
                {
                    "theme_key": theme.theme_key,
                    "label": theme.label,
                    "dimension": theme.dimension,
                    "mention_count": len(neg_matches),
                    "share_of_negative_pct": round((len(neg_matches) / max(1, neg_total)) * 100.0, 1),
                    "affected_locations": affected_locs,
                    "supporting_review_ids": [r.review_id for r in neg_matches[:10]],
                }
            )

            # Emerging detection: compare recent half vs earlier half
            recent_neg = [r for r in neg_matches if _ensure_utc(r.published_at) > midpoint]
            earlier_neg = [r for r in neg_matches if _ensure_utc(r.published_at) <= midpoint]
            if len(recent_neg) >= 2 and len(recent_neg) > len(earlier_neg):
                delta_pct = (
                    round(((len(recent_neg) - len(earlier_neg)) / len(earlier_neg)) * 100.0, 1)
                    if earlier_neg
                    else 100.0
                )
                if delta_pct >= 25.0:
                    emerging_complaints.append(
                        {
                            "theme_key": theme.theme_key,
                            "label": theme.label,
                            "recent_mentions": len(recent_neg),
                            "earlier_mentions": len(earlier_neg),
                            "trend_delta_pct": delta_pct,
                            "affected_locations": sorted({r.location_name for r in recent_neg}),
                            "supporting_review_ids": [r.review_id for r in recent_neg[:10]],
                        }
                    )

        if pos_matches:
            recent_pos = [r for r in pos_matches if _ensure_utc(r.published_at) > midpoint]
            earlier_pos = [r for r in pos_matches if _ensure_utc(r.published_at) <= midpoint]
            if len(recent_pos) >= 2 and len(recent_pos) >= len(earlier_pos):
                p_delta = (
                    round(((len(recent_pos) - len(earlier_pos)) / len(earlier_pos)) * 100.0, 1)
                    if earlier_pos
                    else 100.0
                )
                rising_positive_themes.append(
                    (theme, len(pos_matches), len(recent_pos), p_delta, [r.review_id for r in pos_matches[:10]])
                )

        if neg_matches or pos_matches:
            total_mentions = len(pos_matches) + len(neg_matches)
            net_sat = round((len(pos_matches) / total_mentions) * 100.0, 1)
            product_service_feedback.append(
                {
                    "theme_key": theme.theme_key,
                    "label": theme.label,
                    "dimension": theme.dimension,
                    "positive_mentions": len(pos_matches),
                    "negative_mentions": len(neg_matches),
                    "total_mentions": total_mentions,
                    "net_satisfaction_pct": net_sat,
                }
            )

    top_complaints.sort(key=lambda c: c["mention_count"], reverse=True)
    emerging_complaints.sort(
        key=lambda c: (c["recent_mentions"], c["trend_delta_pct"]), reverse=True
    )
    product_service_feedback.sort(key=lambda f: f["total_mentions"], reverse=True)

    # Customer satisfaction trends & volume anomalies
    volume_anomalies = _detect_volume_anomalies(current_records)
    anomaly_dates = {a["date"] for a in volume_anomalies}
    similarity_clusters = _detect_similarity_clusters(current_records)

    # Group satisfaction trends by day (or week if > 45 days)
    by_bucket: dict[str, list[AnalyticsReviewRecord]] = defaultdict(list)
    use_weekly = False
    if current_records:
        span_days = (
            _ensure_utc(max(r.published_at for r in current_records))
            - _ensure_utc(min(r.published_at for r in current_records))
        ).days
        use_weekly = span_days > 45

    for r in current_records:
        dt = _ensure_utc(r.published_at)
        if use_weekly:
            week_start = dt - timedelta(days=dt.weekday())
            key = week_start.strftime("%Y-%m-%d")
        else:
            key = dt.strftime("%Y-%m-%d")
        by_bucket[key].append(r)

    satisfaction_trends = []
    for bucket_key in sorted(by_bucket.keys()):
        items = by_bucket[bucket_key]
        cnt = len(items)
        pos_c = sum(1 for r in items if r.sentiment == "positive")
        neg_c = sum(1 for r in items if r.sentiment == "negative")
        ans_c = sum(1 for r in items if (r.owner_reply_text or "").strip())
        bucket_has_anomaly = any(
            _ensure_utc(r.published_at).strftime("%Y-%m-%d") in anomaly_dates for r in items
        )
        satisfaction_trends.append(
            {
                "period": bucket_key,
                "review_count": cnt,
                "average_rating": round(sum(r.rating for r in items) / cnt, 2),
                "positive_pct": round((pos_c / cnt) * 100.0, 1),
                "negative_pct": round((neg_c / cnt) * 100.0, 1),
                "response_rate_pct": round((ans_c / cnt) * 100.0, 1),
                "is_volume_anomaly": bucket_has_anomaly,
            }
        )

    # Grounded AI Insights — strictly derived from actual review counts & IDs (zero hallucination!)
    ai_insights: list[dict[str, Any]] = []
    theme_by_key = {t.theme_key: t for t in _THEMES}

    # 1. Top recurring complaint insight
    for comp in top_complaints[:2]:
        spec = theme_by_key[comp["theme_key"]]
        locs = comp["affected_locations"]
        if len(locs) >= 2:
            summary = (
                f"Several locations ({', '.join(locs[:3])}) receive recurring complaints about "
                f"{spec.insight_phrase_negative} ({comp['mention_count']} mentions, "
                f"{comp['share_of_negative_pct']}% of negative reviews)."
            )
        else:
            summary = (
                f"Customers frequently mention {spec.insight_phrase_negative} "
                f"({comp['mention_count']} mentions across {comp['share_of_negative_pct']}% of negative reviews)."
            )
        ai_insights.append(
            {
                "insight_id": f"ins-comp-{comp['theme_key']}",
                "category": "recurring_complaint",
                "severity": "high" if comp["share_of_negative_pct"] >= 30.0 else "medium",
                "summary": summary,
                "recommended_action": (
                    f"Audit operational SOPs for {comp['label'].lower()} across affected location(s) "
                    "and prioritize owner follow-up on unresolved negative reviews."
                ),
                "supporting_review_count": comp["mention_count"],
                "supporting_review_ids": comp["supporting_review_ids"],
                "affected_locations": locs,
            }
        )

    # 2. Emerging complaint trend insight
    if emerging_complaints:
        em = emerging_complaints[0]
        spec = theme_by_key[em["theme_key"]]
        ai_insights.append(
            {
                "insight_id": f"ins-emerg-{em['theme_key']}",
                "category": "emerging_complaint",
                "severity": "high",
                "summary": (
                    f"Emerging complaint detected: mentions of {spec.insight_phrase_negative} "
                    f"increased +{em['trend_delta_pct']}% in the recent half of the period "
                    f"({em['recent_mentions']} recent vs {em['earlier_mentions']} earlier)."
                ),
                "recommended_action": (
                    f"Investigate recent process changes impacting {em['label'].lower()} "
                    f"at {', '.join(em['affected_locations'][:3])}."
                ),
                "supporting_review_count": em["recent_mentions"],
                "supporting_review_ids": em["supporting_review_ids"],
                "affected_locations": em["affected_locations"],
            }
        )

    # 3. Positive momentum insight
    if rising_positive_themes:
        rising_positive_themes.sort(key=lambda item: (item[1], item[3]), reverse=True)
        spec, p_total, _p_rec, p_delta, p_ids = rising_positive_themes[0]
        ai_insights.append(
            {
                "insight_id": f"ins-pos-{spec.theme_key}",
                "category": "positive_strength",
                "severity": "positive",
                "summary": (
                    f"Positive feedback increasingly mentions {spec.insight_phrase_positive} "
                    f"({p_total} positive mentions, +{p_delta}% recent momentum)."
                ),
                "recommended_action": (
                    f"Highlight {spec.insight_phrase_positive} in customer communications and "
                    "recognize high-performing location teams."
                ),
                "supporting_review_count": p_total,
                "supporting_review_ids": p_ids,
                "affected_locations": sorted({r.location_name for r in current_records if r.review_id in set(p_ids)}),
            }
        )

    # 4. Sudden volume anomaly insight
    if volume_anomalies:
        anom = volume_anomalies[0]
        ai_insights.append(
            {
                "insight_id": f"ins-anom-{anom['date']}",
                "category": "volume_anomaly",
                "severity": anom["severity"],
                "summary": (
                    f"Sudden review-volume spike detected on {anom['date']}: {anom['review_count']} "
                    f"reviews ({anom['multiplier']}x the {anom['baseline_daily_avg']}/day baseline, "
                    f"{anom['negative_share_pct']}% negative)."
                ),
                "recommended_action": (
                    "Inspect reviews from this date in AI Intelligence to distinguish an operational "
                    "incident from coordinated suspicious review activity."
                ),
                "supporting_review_count": anom["review_count"],
                "supporting_review_ids": anom["review_ids"],
                "affected_locations": anom["affected_locations"],
            }
        )

    # 5. Similarity cluster insight
    if similarity_clusters:
        clu = similarity_clusters[0]
        ai_insights.append(
            {
                "insight_id": f"ins-cluster-{clu['cluster_id']}",
                "category": "similarity_cluster",
                "severity": "high",
                "summary": (
                    f"Review similarity cluster detected across {clu['review_count']} reviews "
                    f"(avg similarity {int(clu['avg_similarity'] * 100)}%) affecting "
                    f"{', '.join(clu['affected_locations'][:3])}."
                ),
                "recommended_action": (
                    "Review clustered posts in the AI Reporting Center to verify whether policy "
                    "evidence warrants manual review."
                ),
                "supporting_review_count": clu["review_count"],
                "supporting_review_ids": clu["review_ids"],
                "affected_locations": clu["affected_locations"],
            }
        )

    return {
        "scope_label": scope_label,
        "filters": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "location_id": location_filter_id,
            "client_id": client_filter_id,
        },
        "dashboard": {
            "total_review_count": total,
            "average_rating": avg_rating,
            "rating_distribution": rating_distribution,
            "review_growth": {
                "current_period_count": total,
                "prior_period_count": prior_total,
                "delta": growth_delta,
                "growth_pct": growth_pct,
            },
            "sentiment_distribution": sentiment_distribution,
            "potential_policy_violations_total": total_violations,
            "policy_violation_distribution": policy_violation_distribution,
            "response_rate_pct": response_rate_pct,
            "average_response_time_hours": avg_response_time,
            "median_response_time_hours": med_response_time,
            "unresolved_customer_complaints_count": len(unresolved_list),
            "unresolved_customer_complaints": [
                {
                    "review_id": r.review_id,
                    "location_name": r.location_name,
                    "client_name": r.client_name,
                    "rating": r.rating,
                    "sentiment": r.sentiment,
                    "published_at": _ensure_utc(r.published_at).isoformat(),
                    "excerpt": r.body[:160],
                }
                for r in unresolved_list[:10]
            ],
        },
        "advanced": {
            "frequently_mentioned_complaints": top_complaints,
            "product_and_service_feedback": product_service_feedback,
            "customer_satisfaction_trends": satisfaction_trends,
            "emerging_complaints": emerging_complaints,
            "review_similarity_clusters": similarity_clusters,
            "volume_anomalies": volume_anomalies,
            "location_comparison": location_comparison,
            "business_performance": {
                "active_locations": len(loc_aggs),
                "active_clients": len(client_aggs),
                "total_reviews": total,
                "average_rating": avg_rating,
                "response_rate_pct": response_rate_pct,
                "violation_rate_pct": round((total_violations / total) * 100.0, 1)
                if total
                else 0.0,
            },
        },
        "agency": {
            "client_comparison": client_comparison,
            "location_comparison": location_comparison,
        },
        "ai_insights": ai_insights,
        "generated_at": datetime.now(UTC).isoformat(),
    }
