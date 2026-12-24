"use client";

import * as React from "react";
import Link from "next/link";
import { Brain, CheckCircle2, FileCheck2, Sparkles } from "lucide-react";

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
  Select,
  Textarea,
  useToast
} from "@reviewguard/ui";

import { liveApi } from "@/lib/live-api";

export default function BusinessIntelligencePage() {
  const { toast } = useToast();
  const [reviewText, setReviewText] = React.useState("");
  const [rating, setRating] = React.useState("1");
  const [industry, setIndustry] = React.useState("restaurant");
  const [reviewerName, setReviewerName] = React.useState("");
  const [checking, setChecking] = React.useState(false);
  const [result, setResult] = React.useState<Record<string, any> | null>(null);

  const [reviews, setReviews] = React.useState<Array<Record<string, any>>>([]);
  const [selectedReviewId, setSelectedReviewId] = React.useState("");
  const [budget, setBudget] = React.useState<Record<string, any> | null>(null);

  React.useEffect(() => {
    Promise.all([
      liveApi.listReviews({ page: 1, page_size: 50 }).catch(() => ({ items: [] })),
      liveApi.getAiBudget().catch(() => null)
    ]).then(([revRes, budgetRes]) => {
      const items = revRes.items || [];
      setReviews(items);
      if (items.length > 0) setSelectedReviewId(items[0].id);
      setBudget(budgetRes);
    });
  }, []);

  const handleQuickAnalyze = async (e: React.FormEvent) => {
    e.preventDefault();
    setChecking(true);
    try {
      const res = await liveApi.analyzeAdHocReview({
        review_text: reviewText.trim(),
        rating: Number(rating),
        business_industry: industry,
        reviewer_display_name: reviewerName.trim() || undefined
      });
      setResult(res.analysis || res);
      toast({
        title: "AI check complete",
        description: "Review analyzed with policy & ethical guardrails.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Analysis failed",
        description: err instanceof Error ? err.message : "Could not analyze review.",
        variant: "destructive"
      });
    } finally {
      setChecking(false);
    }
  };

  const handleAnalyzeStored = async () => {
    if (!selectedReviewId) return;
    setChecking(true);
    try {
      const res = await liveApi.analyzeStoredReview(selectedReviewId, {
        business_industry: industry,
        force_reanalysis: true
      });
      setResult(res.analysis || res);
      toast({
        title: "Stored review analyzed",
        description: "Analysis saved to review history.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Analysis failed",
        description: err instanceof Error ? err.message : "Could not analyze stored review.",
        variant: "destructive"
      });
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Review Check</h1>
          <p className="text-sm text-muted-foreground">
            Step 3: Paste any review or pick a saved review to check for policy violations and get clear next steps.
          </p>
        </div>
        {budget ? (
          <Badge variant="outline">
            AI Monthly Usage: {budget.tokens_used_this_month ?? 0} tokens
          </Badge>
        ) : null}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Input Column */}
        <div className="space-y-6 lg:col-span-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Brain className="h-4 w-4 text-primary" />
                Quick Paste Review Checker
              </CardTitle>
              <CardDescription>
                Paste any review text below to get an instant policy check—no fake data, real AI assessment.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleQuickAnalyze} className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="space-y-1">
                    <Label htmlFor="ai-rating">Stars</Label>
                    <Select
                      id="ai-rating"
                      value={rating}
                      onChange={(e) => setRating(e.target.value)}
                    >
                      <option value="1">1 Star</option>
                      <option value="2">2 Stars</option>
                      <option value="3">3 Stars</option>
                      <option value="4">4 Stars</option>
                      <option value="5">5 Stars</option>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ai-industry">Industry</Label>
                    <Select
                      id="ai-industry"
                      value={industry}
                      onChange={(e) => setIndustry(e.target.value)}
                    >
                      <option value="restaurant">Restaurant / Cafe</option>
                      <option value="healthcare">Healthcare / Clinic</option>
                      <option value="dental">Dental Practice</option>
                      <option value="retail">Retail / Store</option>
                      <option value="hospitality">Hotel / Hospitality</option>
                      <option value="home_services">Home Services</option>
                      <option value="ecommerce">E-Commerce</option>
                      <option value="general">Other / General</option>
                    </Select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="ai-author">Reviewer (optional)</Label>
                    <Input
                      id="ai-author"
                      placeholder="Name"
                      value={reviewerName}
                      onChange={(e) => setReviewerName(e.target.value)}
                    />
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="ai-text">Review Comment *</Label>
                  <Textarea
                    id="ai-text"
                    required
                    rows={4}
                    placeholder="Paste the customer review text here..."
                    value={reviewText}
                    onChange={(e) => setReviewText(e.target.value)}
                  />
                </div>
                <Button type="submit" className="w-full" disabled={checking}>
                  {checking ? "Analyzing review..." : "Check Review with AI"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Or Analyze a Saved Review</CardTitle>
              <CardDescription>
                Run AI analysis and store the history directly on one of your saved reviews.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {reviews.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No saved reviews yet.{" "}
                  <Link href="/dashboard/reviews" className="font-medium text-primary underline">
                    Add or import reviews first.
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
                        {String(r.comment || r.body || "").slice(0, 60)}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="outline"
                    className="w-full"
                    disabled={checking}
                    onClick={() => void handleAnalyzeStored()}
                  >
                    {checking ? "Analyzing..." : "Analyze Selected Saved Review"}
                  </Button>
                </>
              )}
            </CardContent>
          </Card>
        </div>

        {/* Result Column */}
        <div className="lg:col-span-6">
          <Card className="h-full">
            <CardHeader>
              <CardTitle className="text-base">AI Assessment &amp; Next Step</CardTitle>
              <CardDescription>
                Genuine negative reviews are protected and never falsely marked as removable.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {!result ? (
                <div className="rounded-lg border border-dashed border-border p-8 text-center text-xs text-muted-foreground">
                  Paste a review on the left and click &ldquo;Check Review with AI&rdquo; to see
                  the classification, scores, policy explanation, and recommended action here.
                </div>
              ) : (
                <div className="space-y-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/30 p-3">
                    <div>
                      <p className="text-[11px] uppercase tracking-wider text-muted-foreground">
                        Primary Classification
                      </p>
                      <p className="text-sm font-bold text-foreground">
                        {String(result.primary_classification || "").replaceAll("_", " ")}
                      </p>
                    </div>
                    <Badge variant="outline">
                      Action: {String(result.recommended_action || "").replaceAll("_", " ")}
                    </Badge>
                  </div>

                  <div className="grid grid-cols-3 gap-3">
                    <div className="rounded-lg border border-border p-3 text-center">
                      <p className="text-muted-foreground">Violation Likelihood</p>
                      <p className="mt-1 text-lg font-bold">
                        {result.scores?.violation_likelihood ?? 0}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border p-3 text-center">
                      <p className="text-muted-foreground">Evidence Strength</p>
                      <p className="mt-1 text-lg font-bold">
                        {result.scores?.evidence_strength ?? 0}
                      </p>
                    </div>
                    <div className="rounded-lg border border-border p-3 text-center">
                      <p className="text-muted-foreground">Confidence</p>
                      <p className="mt-1 text-lg font-bold">
                        {result.scores?.model_confidence ?? 0}
                      </p>
                    </div>
                  </div>

                  <div className="space-y-1">
                    <p className="font-semibold text-foreground">Explanation</p>
                    <p className="rounded-lg border border-border p-3 leading-relaxed text-muted-foreground">
                      {result.explanation}
                    </p>
                  </div>

                  {Array.isArray(result.policy_references) &&
                  result.policy_references.length > 0 ? (
                    <div className="space-y-1.5">
                      <p className="font-semibold text-foreground">Relevant Policy Reference</p>
                      {result.policy_references.map((p: Record<string, any>, i: number) => (
                        <div key={i} className="rounded-lg border border-border p-2.5">
                          <p className="font-semibold">{p.policy_name}</p>
                          <p className="mt-0.5 text-muted-foreground">{p.policy_explanation}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}

                  {Array.isArray(result.missing_evidence) &&
                  result.missing_evidence.length > 0 ? (
                    <div className="space-y-1">
                      <p className="font-semibold text-foreground">Evidence to Collect</p>
                      <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
                        {result.missing_evidence.map((m: string, idx: number) => (
                          <li key={idx}>{m}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-2 pt-2">
                    <Button size="sm" asChild>
                      <Link href="/dashboard/responses">
                        <Sparkles className="h-3.5 w-3.5" />
                        Go to Reply Studio
                      </Link>
                    </Button>
                    <Button variant="outline" size="sm" asChild>
                      <Link href="/dashboard/reports">
                        <FileCheck2 className="h-3.5 w-3.5" />
                        Go to Reports &amp; Evidence
                      </Link>
                    </Button>
                  </div>

                  <p className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                    <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                    Internal assessment score only — does not guarantee removal by Google.
                  </p>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
