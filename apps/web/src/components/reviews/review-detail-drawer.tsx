"use client";

import * as React from "react";
import {
  AlertTriangle,
  BookOpen,
  Brain,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  MapPin,
  Star
} from "lucide-react";

import type {
  EvidenceStatus,
  ReviewRecord,
  ReviewWorkflowStatus
} from "@reviewguard/shared-types";
import {
  Badge,
  Button,
  ConfirmDialog,
  Drawer,
  Separator,
  useToast
} from "@reviewguard/ui";

import {
  formatClassificationLabel,
  formatDateTimeShort,
  formatEvidenceLabel,
  formatPlatformLabel,
  formatWorkflowStatusLabel,
  sentimentVariant,
  severityVariant,
  workflowStatusVariant
} from "@/lib/format";

interface ReviewDetailDrawerProps {
  review: ReviewRecord | null;
  open: boolean;
  onClose: () => void;
  onStatusUpdate: (
    reviewId: string,
    reviewStatus: ReviewWorkflowStatus,
    evidenceStatus?: EvidenceStatus
  ) => Promise<void>;
}

export function ReviewDetailDrawer({
  review,
  open,
  onClose,
  onStatusUpdate
}: ReviewDetailDrawerProps) {
  const { toast } = useToast();
  const [pendingAction, setPendingAction] = React.useState<{
    title: string;
    description: string;
    confirmLabel: string;
    variant: "default" | "destructive";
    nextStatus: ReviewWorkflowStatus;
    nextEvidence?: EvidenceStatus;
  } | null>(null);
  const [submitting, setSubmitting] = React.useState(false);

  if (!review) return null;

  const executePending = async () => {
    if (!pendingAction) return;
    setSubmitting(true);
    try {
      await onStatusUpdate(
        review.id,
        pendingAction.nextStatus,
        pendingAction.nextEvidence
      );
      toast({
        title: "Review workflow updated",
        description: `${review.id} moved to "${formatWorkflowStatusLabel(pendingAction.nextStatus)}".`,
        variant: "success"
      });
      setPendingAction(null);
    } catch (err) {
      toast({
        title: "Update failed",
        description:
          err instanceof Error ? err.message : "Could not update review status.",
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <Drawer
        open={open}
        onClose={onClose}
        title={`Review ${review.id} — ${review.reviewer_name}`}
        subtitle={`${formatPlatformLabel(review.platform)} • ${review.location_name} • ${formatDateTimeShort(review.published_at)}`}
        headerActions={
          <Badge variant={workflowStatusVariant(review.review_status)}>
            {formatWorkflowStatusLabel(review.review_status)}
          </Badge>
        }
        footer={
          <>
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                setPendingAction({
                  title: "Dismiss Policy Flag?",
                  description:
                    "This marks the review as dismissed from policy enforcement and keeps it in normal customer monitoring.",
                  confirmLabel: "Dismiss Flag",
                  variant: "destructive",
                  nextStatus: "dismissed"
                })
              }
            >
              Dismiss Flag
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                setPendingAction({
                  title: "Mark Evidence Verified & Queue for Approval?",
                  description:
                    "Moves this review into the Reporting Center approval queue so an authorized operator can review and sign off.",
                  confirmLabel: "Queue for Approval",
                  variant: "default",
                  nextStatus: "awaiting_approval",
                  nextEvidence: "verified"
                })
              }
            >
              Queue for Approval
            </Button>
            <Button
              size="sm"
              onClick={() =>
                setPendingAction({
                  title: "Approve & Submit Under Review?",
                  description:
                    "Confirms human approval of the evidence dossier and advances this report to platform moderation tracking.",
                  confirmLabel: "Approve Report",
                  variant: "default",
                  nextStatus: "under_review",
                  nextEvidence: "verified"
                })
              }
            >
              Approve Report
            </Button>
          </>
        }
      >
        <div className="space-y-6">
          {/* 1. Original Review */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <FileText className="h-3.5 w-3.5" />
                Original Review
              </h3>
              <div className="flex items-center gap-2">
                <Badge variant={sentimentVariant(review.sentiment)}>
                  {review.sentiment}
                </Badge>
                <span className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-0.5 font-mono text-xs font-semibold">
                  <Star className="h-3 w-3 fill-amber-500 text-amber-500" />
                  {review.rating}.0
                </span>
              </div>
            </div>

            <div className="rounded-lg border border-border bg-muted/25 p-4">
              <p className="text-sm leading-relaxed text-foreground">
                &ldquo;{review.content}&rdquo;
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                <span className="font-medium text-foreground">
                  {review.reviewer_name}
                </span>
                <span>{review.reviewer_profile_note}</span>
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3 w-3" />
                  {review.location_name}
                </span>
              </div>
            </div>
          </section>

          <Separator />

          {/* 2. AI Findings */}
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <Brain className="h-3.5 w-3.5" />
                AI Findings
              </h3>
              <div className="flex items-center gap-1.5">
                <Badge variant={severityVariant(review.ai_findings.severity)}>
                  {review.ai_findings.severity} severity
                </Badge>
                <Badge variant="outline" className="font-mono text-[10px]">
                  {review.ai_findings.model_name}
                </Badge>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="rounded-lg border border-border p-3">
                <p className="text-[11px] text-muted-foreground">Suspicion</p>
                <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums">
                  {Math.round(review.ai_findings.suspicion_score * 100)}%
                </p>
              </div>
              <div className="rounded-lg border border-border p-3">
                <p className="text-[11px] text-muted-foreground">Confidence</p>
                <p className="mt-0.5 font-mono text-lg font-semibold tabular-nums">
                  {Math.round(review.ai_findings.confidence * 100)}%
                </p>
              </div>
              <div className="rounded-lg border border-border p-3">
                <p className="text-[11px] text-muted-foreground">Classification</p>
                <p className="mt-1 truncate text-xs font-semibold">
                  {formatClassificationLabel(review.ai_findings.primary_category)}
                </p>
              </div>
            </div>

            <p className="text-sm leading-relaxed text-muted-foreground">
              {review.ai_findings.summary}
            </p>

            <ul className="space-y-1.5 text-xs">
              {review.ai_findings.signals.map((signal) => (
                <li
                  key={signal}
                  className="flex items-start gap-2 rounded-md border border-border bg-muted/20 px-3 py-2"
                >
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-amber-400" />
                  <span>{signal}</span>
                </li>
              ))}
            </ul>
          </section>

          <Separator />

          {/* 3. Supporting Evidence */}
          <section className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                <ClipboardCheck className="h-3.5 w-3.5" />
                Supporting Evidence ({review.evidence_items.length})
              </h3>
              <Badge variant="outline">
                {formatEvidenceLabel(review.evidence_status)}
              </Badge>
            </div>

            {review.evidence_items.length > 0 ? (
              <div className="space-y-2">
                {review.evidence_items.map((ev) => (
                  <div
                    key={ev.id}
                    className="rounded-lg border border-border p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-foreground">
                        {ev.title}
                      </span>
                      <Badge
                        variant={
                          ev.status === "verified"
                            ? "success"
                            : ev.status === "pending"
                              ? "warning"
                              : "destructive"
                        }
                      >
                        {ev.status}
                      </Badge>
                    </div>
                    <p className="mt-1 text-muted-foreground">{ev.summary}</p>
                    <p className="mt-1.5 font-mono text-[10px] text-muted-foreground">
                      type: {ev.evidence_type} • captured {formatDateTimeShort(ev.captured_at)}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="rounded-lg border border-dashed border-border p-3 text-xs text-muted-foreground">
                No violation evidence required for this review. Route to Response Studio
                for customer feedback management.
              </p>
            )}
          </section>

          <Separator />

          {/* 4. Policy References */}
          <section className="space-y-3">
            <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <BookOpen className="h-3.5 w-3.5" />
              Policy References
            </h3>
            {review.policy_references.length > 0 ? (
              <div className="space-y-2">
                {review.policy_references.map((ref) => (
                  <div
                    key={ref.code}
                    className="rounded-lg border border-border bg-muted/20 p-3 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <Badge variant="outline" className="font-mono text-[10px]">
                        {ref.code}
                      </Badge>
                      <span className="font-semibold">{ref.title}</span>
                    </div>
                    <p className="mt-1.5 text-muted-foreground">{ref.excerpt}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">
                No platform policy clauses violated.
              </p>
            )}
          </section>

          <Separator />

          {/* 5. Recommended Next Steps */}
          <section className="space-y-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Recommended Next Steps
            </h3>
            <ul className="space-y-1.5 text-xs">
              {review.recommended_next_steps.map((step) => (
                <li key={step} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                  <span>{step}</span>
                </li>
              ))}
            </ul>
          </section>

          {/* 6. Suggested Response */}
          <section className="space-y-2 rounded-lg border border-border bg-muted/20 p-3.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold">
                Suggested Policy-Safe Public Response
              </span>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 text-xs"
                onClick={() => {
                  void navigator.clipboard?.writeText(review.suggested_response);
                  toast({
                    title: "Response copied",
                    description: "Draft copied to clipboard.",
                    variant: "success"
                  });
                }}
              >
                Copy Draft
              </Button>
            </div>
            <p className="text-xs leading-relaxed text-muted-foreground">
              {review.suggested_response}
            </p>
          </section>
        </div>
      </Drawer>

      <ConfirmDialog
        open={Boolean(pendingAction)}
        onClose={() => setPendingAction(null)}
        onConfirm={executePending}
        title={pendingAction?.title || ""}
        description={pendingAction?.description || ""}
        confirmLabel={pendingAction?.confirmLabel || "Confirm"}
        variant={pendingAction?.variant || "default"}
        isLoading={submitting}
      />
    </>
  );
}
