"use client";

import * as React from "react";
import Link from "next/link";
import {
  CheckCircle2,
  ExternalLink,
  FileCheck2,
  RefreshCw,
  Upload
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
  Input,
  Label,
  Select,
  Textarea,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function BusinessReportsPage() {
  const { toast } = useToast();
  const [reviews, setReviews] = React.useState<Array<Record<string, any>>>([]);
  const [reports, setReports] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [selectedReviewId, setSelectedReviewId] = React.useState("");
  const [preparing, setPreparing] = React.useState(false);

  // Evidence upload state
  const [evReviewId, setEvReviewId] = React.useState("");
  const [evTitle, setEvTitle] = React.useState("");
  const [evSummary, setEvSummary] = React.useState("");
  const [evFile, setEvFile] = React.useState<File | null>(null);
  const [uploading, setUploading] = React.useState(false);

  const [busyId, setBusyId] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [revRes, repRes] = await Promise.all([
        liveApi.listReviews({ page: 1, page_size: 50 }),
        liveApi.listReports()
      ]);
      const revItems = revRes.items || [];
      setReviews(revItems);
      if (!selectedReviewId && revItems.length > 0) setSelectedReviewId(revItems[0].id);
      if (!evReviewId && revItems.length > 0) setEvReviewId(revItems[0].id);
      setReports(repRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load reports.");
    } finally {
      setLoading(false);
    }
  }, [evReviewId, selectedReviewId]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handlePrepareReport = async () => {
    if (!selectedReviewId) return;
    setPreparing(true);
    try {
      await liveApi.prepareReport({
        review_id: selectedReviewId,
        initial_status: "READY_FOR_APPROVAL"
      });
      toast({
        title: "Policy report draft prepared",
        description: "Review the draft details and approve before submitting to Google.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Could not prepare report",
        description: err instanceof Error ? err.message : "Preparation failed",
        variant: "destructive"
      });
    } finally {
      setPreparing(false);
    }
  };

  const handleUploadEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evReviewId) return;
    setUploading(true);
    try {
      if (evFile) {
        const fd = new FormData();
        fd.append("file", evFile);
        fd.append("review_id", evReviewId);
        fd.append("evidence_type", "screenshot");
        fd.append("title", evTitle.trim());
        fd.append("summary", evSummary.trim());
        await liveApi.uploadEvidenceFile(fd);
      } else {
        await liveApi.createEvidenceRecord({
          review_id: evReviewId,
          evidence_type: "investigation_note",
          title: evTitle.trim(),
          summary: evSummary.trim()
        });
      }
      setEvTitle("");
      setEvSummary("");
      setEvFile(null);
      toast({
        title: "Evidence saved",
        description: "Attached securely to the selected review.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Evidence upload failed",
        description: err instanceof Error ? err.message : "Check file type (PNG/JPG/PDF) and size.",
        variant: "destructive"
      });
    } finally {
      setUploading(false);
    }
  };

  const handleApprove = async (reportId: string) => {
    setBusyId(reportId);
    try {
      await liveApi.approveReport(reportId, "Verified by business owner.");
      toast({
        title: "Report approved",
        description: "Use the official Google reporting link to submit manually, then record your submission.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Approval failed",
        description: err instanceof Error ? err.message : "Unable to approve report.",
        variant: "destructive"
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleRecordSubmission = async (reportId: string) => {
    setBusyId(reportId);
    try {
      await liveApi.recordReportSubmission(reportId, {
        human_submission_confirmed: true,
        submitted_externally_at: new Date().toISOString(),
        submission_note: "Manually submitted via Google Business Profile review flagging tool."
      });
      toast({
        title: "External submission logged",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Failed to log submission",
        description: err instanceof Error ? err.message : "Try again.",
        variant: "destructive"
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleRecordOutcome = async (reportId: string, outcome: string) => {
    setBusyId(reportId);
    try {
      await liveApi.recordReportOutcome(reportId, {
        outcome_status: outcome,
        google_response_summary: `Outcome recorded as ${outcome} by operator.`
      });
      toast({
        title: `Outcome updated: ${outcome}`,
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Outcome update failed",
        description: err instanceof Error ? err.message : "Try again.",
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
        title="Could not load Reporting Center"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Reports &amp; Evidence Center</h1>
          <p className="text-sm text-muted-foreground">
            Step 5: Attach real proof (screenshots, receipts, notes) and prepare policy violation reports for manual Google submission.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Prepare Policy Report */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileCheck2 className="h-4 w-4 text-primary" />
              Prepare a Policy Violation Report
            </CardTitle>
            <CardDescription>
              Pick a suspicious review to generate a structured draft mapped to Google policies.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {reviews.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                No reviews stored yet.{" "}
                <Link href="/dashboard/reviews" className="font-medium text-primary underline">
                  Add reviews first.
                </Link>
              </p>
            ) : (
              <>
                <Select
                  value={selectedReviewId}
                  onChange={(e) => setSelectedReviewId(e.target.value)}
                >
                  {reviews.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.star_rating ?? r.rating}★ — {r.reviewer_display_name || "Anonymous"}:{" "}
                      {String(r.comment || r.body || "").slice(0, 55)}
                    </option>
                  ))}
                </Select>
                <Button
                  className="w-full"
                  disabled={preparing}
                  onClick={() => void handlePrepareReport()}
                >
                  {preparing ? "Preparing draft..." : "Generate Report Draft"}
                </Button>
              </>
            )}
          </CardContent>
        </Card>

        {/* Attach Supporting Evidence */}
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Upload className="h-4 w-4 text-primary" />
              Upload Proof or Investigation Note
            </CardTitle>
            <CardDescription>
              Attach PNG/JPG screenshots, PDF receipts, or an internal verification note.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {reviews.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                Add a review first before attaching supporting evidence.
              </p>
            ) : (
              <form onSubmit={handleUploadEvidence} className="space-y-3">
                <Select
                  value={evReviewId}
                  onChange={(e) => setEvReviewId(e.target.value)}
                >
                  {reviews.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.star_rating ?? r.rating}★ — {r.reviewer_display_name || "Anonymous"}
                    </option>
                  ))}
                </Select>
                <Input
                  required
                  minLength={2}
                  placeholder="Evidence title (e.g., Booking ledger check)"
                  value={evTitle}
                  onChange={(e) => setEvTitle(e.target.value)}
                />
                <Textarea
                  required
                  rows={2}
                  placeholder="Short factual summary of what this proof shows..."
                  value={evSummary}
                  onChange={(e) => setEvSummary(e.target.value)}
                />
                <div className="space-y-1">
                  <Label htmlFor="ev-file">Optional File Attachment (PNG, JPG, PDF)</Label>
                  <Input
                    id="ev-file"
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp,.pdf"
                    onChange={(e) => setEvFile(e.target.files?.[0] || null)}
                  />
                </div>
                <Button type="submit" size="sm" disabled={uploading}>
                  {uploading ? "Saving evidence..." : "Save Supporting Evidence"}
                </Button>
              </form>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Reports List */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Your Policy Reports ({reports.length})</CardTitle>
          <CardDescription>
            AI ReviewGuard never fakes Google submissions. Approve your draft, submit through Google&apos;s official form, and log the status here.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {reports.length === 0 ? (
            <EmptyState
              title="No policy reports created yet"
              description="Generate a report draft above when a review appears to violate Google's content policies."
            />
          ) : (
            reports.map((rep) => (
              <div key={rep.id} className="space-y-3 rounded-lg border border-border p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="default">{rep.status}</Badge>
                    <Badge variant="outline">
                      {String(rep.suspected_policy_category || "").replaceAll("_", " ")}
                    </Badge>
                    <span className="font-semibold text-foreground">
                      {rep.business_name}
                    </span>
                  </div>
                  <a
                    href="https://support.google.com/business/workflow/9945796"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
                  >
                    Official Google Reporting Tool
                    <ExternalLink className="h-3 w-3" />
                  </a>
                </div>
                <p className="leading-relaxed text-muted-foreground">
                  {rep.violation_explanation || rep.executive_summary}
                </p>
                <div className="flex flex-wrap gap-2">
                  {["DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"].includes(
                    rep.status
                  ) ? (
                    <Button
                      size="sm"
                      disabled={busyId === rep.id}
                      onClick={() => void handleApprove(rep.id)}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approve Report
                    </Button>
                  ) : null}
                  {rep.status === "APPROVED" ? (
                    <Button
                      size="sm"
                      disabled={busyId === rep.id}
                      onClick={() => void handleRecordSubmission(rep.id)}
                    >
                      I Submitted This to Google
                    </Button>
                  ) : null}
                  {["SUBMITTED_EXTERNALLY", "UNDER_REVIEW"].includes(rep.status) ? (
                    <>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === rep.id}
                        onClick={() => void handleRecordOutcome(rep.id, "REMOVED")}
                      >
                        Mark Removed
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === rep.id}
                        onClick={() => void handleRecordOutcome(rep.id, "NOT_REMOVED")}
                      >
                        Mark Not Removed
                      </Button>
                    </>
                  ) : null}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
