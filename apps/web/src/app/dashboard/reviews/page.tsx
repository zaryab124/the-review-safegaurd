"use client";

import * as React from "react";
import Link from "next/link";
import {
  Brain,
  Download,
  FileCheck2,
  MessageSquarePlus,
  RefreshCw,
  Sparkles,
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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Textarea,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { formatDateTimeShort } from "@/lib/format";
import { liveApi } from "@/lib/live-api";

const CSV_TEMPLATE = `external_review_id,reviewer_display_name,star_rating,comment,published_at
rev-001,Sarah Jenkins,5,"Friendly staff and very fast check-in. Highly recommend!",2026-12-20T10:00:00Z
rev-002,Mark Lee,1,"Wait time was 45 minutes past my appointment and nobody gave an update.",2026-12-21T14:30:00Z
rev-003,PromoBot99,1,"Click https://cheap-deals.example and use code SAVE50 instead of going here!",2026-12-22T09:15:00Z`;

export default function BusinessReviewsPage() {
  const { toast } = useToast();
  const [locations, setLocations] = React.useState<Array<Record<string, any>>>([]);
  const [reviews, setReviews] = React.useState<Array<Record<string, any>>>([]);
  const [total, setTotal] = React.useState(0);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  // Filters
  const [filterLocationId, setFilterLocationId] = React.useState("");
  const [filterRating, setFilterRating] = React.useState("");
  const [searchQuery, setSearchQuery] = React.useState("");

  // Add / Import panel mode
  const [addMode, setAddMode] = React.useState<"none" | "single" | "csv">("none");
  const [targetLocationId, setTargetLocationId] = React.useState("");
  const [reviewerName, setReviewerName] = React.useState("");
  const [rating, setRating] = React.useState("5");
  const [reviewBody, setReviewBody] = React.useState("");
  const [csvContent, setCsvContent] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);

  // Quick inline AI result viewer
  const [analyzingId, setAnalyzingId] = React.useState<string | null>(null);
  const [selectedAnalysis, setSelectedAnalysis] = React.useState<{
    review: Record<string, any>;
    result: Record<string, any>;
  } | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [locRes, revRes] = await Promise.all([
        liveApi.listLocations(),
        liveApi.listReviews({
          location_id: filterLocationId || undefined,
          rating: filterRating ? Number(filterRating) : undefined,
          page: 1,
          page_size: 50
        })
      ]);
      const locs = locRes.items || [];
      setLocations(locs);
      if (!targetLocationId && locs.length > 0) {
        setTargetLocationId(locs[0].id);
      }
      setReviews(revRes.items || []);
      setTotal(revRes.total || 0);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load reviews.");
    } finally {
      setLoading(false);
    }
  }, [filterLocationId, filterRating, targetLocationId]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleAddSingle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetLocationId) {
      toast({
        title: "Add a location first",
        description: "Please create at least one business location before adding reviews.",
        variant: "destructive"
      });
      return;
    }
    setSubmitting(true);
    try {
      await liveApi.addManualReview(targetLocationId, {
        reviewer_display_name: reviewerName.trim(),
        rating: Number(rating),
        body: reviewBody.trim()
      });
      setReviewerName("");
      setReviewBody("");
      setAddMode("none");
      toast({
        title: "Review saved",
        description: "Click 'AI Check' on the review to analyze it.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Could not save review",
        description: err instanceof Error ? err.message : "Save failed",
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleImportCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!targetLocationId) return;
    setSubmitting(true);
    try {
      const res = await liveApi.importCsvReviews(targetLocationId, csvContent);
      setCsvContent("");
      setAddMode("none");
      toast({
        title: "CSV reviews imported",
        description: `Imported ${res.created ?? res.reviews_created ?? 0} new review(s).`,
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "CSV import failed",
        description: err instanceof Error ? err.message : "Check CSV header columns and try again.",
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleCsvFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setCsvContent(String(reader.result || ""));
    };
    reader.readAsText(file);
  };

  const downloadCsvTemplate = () => {
    const blob = new Blob([CSV_TEMPLATE], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "reviewguard-import-template.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleRunAiCheck = async (review: Record<string, any>) => {
    setAnalyzingId(review.id);
    try {
      const res = await liveApi.analyzeStoredReview(review.id, {
        force_reanalysis: true
      });
      const analysis = res.analysis || res;
      setSelectedAnalysis({ review, result: analysis });
      toast({
        title: "AI check completed",
        description: `Classification: ${String(analysis.primary_classification || "").replaceAll("_", " ")}`,
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "AI check failed",
        description: err instanceof Error ? err.message : "Unable to analyze review.",
        variant: "destructive"
      });
    } finally {
      setAnalyzingId(null);
    }
  };

  const locationMap = React.useMemo(() => {
    const m = new Map<string, string>();
    for (const l of locations) m.set(l.id, l.name);
    return m;
  }, [locations]);

  const filteredReviews = React.useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return reviews;
    return reviews.filter(
      (r) =>
        String(r.reviewer_display_name || "").toLowerCase().includes(q) ||
        String(r.comment || r.body || "").toLowerCase().includes(q)
    );
  }, [reviews, searchQuery]);

  if (loading) return <DashboardSkeleton cards={3} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load reviews"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Customer Reviews</h1>
          <p className="text-sm text-muted-foreground">
            Step 2: Add reviews manually, import a CSV file, or sync from Google Business Profile.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            onClick={() => setAddMode(addMode === "single" ? "none" : "single")}
            disabled={locations.length === 0}
          >
            <MessageSquarePlus className="h-3.5 w-3.5" />
            Add Review
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setAddMode(addMode === "csv" ? "none" : "csv")}
            disabled={locations.length === 0}
          >
            <Upload className="h-3.5 w-3.5" />
            Import CSV
          </Button>
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
        </div>
      </div>

      {locations.length === 0 ? (
        <Card className="border-primary/40 bg-primary/5">
          <CardContent className="flex flex-col items-start justify-between gap-3 p-5 sm:flex-row sm:items-center">
            <div>
              <p className="text-sm font-semibold">First, add a business location</p>
              <p className="text-xs text-muted-foreground">
                Reviews belong to a business location. Add your first location in 10 seconds to get started.
              </p>
            </div>
            <Button size="sm" asChild>
              <Link href="/dashboard/locations">Add First Location</Link>
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {/* Add Single Review Form */}
      {addMode === "single" && locations.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Add a Customer Review</CardTitle>
            <CardDescription>
              Paste any review from Google, Yelp, or customer feedback to analyze and draft a reply.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleAddSingle} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="space-y-1">
                  <Label htmlFor="rev-loc">Location</Label>
                  <Select
                    id="rev-loc"
                    value={targetLocationId}
                    onChange={(e) => setTargetLocationId(e.target.value)}
                  >
                    {locations.map((loc) => (
                      <option key={loc.id} value={loc.id}>
                        {loc.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="rev-author">Reviewer Name</Label>
                  <Input
                    id="rev-author"
                    required
                    placeholder="e.g., Alex Morgan"
                    value={reviewerName}
                    onChange={(e) => setReviewerName(e.target.value)}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="rev-stars">Star Rating</Label>
                  <Select
                    id="rev-stars"
                    value={rating}
                    onChange={(e) => setRating(e.target.value)}
                  >
                    <option value="5">5 Stars — Excellent</option>
                    <option value="4">4 Stars — Good</option>
                    <option value="3">3 Stars — Mixed</option>
                    <option value="2">2 Stars — Poor</option>
                    <option value="1">1 Star — Very Bad / Suspicious</option>
                  </Select>
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="rev-body">Review Text</Label>
                <Textarea
                  id="rev-body"
                  required
                  rows={3}
                  placeholder="Paste the exact review comment here..."
                  value={reviewBody}
                  onChange={(e) => setReviewBody(e.target.value)}
                />
              </div>
              <div className="flex gap-2">
                <Button type="submit" disabled={submitting}>
                  {submitting ? "Saving..." : "Save Review"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setAddMode("none")}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      {/* Import CSV Form */}
      {addMode === "csv" && locations.length > 0 ? (
        <Card>
          <CardHeader className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
            <div>
              <CardTitle className="text-base">Import Reviews from CSV</CardTitle>
              <CardDescription>
                Upload a `.csv` file or paste CSV rows. Duplicates are automatically skipped.
              </CardDescription>
            </div>
            <Button variant="outline" size="sm" onClick={downloadCsvTemplate}>
              <Download className="h-3.5 w-3.5" />
              Download CSV Template
            </Button>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleImportCsv} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="csv-loc">Target Location</Label>
                  <Select
                    id="csv-loc"
                    value={targetLocationId}
                    onChange={(e) => setTargetLocationId(e.target.value)}
                  >
                    {locations.map((loc) => (
                      <option key={loc.id} value={loc.id}>
                        {loc.name}
                      </option>
                    ))}
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="csv-file">Choose CSV File (optional)</Label>
                  <Input
                    id="csv-file"
                    type="file"
                    accept=".csv,text/csv"
                    onChange={handleCsvFileUpload}
                  />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="csv-text">CSV Content</Label>
                <Textarea
                  id="csv-text"
                  required
                  rows={5}
                  placeholder="external_review_id,reviewer_display_name,star_rating,comment,published_at"
                  value={csvContent}
                  onChange={(e) => setCsvContent(e.target.value)}
                />
              </div>
              <div className="flex gap-2">
                <Button type="submit" disabled={submitting}>
                  {submitting ? "Importing..." : "Import Reviews"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setAddMode("none")}
                >
                  Cancel
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      {/* Inline AI Analysis Result Box */}
      {selectedAnalysis ? (
        <Card className="border-primary/40">
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <Brain className="h-4 w-4 text-primary" />
                AI Result for {selectedAnalysis.review.reviewer_display_name} (
                {selectedAnalysis.review.star_rating ?? selectedAnalysis.review.rating}★)
              </CardTitle>
              <CardDescription>
                Primary Classification:{" "}
                <span className="font-semibold text-foreground">
                  {String(selectedAnalysis.result.primary_classification || "").replaceAll("_", " ")}
                </span>{" "}
                &middot; Recommended Action:{" "}
                <span className="font-semibold text-foreground">
                  {String(selectedAnalysis.result.recommended_action || "").replaceAll("_", " ")}
                </span>
              </CardDescription>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setSelectedAnalysis(null)}
            >
              Close
            </Button>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-lg border border-border p-3">
                <p className="text-muted-foreground">Violation Likelihood</p>
                <p className="mt-1 text-lg font-bold">
                  {selectedAnalysis.result.scores?.violation_likelihood ?? 0} / 100
                </p>
              </div>
              <div className="rounded-lg border border-border p-3">
                <p className="text-muted-foreground">Evidence Strength</p>
                <p className="mt-1 text-lg font-bold">
                  {selectedAnalysis.result.scores?.evidence_strength ?? 0} / 100
                </p>
              </div>
              <div className="rounded-lg border border-border p-3">
                <p className="text-muted-foreground">Model Confidence</p>
                <p className="mt-1 text-lg font-bold">
                  {selectedAnalysis.result.scores?.model_confidence ?? 0} / 100
                </p>
              </div>
            </div>
            <p className="rounded-lg bg-muted/40 p-3 leading-relaxed">
              {selectedAnalysis.result.explanation}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" asChild>
                <Link href="/dashboard/responses">
                  <Sparkles className="h-3.5 w-3.5" />
                  Draft Customer Reply
                </Link>
              </Button>
              <Button variant="outline" size="sm" asChild>
                <Link href="/dashboard/reports">
                  <FileCheck2 className="h-3.5 w-3.5" />
                  Prepare Policy Report &amp; Upload Proof
                </Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Filter Bar & Reviews Table */}
      <Card>
        <CardHeader className="space-y-3">
          <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
            <CardTitle className="text-base">Stored Reviews ({total})</CardTitle>
            <div className="flex flex-wrap gap-2">
              <Input
                className="h-8 w-48 text-xs"
                placeholder="Search reviewer or text..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              <Select
                className="h-8 w-40 text-xs"
                value={filterLocationId}
                onChange={(e) => setFilterLocationId(e.target.value)}
              >
                <option value="">All locations</option>
                {locations.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </Select>
              <Select
                className="h-8 w-32 text-xs"
                value={filterRating}
                onChange={(e) => setFilterRating(e.target.value)}
              >
                <option value="">All ratings</option>
                <option value="5">5 Stars</option>
                <option value="4">4 Stars</option>
                <option value="3">3 Stars</option>
                <option value="2">2 Stars</option>
                <option value="1">1 Star</option>
              </Select>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {filteredReviews.length === 0 ? (
            <EmptyState
              title="No reviews yet"
              description="Click 'Add Review' or 'Import CSV' above (or connect Google Business Profile) to bring in real customer reviews."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Reviewer &amp; Location</TableHead>
                    <TableHead>Rating</TableHead>
                    <TableHead className="min-w-[260px]">Review Comment</TableHead>
                    <TableHead>Source / Date</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredReviews.map((rev) => (
                    <TableRow key={rev.id}>
                      <TableCell>
                        <div className="font-medium">
                          {rev.reviewer_display_name || "Anonymous"}
                        </div>
                        <div className="text-xs text-muted-foreground">
                          {locationMap.get(rev.location_id) || "Location"}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            (rev.star_rating ?? rev.rating) >= 4
                              ? "success"
                              : (rev.star_rating ?? rev.rating) <= 2
                                ? "destructive"
                                : "secondary"
                          }
                        >
                          {rev.star_rating ?? rev.rating} ★
                        </Badge>
                      </TableCell>
                      <TableCell className="max-w-md text-xs leading-relaxed">
                        <p className="line-clamp-3">{rev.comment || rev.body}</p>
                        {rev.owner_reply?.comment ? (
                          <p className="mt-1 rounded bg-muted/40 px-2 py-1 text-[11px] text-muted-foreground">
                            <span className="font-semibold text-foreground">Owner Reply:</span>{" "}
                            {rev.owner_reply.comment}
                          </p>
                        ) : null}
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        <Badge variant="outline" className="mb-1 text-[10px]">
                          {String(rev.data_origin || "manual").replaceAll("_", " ")}
                        </Badge>
                        <div>
                          {rev.created_at ? formatDateTimeShort(rev.created_at) : "—"}
                        </div>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-1.5">
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={analyzingId === rev.id}
                            onClick={() => void handleRunAiCheck(rev)}
                          >
                            <Brain className="h-3.5 w-3.5" />
                            {analyzingId === rev.id ? "Checking..." : "AI Check"}
                          </Button>
                          <Button size="sm" variant="ghost" asChild>
                            <Link href="/dashboard/responses">Reply</Link>
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
