"""Phase 4 — Multi-Industry, Multi-Language Evaluation & Quality Gate Suite.

Computes:
- Precision, Recall, F1 Score
- False-Positive Rate (FPR) & False-Negative Rate (FNR)
- Overall & Per-Category Accuracy
- Calibration Quality: Expected Calibration Error (ECE) & Brier Score
- Configurable Quality Gate that blocks automatic PREPARE_REPORT until thresholds pass
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, Field

from .contracts import (
    VIOLATION_CATEGORIES,
    AuthorizedBusinessRecord,
    AuthorizedEvidenceInput,
    ClassificationCategory,
    PeerReviewSnippet,
    RecommendedAction,
    ReviewAnalysisInput,
)
from .pipeline import AiReviewIntelligenceEngine
from .prompts import DEFAULT_PROMPT_VERSION

DEFAULT_DATASET_PATH = Path(__file__).with_name("eval_dataset.json")
EVAL_TENANT_UUID = UUID("00000000-0000-0000-0000-00000000e4a1")


class EvaluationCase(BaseModel):
    case_id: str
    industry: str
    language: str
    rating: int = Field(ge=1, le=5)
    reviewer_display_name: str | None = None
    review_text: str
    expected_primary: ClassificationCategory
    expected_secondary: list[ClassificationCategory] = Field(default_factory=list)
    business_records: list[AuthorizedBusinessRecord] = Field(default_factory=list)
    verified_evidence: list[AuthorizedEvidenceInput] = Field(default_factory=list)
    peer_reviews: list[PeerReviewSnippet] = Field(default_factory=list)


class EvaluationDataset(BaseModel):
    dataset_version: str
    description: str
    cases: list[EvaluationCase]


class EvaluationThresholds(BaseModel):
    """Configurable quality thresholds that MUST pass before enabling auto PREPARE_REPORT."""

    min_precision: float = Field(default=0.85, ge=0.0, le=1.0)
    min_recall: float = Field(default=0.85, ge=0.0, le=1.0)
    max_false_positive_rate: float = Field(default=0.10, ge=0.0, le=1.0)
    max_false_negative_rate: float = Field(default=0.15, ge=0.0, le=1.0)
    min_category_accuracy: float = Field(default=0.85, ge=0.0, le=1.0)
    max_expected_calibration_error: float = Field(default=0.18, ge=0.0, le=1.0)
    max_brier_score: float = Field(default=0.20, ge=0.0, le=1.0)


class CategoryMetrics(BaseModel):
    category: ClassificationCategory
    support: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float
    recall: float
    accuracy: float


class CalibrationBin(BaseModel):
    bin_label: str
    count: int
    avg_predicted_probability: float
    empirical_violation_rate: float


class EvaluationCaseOutcome(BaseModel):
    case_id: str
    industry: str
    language: str
    detected_language: str
    expected_primary: ClassificationCategory
    predicted_primary: ClassificationCategory
    predicted_secondary: list[ClassificationCategory] = Field(default_factory=list)
    expected_is_violation: bool
    predicted_is_violation: bool
    violation_likelihood: int
    evidence_strength: int
    model_confidence: int
    matched_primary: bool
    recommended_action: RecommendedAction


class EvaluationReport(BaseModel):
    dataset_version: str
    prompt_version: str
    model_name: str
    adapter_mode: str
    sample_count: int
    industries_covered: list[str]
    languages_covered: list[str]
    precision: float
    recall: float
    f1_score: float
    false_positive_rate: float
    false_negative_rate: float
    category_accuracy: float
    expected_calibration_error: float
    brier_score: float
    calibration_bins: list[CalibrationBin]
    category_breakdown: list[CategoryMetrics]
    thresholds: EvaluationThresholds
    gate_passed: bool
    failed_gates: list[str] = Field(default_factory=list)
    false_positive_cases: list[str] = Field(default_factory=list)
    false_negative_cases: list[str] = Field(default_factory=list)
    case_outcomes: list[EvaluationCaseOutcome] = Field(default_factory=list)
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def load_evaluation_dataset(path: Path | None = None) -> EvaluationDataset:
    target = path or DEFAULT_DATASET_PATH
    raw = json.loads(target.read_text(encoding="utf-8"))
    return EvaluationDataset.model_validate(raw)


def _compute_calibration(
    probs_and_labels: list[tuple[float, float]], num_bins: int = 5
) -> tuple[float, float, list[CalibrationBin]]:
    n = len(probs_and_labels)
    if n == 0:
        return 0.0, 0.0, []

    brier = sum((p - y) ** 2 for p, y in probs_and_labels) / n
    bins: list[CalibrationBin] = []
    ece = 0.0
    step = 1.0 / num_bins
    for idx in range(num_bins):
        low = idx * step
        high = (idx + 1) * step
        bucket = [
            (p, y)
            for p, y in probs_and_labels
            if (low <= p < high) or (idx == num_bins - 1 and low <= p <= high)
        ]
        label = f"{int(low * 100)}-{int(high * 100)}%"
        if not bucket:
            bins.append(
                CalibrationBin(
                    bin_label=label,
                    count=0,
                    avg_predicted_probability=0.0,
                    empirical_violation_rate=0.0,
                )
            )
            continue
        avg_p = sum(p for p, _ in bucket) / len(bucket)
        avg_y = sum(y for _, y in bucket) / len(bucket)
        ece += (len(bucket) / n) * abs(avg_p - avg_y)
        bins.append(
            CalibrationBin(
                bin_label=label,
                count=len(bucket),
                avg_predicted_probability=round(avg_p, 4),
                empirical_violation_rate=round(avg_y, 4),
            )
        )
    return round(ece, 4), round(brier, 4), bins


async def run_evaluation_suite(
    engine: AiReviewIntelligenceEngine,
    *,
    dataset: EvaluationDataset | None = None,
    thresholds: EvaluationThresholds | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> EvaluationReport:
    """Evaluate the AI engine on the labeled multi-industry/multi-language dataset."""
    ds = dataset or load_evaluation_dataset()
    th = thresholds or EvaluationThresholds()

    tp = fp = tn = fn = 0
    exact_matches = 0
    probs_and_labels: list[tuple[float, float]] = []
    outcomes: list[EvaluationCaseOutcome] = []

    cat_tp: dict[ClassificationCategory, int] = {c: 0 for c in ClassificationCategory}
    cat_fp: dict[ClassificationCategory, int] = {c: 0 for c in ClassificationCategory}
    cat_fn: dict[ClassificationCategory, int] = {c: 0 for c in ClassificationCategory}
    cat_support: dict[ClassificationCategory, int] = {c: 0 for c in ClassificationCategory}

    for case in ds.cases:
        req = ReviewAnalysisInput(
            tenant_id=EVAL_TENANT_UUID,
            review_id=case.case_id,
            business_industry=case.industry,
            rating=case.rating,
            review_text=case.review_text,
            reviewer_display_name=case.reviewer_display_name,
            business_records=case.business_records,
            verified_evidence=case.verified_evidence,
            peer_reviews=case.peer_reviews,
            prompt_version=prompt_version,
            auto_report_gate_passed=True,
        )
        res = await engine.analyze(req)

        exp_viol = case.expected_primary in VIOLATION_CATEGORIES
        pred_viol = res.primary_classification in VIOLATION_CATEGORIES

        if exp_viol and pred_viol:
            tp += 1
        elif not exp_viol and pred_viol:
            fp += 1
        elif not exp_viol and not pred_viol:
            tn += 1
        else:
            fn += 1

        matched_primary = res.primary_classification == case.expected_primary
        if matched_primary:
            exact_matches += 1

        cat_support[case.expected_primary] += 1
        if matched_primary:
            cat_tp[case.expected_primary] += 1
        else:
            cat_fn[case.expected_primary] += 1
            cat_fp[res.primary_classification] += 1

        probs_and_labels.append((res.scores.violation_likelihood / 100.0, 1.0 if exp_viol else 0.0))
        outcomes.append(
            EvaluationCaseOutcome(
                case_id=case.case_id,
                industry=case.industry,
                language=case.language,
                detected_language=res.stage1_language.detected_language,
                expected_primary=case.expected_primary,
                predicted_primary=res.primary_classification,
                predicted_secondary=res.secondary_classifications,
                expected_is_violation=exp_viol,
                predicted_is_violation=pred_viol,
                violation_likelihood=res.scores.violation_likelihood,
                evidence_strength=res.scores.evidence_strength,
                model_confidence=res.scores.model_confidence,
                matched_primary=matched_primary,
                recommended_action=res.recommended_action,
            )
        )

    total = len(ds.cases)
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else 1.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else 1.0
    f1 = (
        round((2 * precision * recall) / (precision + recall), 4)
        if (precision + recall) > 0
        else 0.0
    )
    fpr = round(fp / (fp + tn), 4) if (fp + tn) > 0 else 0.0
    fnr = round(fn / (fn + tp), 4) if (fn + tp) > 0 else 0.0
    category_accuracy = round(exact_matches / total, 4) if total > 0 else 0.0
    ece, brier, cal_bins = _compute_calibration(probs_and_labels)

    breakdown: list[CategoryMetrics] = []
    for cat in ClassificationCategory:
        c_tp = cat_tp[cat]
        c_fp = cat_fp[cat]
        c_fn = cat_fn[cat]
        c_sup = cat_support[cat]
        c_tn = total - c_tp - c_fp - c_fn
        c_prec = round(c_tp / (c_tp + c_fp), 4) if (c_tp + c_fp) > 0 else 1.0
        c_rec = round(c_tp / (c_tp + c_fn), 4) if (c_tp + c_fn) > 0 else 1.0
        c_acc = round((c_tp + c_tn) / total, 4) if total > 0 else 1.0
        breakdown.append(
            CategoryMetrics(
                category=cat,
                support=c_sup,
                true_positives=c_tp,
                false_positives=c_fp,
                false_negatives=c_fn,
                precision=c_prec,
                recall=c_rec,
                accuracy=c_acc,
            )
        )

    failed_gates: list[str] = []
    if precision < th.min_precision:
        failed_gates.append(f"precision {precision:.4f} < {th.min_precision:.4f}")
    if recall < th.min_recall:
        failed_gates.append(f"recall {recall:.4f} < {th.min_recall:.4f}")
    if fpr > th.max_false_positive_rate:
        failed_gates.append(f"false_positive_rate {fpr:.4f} > {th.max_false_positive_rate:.4f}")
    if fnr > th.max_false_negative_rate:
        failed_gates.append(f"false_negative_rate {fnr:.4f} > {th.max_false_negative_rate:.4f}")
    if category_accuracy < th.min_category_accuracy:
        failed_gates.append(
            f"category_accuracy {category_accuracy:.4f} < {th.min_category_accuracy:.4f}"
        )
    if ece > th.max_expected_calibration_error:
        failed_gates.append(
            f"expected_calibration_error {ece:.4f} > {th.max_expected_calibration_error:.4f}"
        )
    if brier > th.max_brier_score:
        failed_gates.append(f"brier_score {brier:.4f} > {th.max_brier_score:.4f}")

    fp_case_ids = [
        o.case_id
        for o in outcomes
        if (not o.expected_is_violation) and o.predicted_is_violation
    ]
    fn_case_ids = [
        o.case_id
        for o in outcomes
        if o.expected_is_violation and (not o.predicted_is_violation)
    ]

    return EvaluationReport(
        dataset_version=ds.dataset_version,
        prompt_version=prompt_version,
        model_name=engine.model_name,
        adapter_mode=engine.mode,
        sample_count=total,
        industries_covered=sorted({c.industry for c in ds.cases}),
        languages_covered=sorted({c.language for c in ds.cases}),
        precision=precision,
        recall=recall,
        f1_score=f1,
        false_positive_rate=fpr,
        false_negative_rate=fnr,
        category_accuracy=category_accuracy,
        expected_calibration_error=ece,
        brier_score=brier,
        calibration_bins=cal_bins,
        category_breakdown=breakdown,
        thresholds=th,
        gate_passed=len(failed_gates) == 0,
        failed_gates=failed_gates,
        false_positive_cases=fp_case_ids,
        false_negative_cases=fn_case_ids,
        case_outcomes=outcomes,
    )
