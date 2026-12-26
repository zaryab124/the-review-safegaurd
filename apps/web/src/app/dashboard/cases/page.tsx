"use client";

import * as React from "react";
import Link from "next/link";
import {
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  FileCheck2,
  Plus,
  RefreshCw,
  RotateCcw
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { formatDateTimeShort } from "@/lib/format";
import { liveApi } from "@/lib/live-api";

type CaseItem = Awaited<ReturnType<typeof liveApi.listQuickCases>>["items"][number];

const STATUS_BADGE: Record<
  string,
  { label: string; variant: "default" | "secondary" | "success" | "destructive" | "warning" }
> = {
  DETECTED: { label: "Ready to Submit", variant: "warning" },
  INVESTIGATING: { label: "Ready to Submit", variant: "warning" },
  NEEDS_EVIDENCE: { label: "Needs Proof", variant: "warning" },
  READY_FOR_APPROVAL: { label: "Ready to Submit", variant: "warning" },
  APPROVED: { label: "Ready to Submit", variant: "default" },
  SUBMITTED_EXTERNALLY: { label: "Submitted to Google", variant: "default" },
  UNDER_REVIEW: { label: "Google Reviewing", variant: "default" },
  REMOVED: { label: "Removed by Google!", variant: "success" },
  NOT_REMOVED: { label: "Google Kept Review", variant: "destructive" },
  APPEALED: { label: "Appealed Again", variant: "warning" },
  CLOSED: { label: "Closed", variant: "secondary" }
};

export default function SimpleCasesPage() {
  const { toast } = useToast();
  const [cases, setCases] = React.useState<CaseItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [busyId, setBusyId] = React.useState<string | null>(null);
  const [copiedId, setCopiedId] = React.useState<string | null>(null);

  const loadCases = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listQuickCases();
      setCases(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load your saved reviews.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadCases();
  }, [loadCases]);

  const handleCopy = async (key: string, text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(key);
      toast({ title: `${label} copied!`, variant: "success" });
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      toast({ title: "Copy failed — please copy manually.", variant: "default" });
    }
  };

  const handleStatus = async (
    reportId: string,
    nextStatus: "submitted" | "removed" | "not_removed" | "appealed"
  ) => {
    setBusyId(reportId);
    try {
      await liveApi.updateQuickCaseStatus(reportId, nextStatus);
      toast({
        title:
          nextStatus === "removed"
            ? "Awesome — marked as Removed by Google!"
            : nextStatus === "submitted"
              ? "Marked as Submitted to Google"
              : nextStatus === "appealed"
                ? "Marked as Appealed Again"
                : "Updated status",
        variant: "success"
      });
      await loadCases();
    } catch (err) {
      toast({
        title: "Could not update status",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "destructive"
      });
    } finally {
      setBusyId(null);
    }
  };

  if (loading) return <DashboardSkeleton cards={3} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load My Appeals"
        message={error}
        onRetry={() => void loadCases()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">My Appeals &amp; Saved Reviews</h1>
          <p className="text-sm text-muted-foreground">
            Every review you checked, its ready-to-copy Google appeal letter, and your current status.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadCases()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" asChild>
            <Link href="/dashboard">
              <Plus className="h-3.5 w-3.5" />
              Check New Review
            </Link>
          </Button>
        </div>
      </div>

      {cases.length === 0 ? (
        <EmptyState
          icon={<FileCheck2 className="h-8 w-8 text-muted-foreground" />}
          title="No reviews checked yet"
          description="Paste a Google review link and text on the Check & Appeal Review page to get your first instant analysis and appeal letter."
        />
      ) : (
        <div className="space-y-4">
          {cases.map((item) => {
            const statusMeta = STATUS_BADGE[item.report_status] || {
              label: item.report_status.replaceAll("_", " "),
              variant: "secondary" as const
            };
            const isSubmittedOrLater = [
              "SUBMITTED_EXTERNALLY",
              "UNDER_REVIEW",
              "REMOVED",
              "NOT_REMOVED",
              "APPEALED",
              "CLOSED"
            ].includes(item.report_status);

            return (
              <Card key={item.review_id}>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge
                          variant={
                            item.rating <= 2
                              ? "destructive"
                              : item.rating >= 4
                                ? "success"
                                : "secondary"
                          }
                        >
                          {item.rating} ★
                        </Badge>
                        <CardTitle className="text-base">{item.reviewer_name}</CardTitle>
                        <Badge variant="outline">{item.plain_category}</Badge>
                      </div>
                      <CardDescription className="text-xs">
                        {item.business_name} &middot; Checked{" "}
                        {formatDateTimeShort(item.created_at)}
                      </CardDescription>
                    </div>
                    <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                  </div>
                </CardHeader>

                <CardContent className="space-y-3 text-xs">
                  <p className="rounded-lg bg-muted/40 p-3 leading-relaxed text-foreground">
                    &ldquo;{item.review_text}&rdquo;
                  </p>

                  {/* Copy & Google Action Buttons */}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        void handleCopy(`appeal-${item.review_id}`, item.appeal_letter, "Appeal letter")
                      }
                    >
                      {copiedId === `appeal-${item.review_id}` ? (
                        <Check className="h-3.5 w-3.5" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                      Copy Appeal Letter
                    </Button>

                    {item.customer_reply ? (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() =>
                          void handleCopy(
                            `reply-${item.review_id}`,
                            item.customer_reply!,
                            "Polite reply"
                          )
                        }
                      >
                        {copiedId === `reply-${item.review_id}` ? (
                          <Check className="h-3.5 w-3.5" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )}
                        Copy Polite Reply
                      </Button>
                    ) : null}

                    <Button size="sm" variant="outline" asChild>
                      <a
                        href={item.official_google_appeal_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open Google Removal Form
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </Button>

                    {item.google_review_url ? (
                      <Button size="sm" variant="ghost" asChild>
                        <a
                          href={item.google_review_url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          View on Google
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      </Button>
                    ) : null}
                  </div>

                  {/* 1-Click Status Update Bar */}
                  {item.report_id ? (
                    <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
                      <span className="text-[11px] font-medium text-muted-foreground">
                        Update status:
                      </span>
                      {!isSubmittedOrLater ? (
                        <Button
                          size="sm"
                          disabled={busyId === item.report_id}
                          onClick={() => void handleStatus(item.report_id!, "submitted")}
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          I Submitted on Google
                        </Button>
                      ) : null}
                      {item.report_status !== "REMOVED" ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busyId === item.report_id}
                          onClick={() => void handleStatus(item.report_id!, "removed")}
                        >
                          Google Removed It!
                        </Button>
                      ) : null}
                      {item.report_status !== "NOT_REMOVED" &&
                      item.report_status !== "REMOVED" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={busyId === item.report_id}
                          onClick={() => void handleStatus(item.report_id!, "not_removed")}
                        >
                          Google Kept It
                        </Button>
                      ) : null}
                      {item.report_status === "NOT_REMOVED" ? (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busyId === item.report_id}
                          onClick={() => void handleStatus(item.report_id!, "appealed")}
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Appeal Again on Google
                        </Button>
                      ) : null}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
