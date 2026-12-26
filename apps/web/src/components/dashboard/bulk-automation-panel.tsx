"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Building2,
  Check,
  CheckCircle2,
  CheckSquare,
  Copy,
  Download,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Globe,
  Layers,
  Plug,
  ShieldAlert,
  ShieldCheck,
  Square,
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

import {
  liveApi,
  type BulkActiveLocationData,
  type BulkAppealPackResponse,
  type BulkClassifiedReview,
  type BulkWorkspaceResponse
} from "@/lib/live-api";

type ImportTab = "paste" | "file" | "google";

const STAR_META: Record<
  number,
  { label: string; short: string; ring: string; badge: "destructive" | "warning" | "default" | "success" }
> = {
  1: { label: "1-Star Reviews", short: "1★", ring: "border-destructive/40", badge: "destructive" },
  2: { label: "2-Star Reviews", short: "2★", ring: "border-amber-500/40", badge: "warning" },
  3: { label: "3-Star Reviews", short: "3★", ring: "border-amber-400/40", badge: "warning" },
  4: { label: "4-Star Reviews", short: "4★", ring: "border-primary/30", badge: "default" },
  5: { label: "5-Star Reviews", short: "5★", ring: "border-emerald-500/40", badge: "success" }
};

const VERDICT_BADGE: Record<
  BulkClassifiedReview["verdict_level"],
  { label: string; variant: "destructive" | "warning" | "default" | "success" }
> = {
  strong_removal_case: { label: "Strong Removal Case", variant: "destructive" },
  needs_proof: { label: "Needs Quick Proof", variant: "warning" },
  reply_recommended: { label: "Real Customer Complaint", variant: "default" },
  positive_review: { label: "Positive Review", variant: "success" }
};

function friendlyStatus(status: string): { label: string; variant: "default" | "success" | "warning" | "destructive" } {
  switch (status) {
    case "APPROVED":
      return { label: "Appeal Ready", variant: "warning" };
    case "SUBMITTED_EXTERNALLY":
    case "UNDER_REVIEW":
      return { label: "Submitted to Google", variant: "default" };
    case "REMOVED":
      return { label: "Removed by Google!", variant: "success" };
    case "NOT_REMOVED":
      return { label: "Google Kept Review", variant: "destructive" };
    case "APPEALED":
      return { label: "Escalated Appeal", variant: "warning" };
    default:
      return { label: "Classified", variant: "default" };
  }
}

export function BulkAutomationPanel() {
  const { toast } = useToast();
  const appealSectionRef = React.useRef<HTMLDivElement | null>(null);

  const [workspace, setWorkspace] = React.useState<BulkWorkspaceResponse | null>(null);
  const [active, setActive] = React.useState<BulkActiveLocationData | null>(null);
  const [loadingWs, setLoadingWs] = React.useState(true);

  // Step 1: Business Link / Location Intake
  const [businessInput, setBusinessInput] = React.useState("");
  const [importTab, setImportTab] = React.useState<ImportTab>("paste");
  const [plainReviewsText, setPlainReviewsText] = React.useState("");
  const [fileContent, setFileContent] = React.useState("");
  const [fileName, setFileName] = React.useState("");
  const [submittingLoad, setSubmittingLoad] = React.useState(false);
  const [connectingGbp, setConnectingGbp] = React.useState(false);
  const [syncingGbp, setSyncingGbp] = React.useState(false);
  const [syncNotice, setSyncNotice] = React.useState<string | null>(null);

  // Step 2 & 3: Star Bucket Filter & Selection
  const [selectedStarTab, setSelectedStarTab] = React.useState<number | "all">(1);
  const [selectedReviewIds, setSelectedReviewIds] = React.useState<Set<string>>(new Set());
  const [onlyViolationsMode, setOnlyViolationsMode] = React.useState(false);
  const [notCustomersNote, setNotCustomersNote] = React.useState("");

  // Step 4: Master Bulk Appeal Pack
  const [preparingAppeal, setPreparingAppeal] = React.useState(false);
  const [appealPack, setAppealPack] = React.useState<BulkAppealPackResponse | null>(null);
  const [appealDraftText, setAppealDraftText] = React.useState("");
  const [activeAppealStars, setActiveAppealStars] = React.useState<number[]>([1, 2, 3]);
  const [copiedKey, setCopiedKey] = React.useState<string | null>(null);
  const [exportingFormat, setExportingFormat] = React.useState<"pdf" | "csv" | "txt" | null>(null);
  const [markingBatch, setMarkingBatch] = React.useState(false);
  const [batchSubmitted, setBatchSubmitted] = React.useState(false);

  const hydrateFromWorkspace = React.useCallback((ws: BulkWorkspaceResponse) => {
    setWorkspace(ws);
    setActive(ws.active);
    if (ws.active) {
      setBusinessInput(
        ws.active.location.website_url ||
          ws.active.location.google_maps_url ||
          ws.active.location.name
      );
      // Pick first star bucket that has reviews (preferring 1★ -> 2★ -> 3★ -> all)
      const firstPopulated = [1, 2, 3, 4, 5].find(
        (s) => (ws.active?.summary.by_star[String(s)]?.total || 0) > 0
      );
      setSelectedStarTab(firstPopulated ?? 1);
      // Pre-select all appeal-eligible low-star reviews
      const initialSel = new Set<string>();
      for (const s of ["1", "2", "3"]) {
        for (const r of ws.active.buckets[s] || []) {
          if (r.appeal_eligible) initialSel.add(r.review_id);
        }
      }
      setSelectedReviewIds(initialSel);
    }
  }, []);

  const loadWorkspace = React.useCallback(
    async (locationId?: string) => {
      setLoadingWs(true);
      try {
        const ws = await liveApi.getBulkWorkspace(locationId);
        hydrateFromWorkspace(ws);
      } catch (err) {
        toast({
          title: "Could not load workspace",
          description: err instanceof Error ? err.message : "Please refresh.",
          variant: "destructive"
        });
      } finally {
        setLoadingWs(false);
      }
    },
    [hydrateFromWorkspace, toast]
  );

  React.useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setFileContent(text);
      setFileName(file.name);
      toast({
        title: `Loaded ${file.name}`,
        description: "Now click 'Load Business & Auto-Classify All Reviews' below.",
        variant: "success"
      });
    } catch {
      toast({
        title: "Could not read file",
        description: "Please select a .csv or .json (Google Takeout) file.",
        variant: "destructive"
      });
    }
  };

  const handleConnectGoogleOAuth = async () => {
    setConnectingGbp(true);
    try {
      const start = await liveApi.startGbpOAuth();
      if (start.mode === "production" && start.authorization_url) {
        window.location.href = start.authorization_url;
        return;
      }
      toast({
        title: "Add Google OAuth Credentials in Vercel First",
        description:
          "Set GOOGLE_GBP_MODE=production, GOOGLE_GBP_CLIENT_ID, and GOOGLE_GBP_CLIENT_SECRET on Vercel (ai-reviewguard-api), then click Connect again.",
        variant: "default"
      });
    } catch (err) {
      toast({
        title: "Could not start Google connection",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "destructive"
      });
    } finally {
      setConnectingGbp(false);
    }
  };

  const handleSyncGbpNow = async () => {
    setSyncingGbp(true);
    setAppealPack(null);
    setBatchSubmitted(false);
    try {
      const res = await liveApi.syncBulkGbp();
      const summary = `Synced ${res.locations_synced} Google location(s), pulled ${res.reviews_created} new review(s), and classified ${res.classified_count} review(s) into 1★–5★ buckets!`;
      setSyncNotice(summary);
      const ws = await liveApi.getBulkWorkspace(res.active?.location.id);
      hydrateFromWorkspace(ws);
      toast({
        title: "Google Reviews Synced & Classified!",
        description: summary,
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Google Sync Failed",
        description: err instanceof Error ? err.message : "Connect your Google account first.",
        variant: "destructive"
      });
    } finally {
      setSyncingGbp(false);
    }
  };

  const handleLoadAndClassify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!businessInput.trim() && !active?.location.id) {
      toast({
        title: "Enter your business link or location",
        description: "Paste your website URL, Google Maps link, or business name & city.",
        variant: "destructive"
      });
      return;
    }
    setSubmittingLoad(true);
    setAppealPack(null);
    setBatchSubmitted(false);
    try {
      const res = await liveApi.loadBulkLocation({
        business_input: businessInput.trim() || undefined,
        existing_location_id: !businessInput.trim() ? active?.location.id : undefined,
        csv_or_json_content: importTab === "file" && fileContent.trim() ? fileContent : undefined,
        plain_text_reviews: importTab === "paste" && plainReviewsText.trim() ? plainReviewsText : undefined,
        auto_analyze: true
      });
      setSyncNotice(res.honest_sync_notice);
      setPlainReviewsText("");
      setFileContent("");
      setFileName("");

      const refreshed = await liveApi.getBulkWorkspace(res.active.location.id);
      hydrateFromWorkspace(refreshed);

      toast({
        title:
          res.imported_count > 0
            ? `Auto-classified ${res.imported_count} review(s) into 1★–5★ buckets!`
            : `Location ready: ${res.active.location.name}`,
        description: res.honest_sync_notice,
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Could not process location",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "destructive"
      });
    } finally {
      setSubmittingLoad(false);
    }
  };

  // All reviews currently visible in the selected star tab
  const visibleReviews: BulkClassifiedReview[] = React.useMemo(() => {
    if (!active) return [];
    if (selectedStarTab === "all") {
      return ["1", "2", "3", "4", "5"].flatMap((k) => active.buckets[k] || []);
    }
    return active.buckets[String(selectedStarTab)] || [];
  }, [active, selectedStarTab]);

  const toggleReviewSelection = (id: string) => {
    setSelectedReviewIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectAllVisible = () => {
    setSelectedReviewIds((prev) => {
      const next = new Set(prev);
      for (const r of visibleReviews) next.add(r.review_id);
      return next;
    });
  };

  const selectOnlyAppealableVisible = () => {
    setSelectedReviewIds((prev) => {
      const next = new Set(prev);
      for (const r of visibleReviews) {
        if (r.appeal_eligible) next.add(r.review_id);
        else next.delete(r.review_id);
      }
      return next;
    });
  };

  const clearVisibleSelection = () => {
    setSelectedReviewIds((prev) => {
      const next = new Set(prev);
      for (const r of visibleReviews) next.delete(r.review_id);
      return next;
    });
  };

  const triggerBulkAppeal = async (stars: number[], explicitReviewIds?: string[]) => {
    if (!active) return;
    setPreparingAppeal(true);
    setBatchSubmitted(false);
    try {
      const pack = await liveApi.prepareBulkAppealPack({
        location_id: active.location.id,
        star_ratings: stars,
        review_ids: explicitReviewIds && explicitReviewIds.length > 0 ? explicitReviewIds : undefined,
        only_policy_violations: explicitReviewIds ? false : onlyViolationsMode,
        not_real_customers_note: notCustomersNote.trim() || undefined
      });
      setAppealPack(pack);
      setAppealDraftText(pack.master_appeal_text);
      setActiveAppealStars(stars);
      toast({
        title: `Bulk Appeal Pack Ready (${pack.case_count} reviews)!`,
        description: "Copy the master appeal or download the PDF dossier to submit to Google in one go.",
        variant: "success"
      });
      setTimeout(() => {
        appealSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 100);
      // Refresh workspace badges quietly
      const ws = await liveApi.getBulkWorkspace(active.location.id);
      setWorkspace(ws);
      setActive(ws.active);
    } catch (err) {
      toast({
        title: "Could not prepare bulk appeal",
        description: err instanceof Error ? err.message : "Make sure matching reviews are loaded first.",
        variant: "destructive"
      });
    } finally {
      setPreparingAppeal(false);
    }
  };

  const handleExportPack = async (format: "pdf" | "csv" | "txt") => {
    if (!active || !appealPack) return;
    setExportingFormat(format);
    try {
      await liveApi.exportBulkAppealPack({
        location_id: active.location.id,
        star_ratings: activeAppealStars,
        review_ids: appealPack.cases.map((c) => c.review_id),
        only_policy_violations: false,
        not_real_customers_note: notCustomersNote.trim() || undefined,
        format
      });
      toast({
        title: `Downloaded Bulk Appeal ${format.toUpperCase()}!`,
        description:
          format === "pdf"
            ? "Attach this PDF file directly to Google Business Profile Support."
            : "Saved to your Downloads folder.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Export failed",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "destructive"
      });
    } finally {
      setExportingFormat(null);
    }
  };

  const handleMarkBatchSubmitted = async () => {
    if (!active || !appealPack || appealPack.report_ids.length === 0) return;
    setMarkingBatch(true);
    try {
      const res = await liveApi.bulkUpdateAppealStatus(
        appealPack.report_ids,
        "submitted",
        "Submitted in 1-click Bulk Appeal Pack."
      );
      setBatchSubmitted(true);
      toast({
        title: `Marked ${res.updated_count} appeals as Submitted to Google!`,
        description: "All cases are now tracked in My Appeals & History.",
        variant: "success"
      });
      const ws = await liveApi.getBulkWorkspace(active.location.id);
      setWorkspace(ws);
      setActive(ws.active);
    } catch (err) {
      toast({
        title: "Could not update batch status",
        description: err instanceof Error ? err.message : "Please try again.",
        variant: "destructive"
      });
    } finally {
      setMarkingBatch(false);
    }
  };

  const copyText = async (text: string, key: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      toast({ title: `${label} copied!`, variant: "success" });
      setTimeout(() => setCopiedKey(null), 2200);
    } catch {
      toast({ title: "Copy manually from the text box", variant: "default" });
    }
  };

  const selectedVisibleCount = visibleReviews.filter((r) =>
    selectedReviewIds.has(r.review_id)
  ).length;
  const lowStarTotalCount = active
    ? (active.summary.by_star["1"]?.total || 0) +
      (active.summary.by_star["2"]?.total || 0) +
      (active.summary.by_star["3"]?.total || 0)
    : 0;

  return (
    <div className="space-y-6">
      {/* Saved Locations Switcher (if business has 1+ locations) */}
      {workspace && workspace.locations.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border bg-muted/20 px-3.5 py-2.5">
          <span className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
            <Building2 className="h-3.5 w-3.5" />
            Your Business Locations:
          </span>
          {workspace.locations.map((loc) => {
            const isCurrent = active?.location.id === loc.id;
            return (
              <button
                key={loc.id}
                type="button"
                onClick={() => void loadWorkspace(loc.id)}
                className={cn(
                  "rounded-lg border px-3 py-1 text-xs font-medium transition-colors",
                  isCurrent
                    ? "border-primary bg-primary text-primary-foreground"
                    : "border-border bg-background text-foreground hover:bg-muted"
                )}
              >
                {loc.name} ({loc.review_total_count})
              </button>
            );
          })}
        </div>
      ) : null}

      {/* STEP 1: ENTER BUSINESS LINK / LOCATION + LOAD ALL REVIEWS IN BULK */}
      <Card className="border-border shadow-xs">
        <CardHeader className="pb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base sm:text-lg">
              <Globe className="h-5 w-5 text-primary" />
              Step 1: Enter Your Business Website or Google Location &amp; Load Reviews
            </CardTitle>
            {workspace?.gbp_connected ? (
              <Badge variant="success">Google Business Auto-Sync Connected</Badge>
            ) : workspace?.places_api_configured ? (
              <Badge variant="success">Google Places Auto-Fetch Active</Badge>
            ) : (
              <Badge variant="warning">Auto-Fetch API Key Not Connected Yet</Badge>
            )}
          </div>
          <CardDescription>
            Paste your business website link, Google Maps link, or business name once. Then load your reviews in bulk (Google Auto-Fetch once connected, or paste/upload CSV &amp; Google Takeout right now) to classify every 1★–5★ review automatically.
          </CardDescription>
          {workspace && !workspace.places_api_configured && !workspace.gbp_connected ? (
            <div className="mt-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-foreground leading-relaxed">
              <strong>Why typing only a URL shows 0 reviews right now:</strong> Google requires an official API key before any server can auto-fetch reviews from a link. Add{" "}
              <code className="rounded bg-background/80 px-1 py-0.5 font-mono text-[11px]">
                GOOGLE_PLACES_API_KEY
              </code>{" "}
              (or Google Business Profile OAuth keys) in Vercel to turn on 1-click link auto-fetch — OR use <strong>Paste All Reviews</strong> / <strong>Upload CSV or Google Takeout</strong> right below immediately.
            </div>
          ) : null}
        </CardHeader>
        <CardContent>
          <form onSubmit={handleLoadAndClassify} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="bulk-biz-input" className="text-sm font-semibold">
                Business Website Link, Google Maps Link, or Location Name &amp; City *
              </Label>
              <Input
                id="bulk-biz-input"
                placeholder="e.g. https://mybusiness.com  OR  https://maps.google.com/...  OR  Al Noor Clinic, Dubai"
                value={businessInput}
                onChange={(e) => setBusinessInput(e.target.value)}
              />
            </div>

            {/* 3 Clean Ways to Bring In All Reviews at Once */}
            <div className="space-y-3">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setImportTab("paste")}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors",
                    importTab === "paste"
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border text-muted-foreground hover:bg-muted"
                  )}
                >
                  <Layers className="h-3.5 w-3.5" />
                  Paste All Reviews at Once
                </button>
                <button
                  type="button"
                  onClick={() => setImportTab("file")}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors",
                    importTab === "file"
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border text-muted-foreground hover:bg-muted"
                  )}
                >
                  <Upload className="h-3.5 w-3.5" />
                  Upload CSV or Google Takeout File
                </button>
                <button
                  type="button"
                  onClick={() => setImportTab("google")}
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors",
                    importTab === "google"
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border text-muted-foreground hover:bg-muted"
                  )}
                >
                  <Plug className="h-3.5 w-3.5" />
                  Auto-Sync Google Account
                </button>
              </div>

              {importTab === "paste" ? (
                <div className="space-y-1.5">
                  <Label htmlFor="bulk-paste-box" className="text-xs font-medium text-muted-foreground">
                    Paste up to 250 reviews at once (one per line or separated by blank lines — include the stars like &ldquo;1 star | Reviewer | Text&rdquo; or &ldquo;2★ - Text&rdquo;):
                  </Label>
                  <Textarea
                    id="bulk-paste-box"
                    rows={5}
                    placeholder={
                      "1 star | FakeAccount | Go to https://competitor.example instead, promo SAVE50!\n2 stars | John D | Never visited this business, spam ad link...\n3 stars | Sara K | Food was decent but waiting area was crowded.\n4 stars | Ali M | Good service overall!"
                    }
                    value={plainReviewsText}
                    onChange={(e) => setPlainReviewsText(e.target.value)}
                    className="font-mono text-xs"
                  />
                </div>
              ) : null}

              {importTab === "file" ? (
                <div className="rounded-lg border border-dashed border-border bg-muted/20 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-medium text-foreground">
                      Choose a <strong>.CSV</strong> spreadsheet or <strong>Google Takeout .JSON</strong> export of your reviews:
                    </p>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => void liveApi.downloadBulkCsvTemplate()}
                    >
                      <Download className="h-3.5 w-3.5" />
                      Download CSV Template
                    </Button>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    <Input
                      type="file"
                      accept=".csv,.json,.txt"
                      onChange={handleFileChange}
                      className="max-w-sm text-xs"
                    />
                    {fileName ? <Badge variant="success">Ready: {fileName}</Badge> : null}
                  </div>
                </div>
              ) : null}

              {importTab === "google" ? (
                <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-3 text-xs">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="rounded-lg border border-border bg-background p-3 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">
                          1. Instant Link Lookup (Google Places API)
                        </span>
                        <Badge variant={workspace?.places_api_configured ? "success" : "warning"}>
                          {workspace?.places_api_configured ? "Active" : "Needs Key"}
                        </Badge>
                      </div>
                      <p className="text-muted-foreground leading-relaxed">
                        Type any business name, city, website, or Maps link in Box 1 and click Load to pull official Google Place info &amp; public reviews automatically.
                      </p>
                    </div>

                    <div className="rounded-lg border border-border bg-background p-3 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-foreground">
                          2. 100% Full Review Sync (Google Business OAuth)
                        </span>
                        <Badge
                          variant={
                            workspace?.gbp_connected
                              ? "success"
                              : workspace?.gbp_oauth_configured
                                ? "default"
                                : "warning"
                          }
                        >
                          {workspace?.gbp_connected
                            ? "Connected"
                            : workspace?.gbp_oauth_configured
                              ? "Ready to Connect"
                              : "Needs OAuth Keys"}
                        </Badge>
                      </div>
                      <p className="text-muted-foreground leading-relaxed">
                        Connect your official Google Business Profile once to pull ALL 1★–5★ reviews automatically and publish approved replies back to Google.
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {workspace?.gbp_connected ? (
                      <Button
                        type="button"
                        size="sm"
                        disabled={syncingGbp}
                        onClick={() => void handleSyncGbpNow()}
                      >
                        <ShieldCheck className="h-3.5 w-3.5" />
                        {syncingGbp
                          ? "Syncing All Google Reviews..."
                          : "1-Click Sync All Google Reviews Now"}
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        disabled={connectingGbp}
                        onClick={() => void handleConnectGoogleOAuth()}
                      >
                        <Plug className="h-3.5 w-3.5" />
                        {connectingGbp
                          ? "Opening Google Sign-In..."
                          : "Connect Google Business Profile (Official OAuth)"}
                      </Button>
                    )}

                    <Button type="button" size="sm" variant="outline" asChild>
                      <Link href="/dashboard/integrations/google-business-profile">
                        Manage Google Integration
                      </Link>
                    </Button>

                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        void copyText(
                          "https://reviewers-seven.vercel.app/dashboard/integrations/google-gbp/callback",
                          "redirect-uri",
                          "Google OAuth Redirect URI"
                        )
                      }
                    >
                      {copiedKey === "redirect-uri" ? (
                        <Check className="h-3.5 w-3.5" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                      Copy Redirect URI
                    </Button>
                  </div>
                </div>
              ) : null}
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button type="submit" size="lg" disabled={submittingLoad} className="min-w-[280px]">
                <ShieldCheck className="h-4 w-4" />
                {submittingLoad
                  ? "Loading & Auto-Classifying Reviews..."
                  : "Load Business & Auto-Classify All Reviews (1★–5★)"}
              </Button>
              {workspace?.gbp_connected ? (
                <Button
                  type="button"
                  size="lg"
                  variant="secondary"
                  disabled={syncingGbp}
                  onClick={() => void handleSyncGbpNow()}
                >
                  <Plug className="h-4 w-4" />
                  {syncingGbp ? "Syncing Google..." : "Sync All Google Business Reviews"}
                </Button>
              ) : null}
            </div>

            {syncNotice ? (
              <div className="rounded-lg border border-primary/30 bg-primary/5 px-3.5 py-2.5 text-xs text-foreground">
                {syncNotice}
              </div>
            ) : null}
          </form>
        </CardContent>
      </Card>

      {/* STEP 2: AUTOMATIC STAR BUCKETS (1★, 2★, 3★, 4★, 5★) + ONE-CLICK BULK APPEAL BUTTONS */}
      {loadingWs ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            Loading your classified star buckets...
          </CardContent>
        </Card>
      ) : active && active.summary.total_reviews > 0 ? (
        <>
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-lg font-bold tracking-tight">
                  Step 2: Classified Reviews by Star Rating — {active.location.name}
                </h2>
                <p className="text-xs text-muted-foreground">
                  {active.summary.total_reviews} total reviews classified ({active.summary.average_rating}★ avg) &middot;{" "}
                  <strong className="text-destructive">
                    {active.summary.total_appealable} rule-breaking review(s) ready for Google appeal
                  </strong>
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  disabled={preparingAppeal || lowStarTotalCount === 0}
                  onClick={() => void triggerBulkAppeal([1, 2, 3])}
                >
                  <ShieldAlert className="h-4 w-4" />
                  {preparingAppeal
                    ? "Building Pack..."
                    : `Appeal All 1★ + 2★ + 3★ Together (${lowStarTotalCount})`}
                </Button>
              </div>
            </div>

            {/* 5 Clickable Star Bucket Cards */}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              {[1, 2, 3, 4, 5].map((star) => {
                const stats = active.summary.by_star[String(star)] || {
                  total: 0,
                  appealable: 0,
                  genuine: 0,
                  submitted: 0,
                  removed: 0
                };
                const meta = STAR_META[star];
                const isSelected = selectedStarTab === star;
                return (
                  <div
                    key={star}
                    className={cn(
                      "flex flex-col justify-between rounded-xl border p-3.5 transition-all",
                      isSelected
                        ? "border-primary bg-primary/5 ring-2 ring-primary/20"
                        : `${meta.ring} bg-card hover:bg-muted/30`
                    )}
                  >
                    <button
                      type="button"
                      onClick={() => setSelectedStarTab(star)}
                      className="text-left"
                    >
                      <div className="flex items-center justify-between">
                        <span className="inline-flex items-center gap-1 text-sm font-bold">
                          <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                          {star} {star === 1 ? "Star" : "Stars"}
                        </span>
                        <Badge variant={stats.total > 0 ? meta.badge : "default"}>
                          {stats.total}
                        </Badge>
                      </div>
                      <div className="mt-2 space-y-0.5 text-[11px] text-muted-foreground">
                        <p>
                          Appeal-ready:{" "}
                          <strong className="text-foreground">{stats.appealable}</strong>
                        </p>
                        <p>
                          Submitted: <strong className="text-foreground">{stats.submitted}</strong>{" "}
                          &middot; Removed:{" "}
                          <strong className="text-emerald-600">{stats.removed}</strong>
                        </p>
                      </div>
                    </button>

                    {star <= 3 ? (
                      <Button
                        type="button"
                        size="sm"
                        variant={star === 1 ? "destructive" : "outline"}
                        className="mt-3 w-full text-xs"
                        disabled={preparingAppeal || stats.total === 0}
                        onClick={() => void triggerBulkAppeal([star])}
                      >
                        Appeal All {star}★ ({onlyViolationsMode ? stats.appealable : stats.total})
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        className="mt-3 w-full text-xs"
                        onClick={() => setSelectedStarTab(star)}
                      >
                        View {star}★ Replies ({stats.total})
                      </Button>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Smart Mode Toggle + Filter Pills */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/20 px-3.5 py-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setSelectedStarTab("all")}
                  className={cn(
                    "rounded-md px-2.5 py-1 font-medium",
                    selectedStarTab === "all"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:bg-muted"
                  )}
                >
                  Show All Stars ({active.summary.total_reviews})
                </button>
                <span className="text-muted-foreground">|</span>
                <label className="inline-flex cursor-pointer items-center gap-2 font-medium text-foreground">
                  <input
                    type="checkbox"
                    checked={onlyViolationsMode}
                    onChange={(e) => setOnlyViolationsMode(e.target.checked)}
                    className="h-3.5 w-3.5 accent-primary"
                  />
                  Smart Filter: Only include rule-breaking reviews in 1-click &ldquo;Appeal All&rdquo;
                </label>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={selectOnlyAppealableVisible}
                  className="text-primary hover:underline"
                >
                  Select appeal-ready
                </button>
                <span className="text-muted-foreground">&middot;</span>
                <button
                  type="button"
                  onClick={selectAllVisible}
                  className="text-primary hover:underline"
                >
                  Select all shown
                </button>
                <span className="text-muted-foreground">&middot;</span>
                <button
                  type="button"
                  onClick={clearVisibleSelection}
                  className="text-muted-foreground hover:underline"
                >
                  Clear
                </button>
              </div>
            </div>
          </div>

          {/* STEP 3: CLASSIFIED REVIEWS LIST FOR SELECTED STAR BUCKET */}
          <Card>
            <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="text-base">
                  {selectedStarTab === "all"
                    ? `All Classified Reviews (${visibleReviews.length})`
                    : `${STAR_META[selectedStarTab].label} (${visibleReviews.length})`}
                </CardTitle>
                <CardDescription>
                  Check or uncheck any review, then click &ldquo;Prepare Bulk Appeal&rdquo; to bundle them into ONE master Google appeal letter &amp; PDF dossier.
                </CardDescription>
              </div>
              <Button
                type="button"
                disabled={preparingAppeal || selectedVisibleCount === 0}
                onClick={() => {
                  const chosen = visibleReviews.filter((r) => selectedReviewIds.has(r.review_id));
                  const chosenStars = Array.from(new Set(chosen.map((r) => r.rating)));
                  void triggerBulkAppeal(
                    chosenStars,
                    chosen.map((r) => r.review_id)
                  );
                }}
              >
                <ShieldAlert className="h-4 w-4" />
                Prepare Bulk Appeal for Selected ({selectedVisibleCount})
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              {/* Optional Owner Note for Batch */}
              <div className="rounded-lg border border-border bg-muted/20 p-3">
                <Label htmlFor="bulk-not-customer" className="text-xs font-semibold">
                  Optional Factual Note Included in Your Bulk Appeal (e.g. &ldquo;None of these reviewers appear in our customer booking system&rdquo;):
                </Label>
                <Input
                  id="bulk-not-customer"
                  className="mt-1.5 bg-background text-xs"
                  placeholder="Optional: Add a short factual note that strengthens your bulk Google appeal..."
                  value={notCustomersNote}
                  onChange={(e) => setNotCustomersNote(e.target.value)}
                />
              </div>

              {visibleReviews.length === 0 ? (
                <p className="py-8 text-center text-sm text-muted-foreground">
                  No reviews in this star rating yet. Pick another star card above or upload more reviews in Step 1.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {visibleReviews.map((rev) => {
                    const checked = selectedReviewIds.has(rev.review_id);
                    const verdict = VERDICT_BADGE[rev.verdict_level];
                    const st = friendlyStatus(rev.report_status);
                    return (
                      <div
                        key={rev.review_id}
                        className={cn(
                          "rounded-xl border p-3.5 transition-colors",
                          checked ? "border-primary/50 bg-primary/[0.03]" : "border-border bg-card"
                        )}
                      >
                        <div className="flex items-start gap-3">
                          <button
                            type="button"
                            onClick={() => toggleReviewSelection(rev.review_id)}
                            className="mt-0.5 text-primary"
                            aria-label={`Select review by ${rev.reviewer_name}`}
                          >
                            {checked ? (
                              <CheckSquare className="h-4 w-4" />
                            ) : (
                              <Square className="h-4 w-4 text-muted-foreground" />
                            )}
                          </button>

                          <div className="min-w-0 flex-1 space-y-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-2">
                                <Badge variant={STAR_META[rev.rating]?.badge || "default"}>
                                  {rev.rating} ★
                                </Badge>
                                <span className="text-sm font-semibold text-foreground">
                                  {rev.reviewer_name}
                                </span>
                                <Badge variant={verdict.variant}>{verdict.label}</Badge>
                                <Badge variant={st.variant}>{st.label}</Badge>
                              </div>
                              <span className="text-[11px] text-muted-foreground">
                                {rev.published_at.slice(0, 10)}
                              </span>
                            </div>

                            <p className="text-sm text-foreground/90 leading-relaxed">
                              &ldquo;{rev.review_text}&rdquo;
                            </p>

                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                              <span>
                                <strong className="text-foreground">AI Reason:</strong>{" "}
                                {rev.plain_category} &middot; Policy: {rev.policy_name}
                              </span>
                              <div className="flex flex-wrap items-center gap-1.5">
                                {rev.customer_reply ? (
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    className="h-7 text-xs"
                                    onClick={() =>
                                      void copyText(
                                        rev.customer_reply || "",
                                        `reply-${rev.review_id}`,
                                        "Polite Reply"
                                      )
                                    }
                                  >
                                    {copiedKey === `reply-${rev.review_id}` ? (
                                      <Check className="h-3.5 w-3.5" />
                                    ) : (
                                      <Copy className="h-3.5 w-3.5" />
                                    )}
                                    Copy Polite Reply
                                  </Button>
                                ) : null}
                                <Button
                                  type="button"
                                  size="sm"
                                  variant="ghost"
                                  className="h-7 text-xs"
                                  onClick={() =>
                                    void copyText(
                                      rev.appeal_letter,
                                      `appeal-${rev.review_id}`,
                                      "Single Appeal Letter"
                                    )
                                  }
                                >
                                  {copiedKey === `appeal-${rev.review_id}` ? (
                                    <Check className="h-3.5 w-3.5" />
                                  ) : (
                                    <Copy className="h-3.5 w-3.5" />
                                  )}
                                  Copy Appeal
                                </Button>
                                {rev.google_review_url ? (
                                  <Button type="button" size="sm" variant="ghost" className="h-7 text-xs" asChild>
                                    <a href={rev.google_review_url} target="_blank" rel="noreferrer">
                                      Open Link
                                      <ExternalLink className="h-3 w-3" />
                                    </a>
                                  </Button>
                                ) : null}
                              </div>
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          {/* STEP 4: ONE-TIME MASTER BULK APPEAL PACK */}
          {appealPack ? (
            <div ref={appealSectionRef}>
              <Card className="border-2 border-primary/50 bg-primary/[0.02] shadow-sm">
                <CardHeader className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CardTitle className="flex items-center gap-2 text-lg">
                      <ShieldAlert className="h-5 w-5 text-primary" />
                      Step 3: Your Ready-to-Submit Master Bulk Google Appeal Pack
                    </CardTitle>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="default">{appealPack.case_count} Reviews Bundled</Badge>
                      {Object.entries(appealPack.star_breakdown).map(([star, count]) => (
                        <Badge key={star} variant="warning">
                          {star}★: {count}
                        </Badge>
                      ))}
                      {batchSubmitted ? <Badge variant="success">Batch Submitted!</Badge> : null}
                    </div>
                  </div>
                  <CardDescription className="text-sm text-foreground/90">
                    All selected reviews have been approved and bundled into ONE consolidated appeal below. Copy the text or download the PDF dossier, then submit it once to Google Business Profile Support.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-foreground">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                    <span>{appealPack.compliance_note}</span>
                  </div>

                  <Textarea
                    rows={14}
                    value={appealDraftText}
                    onChange={(e) => setAppealDraftText(e.target.value)}
                    className="bg-background font-mono text-xs leading-relaxed"
                  />

                  {/* 5 Clear 1-Click Bulk Action Buttons */}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      onClick={() =>
                        void copyText(appealDraftText, "master-bulk", "Master Bulk Appeal")
                      }
                    >
                      {copiedKey === "master-bulk" ? (
                        <Check className="h-4 w-4" />
                      ) : (
                        <Copy className="h-4 w-4" />
                      )}
                      {copiedKey === "master-bulk"
                        ? "Copied Master Appeal!"
                        : "1. Copy Full Bulk Appeal Text"}
                    </Button>

                    <Button
                      type="button"
                      variant="outline"
                      disabled={exportingFormat !== null}
                      onClick={() => void handleExportPack("pdf")}
                    >
                      <FileText className="h-4 w-4" />
                      {exportingFormat === "pdf"
                        ? "Building PDF..."
                        : "2. Download Bulk Appeal PDF"}
                    </Button>

                    <Button
                      type="button"
                      variant="outline"
                      disabled={exportingFormat !== null}
                      onClick={() => void handleExportPack("csv")}
                    >
                      <FileSpreadsheet className="h-4 w-4" />
                      {exportingFormat === "csv" ? "Exporting..." : "Download CSV"}
                    </Button>

                    <Button type="button" variant="outline" asChild>
                      <a
                        href={appealPack.official_google_bulk_support_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        3A. Open Google Bulk Support Form
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </Button>

                    <Button type="button" variant="ghost" asChild>
                      <a
                        href={appealPack.official_google_removal_tool_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        3B. Google Review Removal Tool
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </Button>

                    {!batchSubmitted ? (
                      <Button
                        type="button"
                        variant="secondary"
                        disabled={markingBatch}
                        onClick={() => void handleMarkBatchSubmitted()}
                      >
                        <CheckCircle2 className="h-4 w-4" />
                        {markingBatch
                          ? "Updating All..."
                          : `4. Mark All ${appealPack.case_count} Submitted to Google`}
                      </Button>
                    ) : null}
                  </div>

                  <p className="text-[11px] text-muted-foreground leading-relaxed">
                    <strong>How one-time bulk submission works on Google:</strong> Click{" "}
                    <strong>Download Bulk Appeal PDF</strong> +{" "}
                    <strong>Open Google Bulk Support Form</strong>, paste the Master Appeal summary, attach the single PDF dossier covering all {appealPack.case_count} reviews, and submit once. Then click{" "}
                    <strong>Mark All {appealPack.case_count} Submitted</strong> to track all of them together in{" "}
                    <Link href="/dashboard/cases" className="font-medium text-primary underline">
                      My Appeals &amp; History
                    </Link>
                    .
                  </p>
                </CardContent>
              </Card>
            </div>
          ) : null}
        </>
      ) : (
        <Card className="border-dashed">
          <CardContent className="py-10 text-center space-y-2">
            <Layers className="mx-auto h-8 w-8 text-muted-foreground/70" />
            <p className="text-sm font-semibold text-foreground">
              No reviews loaded yet for your business
            </p>
            <p className="mx-auto max-w-md text-xs text-muted-foreground">
              Enter your business website or Google Maps link above, paste your reviews or upload a CSV / Google Takeout file (or connect Google Business Profile), and click{" "}
              <strong>Load Business &amp; Auto-Classify All Reviews</strong> to immediately sort them into 1★–5★ buckets.
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
