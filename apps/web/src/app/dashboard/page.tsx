"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Link2,
  MessageSquare,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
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
  Input,
  Label,
  Textarea,
  cn,
  useToast
} from "@reviewguard/ui";

import { liveApi } from "@/lib/live-api";

type QuickResult = Awaited<ReturnType<typeof liveApi.runQuickCheck>>;

export default function SimpleReviewCheckerPage() {
  const { toast } = useToast();

  // Dead-simple 3-step form state
  const [googleUrl, setGoogleUrl] = React.useState("");
  const [rating, setRating] = React.useState<number>(1);
  const [reviewText, setReviewText] = React.useState("");
  const [wasRealCustomer, setWasRealCustomer] = React.useState<"unknown" | "no" | "yes">(
    "unknown"
  );
  const [reviewerName, setReviewerName] = React.useState("");
  const [businessName, setBusinessName] = React.useState("");
  const [showExtra, setShowExtra] = React.useState(false);

  const [checking, setChecking] = React.useState(false);
  const [result, setResult] = React.useState<QuickResult | null>(null);
  const [appealDraft, setAppealDraft] = React.useState("");
  const [replyDraft, setReplyDraft] = React.useState("");
  const [copiedKey, setCopiedKey] = React.useState<"appeal" | "reply" | null>(null);

  // Quick optional proof upload on the result card
  const [proofFile, setProofFile] = React.useState<File | null>(null);
  const [uploadingProof, setUploadingProof] = React.useState(false);
  const [proofUploaded, setProofUploaded] = React.useState(false);
  const [statusBusy, setStatusBusy] = React.useState(false);
  const [submittedToGoogle, setSubmittedToGoogle] = React.useState(false);

  const handleAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reviewText.trim()) return;
    setChecking(true);
    setProofUploaded(false);
    setSubmittedToGoogle(false);
    setProofFile(null);
    try {
      const res = await liveApi.runQuickCheck({
        google_review_url: googleUrl.trim() || undefined,
        business_name: businessName.trim() || undefined,
        reviewer_name: reviewerName.trim() || undefined,
        rating,
        review_text: reviewText.trim(),
        was_real_customer: wasRealCustomer
      });
      setResult(res);
      setAppealDraft(res.appeal_letter);
      setReplyDraft(res.customer_reply);
      toast({
        title: "Review checked!",
        description: res.verdict_headline,
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Could not check review",
        description:
          err instanceof Error
            ? err.message
            : "Please check the link format (starts with https://) and try again.",
        variant: "destructive"
      });
    } finally {
      setChecking(false);
    }
  };

  const copyText = async (text: string, kind: "appeal" | "reply") => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(kind);
      toast({
        title: kind === "appeal" ? "Appeal text copied!" : "Reply copied!",
        description:
          kind === "appeal"
            ? "Now click 'Open Google Removal Form' and paste it."
            : "You can now paste this reply directly on Google.",
        variant: "success"
      });
      setTimeout(() => setCopiedKey(null), 2500);
    } catch {
      toast({
        title: "Select and copy the text box manually",
        variant: "default"
      });
    }
  };

  const handleUploadProof = async () => {
    if (!result || !proofFile) return;
    setUploadingProof(true);
    try {
      const fd = new FormData();
      fd.append("file", proofFile);
      fd.append("review_id", result.review_id);
      fd.append("report_id", result.report_id);
      fd.append("evidence_type", "screenshot");
      fd.append("title", `Proof screenshot (${proofFile.name})`);
      fd.append("summary", "Supporting screenshot uploaded by business owner for Google appeal.");
      await liveApi.uploadEvidenceFile(fd);
      setProofUploaded(true);
      setProofFile(null);
      toast({
        title: "Proof saved safely",
        description: "Your screenshot is attached to this appeal record.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Upload failed",
        description:
          err instanceof Error ? err.message : "Please upload a PNG, JPG, or PDF file.",
        variant: "destructive"
      });
    } finally {
      setUploadingProof(false);
    }
  };

  const handleMarkSubmitted = async () => {
    if (!result) return;
    setStatusBusy(true);
    try {
      await liveApi.updateQuickCaseStatus(result.report_id, "submitted");
      setSubmittedToGoogle(true);
      toast({
        title: "Marked as Submitted to Google",
        description: "You can track its result anytime in My Appeals & History.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Could not update status",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "destructive"
      });
    } finally {
      setStatusBusy(false);
    }
  };

  const handleStartAnother = () => {
    setGoogleUrl("");
    setRating(1);
    setReviewText("");
    setReviewerName("");
    setWasRealCustomer("unknown");
    setResult(null);
    setProofFile(null);
    setProofUploaded(false);
    setSubmittedToGoogle(false);
  };

  const verdictStyles = {
    strong_removal_case: {
      border: "border-destructive/50 bg-destructive/5",
      badge: "destructive" as const,
      icon: ShieldAlert
    },
    needs_proof: {
      border: "border-amber-500/50 bg-amber-500/5",
      badge: "warning" as const,
      icon: AlertTriangle
    },
    reply_recommended: {
      border: "border-primary/40 bg-primary/5",
      badge: "default" as const,
      icon: MessageSquare
    },
    positive_review: {
      border: "border-emerald-500/40 bg-emerald-500/5",
      badge: "success" as const,
      icon: CheckCircle2
    }
  };

  return (
    <div className="space-y-6">
      {/* Simple Plain-English Header */}
      <div className="space-y-1">
        <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
          Check a Google Review &amp; Prepare Your Appeal
        </h1>
        <p className="text-sm text-muted-foreground">
          Paste the Google review link, pick the stars, and paste the review text. We immediately tell you if it breaks Google&apos;s rules, write your removal appeal letter, and draft a polite reply.
        </p>
      </div>

      {/* ONE Simple Input Card */}
      <Card className="border-border shadow-xs">
        <CardContent className="pt-6">
          <form onSubmit={handleAnalyze} className="space-y-5">
            {/* 1. Google Review Link */}
            <div className="space-y-1.5">
              <Label htmlFor="qc-url" className="flex items-center gap-1.5 text-sm font-semibold">
                <Link2 className="h-4 w-4 text-primary" />
                1. Paste Google Review Link (from Google Maps or Google Search)
              </Label>
              <Input
                id="qc-url"
                type="url"
                placeholder="https://maps.app.goo.gl/... or https://www.google.com/maps/place/..."
                value={googleUrl}
                onChange={(e) => setGoogleUrl(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">
                On Google, click the 3 dots next to the review &rarr; <strong>Share review</strong> &rarr; <strong>Copy link</strong>, then paste it here.
              </p>
            </div>

            {/* 2. Clickable Big Star Rating Picker */}
            <div className="space-y-2">
              <Label className="text-sm font-semibold">
                2. How many stars did they give?
              </Label>
              <div className="flex flex-wrap items-center gap-2">
                {[1, 2, 3, 4, 5].map((starValue) => {
                  const selected = rating === starValue;
                  return (
                    <button
                      key={starValue}
                      type="button"
                      onClick={() => setRating(starValue)}
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-lg border px-3.5 py-2 text-sm font-semibold transition-all",
                        selected
                          ? "border-primary bg-primary text-primary-foreground shadow-xs"
                          : "border-border bg-background text-foreground hover:bg-muted"
                      )}
                    >
                      <Star
                        className={cn(
                          "h-4 w-4",
                          selected
                            ? "fill-current"
                            : starValue <= rating
                              ? "fill-amber-400 text-amber-400"
                              : "text-muted-foreground"
                        )}
                      />
                      <span>
                        {starValue} {starValue === 1 ? "Star" : "Stars"}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* 3. Paste Review Text */}
            <div className="space-y-1.5">
              <Label htmlFor="qc-text" className="text-sm font-semibold">
                3. Copy &amp; Paste the Review Text *
              </Label>
              <Textarea
                id="qc-text"
                required
                rows={4}
                placeholder="Paste the exact words from the review here..."
                value={reviewText}
                onChange={(e) => setReviewText(e.target.value)}
              />
            </div>

            {/* 4. Super-Simple Customer Question */}
            <div className="space-y-2">
              <Label className="text-sm font-semibold">
                4. Was this person a real customer? (Helps make your appeal stronger)
              </Label>
              <div className="flex flex-wrap gap-2">
                {[
                  { id: "unknown", label: "Not sure" },
                  { id: "no", label: "No — never visited or bought from us" },
                  { id: "yes", label: "Yes — real customer" }
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setWasRealCustomer(opt.id as "unknown" | "no" | "yes")}
                    className={cn(
                      "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
                      wasRealCustomer === opt.id
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border text-muted-foreground hover:bg-muted"
                    )}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Optional Extra Details (collapsed by default so screen stays clean!) */}
            <div>
              <button
                type="button"
                onClick={() => setShowExtra((prev) => !prev)}
                className="text-xs font-medium text-primary hover:underline"
              >
                {showExtra ? "Hide optional details" : "+ Add reviewer name or business name (optional)"}
              </button>
              {showExtra ? (
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="qc-reviewer" className="text-xs">
                      Reviewer Name (optional)
                    </Label>
                    <Input
                      id="qc-reviewer"
                      placeholder="Name shown on Google"
                      value={reviewerName}
                      onChange={(e) => setReviewerName(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="qc-biz" className="text-xs">
                      Business Name (optional — auto-filled if blank)
                    </Label>
                    <Input
                      id="qc-biz"
                      placeholder="Your shop or business name"
                      value={businessName}
                      onChange={(e) => setBusinessName(e.target.value)}
                    />
                  </div>
                </div>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button type="submit" size="lg" disabled={checking} className="min-w-[240px]">
                <ShieldCheck className="h-4 w-4" />
                {checking ? "Checking Review..." : "Analyze & Prepare Appeal"}
              </Button>
              {result ? (
                <Button type="button" variant="outline" onClick={handleStartAnother}>
                  Check Another Review
                </Button>
              ) : null}
            </div>
          </form>
        </CardContent>
      </Card>

      {/* INSTANT PLAIN-ENGLISH RESULTS */}
      {result ? (
        <div className="space-y-5">
          {/* Traffic-Light Verdict Banner */}
          {(() => {
            const style = verdictStyles[result.verdict_level] || verdictStyles.reply_recommended;
            const VerdictIcon = style.icon;
            return (
              <Card className={cn("border-2", style.border)}>
                <CardHeader className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <VerdictIcon className="h-5 w-5 text-foreground" />
                      <CardTitle className="text-lg">{result.verdict_headline}</CardTitle>
                    </div>
                    <Badge variant={style.badge}>
                      {result.rating} ★ &middot; {result.plain_category}
                    </Badge>
                  </div>
                  <CardDescription className="text-sm text-foreground/90">
                    {result.verdict_subtext}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="rounded-lg border border-border bg-background p-3.5 leading-relaxed">
                    <p className="font-semibold text-foreground">Why:</p>
                    <p className="mt-1 text-muted-foreground">{result.plain_explanation}</p>
                    <p className="mt-2 text-muted-foreground">
                      <strong className="text-foreground">Google Rule:</strong>{" "}
                      {result.policy_name}
                    </p>
                  </div>
                  {result.missing_proof_tips.length > 0 &&
                  (result.verdict_level === "strong_removal_case" ||
                    result.verdict_level === "needs_proof") ? (
                    <div className="rounded-lg border border-border bg-background p-3.5">
                      <p className="font-semibold text-foreground">
                        Tip to improve your chance of removal:
                      </p>
                      <ul className="mt-1 list-disc space-y-1 pl-4 text-muted-foreground">
                        {result.missing_proof_tips.slice(0, 3).map((tip, i) => (
                          <li key={i}>{tip}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            );
          })()}

          {/* OPTION A: GOOGLE REMOVAL APPEAL CARD (Shown first when removal is recommended!) */}
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <ShieldAlert className="h-4 w-4 text-primary" />
                    Step A: Your Ready-to-Submit Google Removal Appeal
                  </CardTitle>
                  <CardDescription>
                    Copy this appeal message, click &ldquo;Open Google Removal Form&rdquo;, and paste it into Google&apos;s official review removal tool.
                  </CardDescription>
                </div>
                {submittedToGoogle ? (
                  <Badge variant="success">Submitted to Google</Badge>
                ) : null}
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <Textarea
                rows={10}
                value={appealDraft}
                onChange={(e) => setAppealDraft(e.target.value)}
                className="font-mono text-xs leading-relaxed"
              />

              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  onClick={() => void copyText(appealDraft, "appeal")}
                >
                  {copiedKey === "appeal" ? (
                    <Check className="h-4 w-4" />
                  ) : (
                    <Copy className="h-4 w-4" />
                  )}
                  {copiedKey === "appeal" ? "Copied Appeal!" : "1. Copy Appeal Text"}
                </Button>

                <Button type="button" variant="outline" asChild>
                  <a
                    href={result.official_google_appeal_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    2. Open Google Removal Form
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </Button>

                {result.google_review_url ? (
                  <Button type="button" variant="ghost" asChild>
                    <a
                      href={result.google_review_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open Review on Google
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </Button>
                ) : null}

                {!submittedToGoogle ? (
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={statusBusy}
                    onClick={() => void handleMarkSubmitted()}
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    {statusBusy ? "Saving..." : "3. I Submitted This on Google"}
                  </Button>
                ) : null}
              </div>

              {/* Optional 1-click proof screenshot upload */}
              <div className="rounded-lg border border-dashed border-border bg-muted/20 p-3.5">
                <p className="text-xs font-semibold text-foreground">
                  Optional: Save a Screenshot of Proof (Receipt / Booking Check)
                </p>
                <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center">
                  <Input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp,.pdf"
                    className="max-w-xs text-xs"
                    onChange={(e) => setProofFile(e.target.files?.[0] || null)}
                  />
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={!proofFile || uploadingProof}
                    onClick={() => void handleUploadProof()}
                  >
                    <Upload className="h-3.5 w-3.5" />
                    {uploadingProof ? "Saving..." : "Save Proof"}
                  </Button>
                  {proofUploaded ? (
                    <Badge variant="success">Proof Attached</Badge>
                  ) : null}
                </div>
              </div>

              <p className="text-[11px] text-muted-foreground">
                Note: Google requires business owners to submit removal requests inside Google&apos;s own review tool for security — no outside app can directly delete customer reviews on Google. We write the exact appeal and track your status for you in{" "}
                <Link href="/dashboard/cases" className="font-medium text-primary underline">
                  My Appeals &amp; History
                </Link>
                .
              </p>
            </CardContent>
          </Card>

          {/* OPTION B: POLITE PUBLIC REPLY CARD */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Sparkles className="h-4 w-4 text-primary" />
                Step B: Polite Public Reply (Ready to Post on Google)
              </CardTitle>
              <CardDescription>
                {result.verdict_level === "reply_recommended"
                  ? "Best option for this review! Posting a calm, helpful reply builds trust with future customers."
                  : "If Google keeps the review, or if you want to reply publicly right away, copy this polite response."}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <Textarea
                rows={4}
                value={replyDraft}
                onChange={(e) => setReplyDraft(e.target.value)}
                className="text-sm leading-relaxed"
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant={
                    result.verdict_level === "reply_recommended" ||
                    result.verdict_level === "positive_review"
                      ? "default"
                      : "outline"
                  }
                  onClick={() => void copyText(replyDraft, "reply")}
                >
                  {copiedKey === "reply" ? (
                    <Check className="h-4 w-4" />
                  ) : (
                    <Copy className="h-4 w-4" />
                  )}
                  {copiedKey === "reply" ? "Copied Reply!" : "Copy Polite Reply"}
                </Button>
                {result.google_review_url ? (
                  <Button type="button" variant="outline" asChild>
                    <a
                      href={result.google_review_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open Review to Post Reply
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </Button>
                ) : null}
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}
