"use client";

import * as React from "react";
import Link from "next/link";
import { Check, RefreshCw, Send, ShieldAlert, Sparkles } from "lucide-react";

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

export default function BusinessResponsesPage() {
  const { toast } = useToast();
  const [reviews, setReviews] = React.useState<Array<Record<string, any>>>([]);
  const [responses, setResponses] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  // Brand Voice state
  const [brandPersonality, setBrandPersonality] = React.useState(
    "Warm, attentive, and solution-oriented"
  );
  const [communicationStyle, setCommunicationStyle] = React.useState(
    "Concise, clear, and polite"
  );
  const [defaultTone, setDefaultTone] = React.useState("professional");
  const [wordsToAvoid, setWordsToAvoid] = React.useState("sorry for the inconvenience");
  const [guidelines, setGuidelines] = React.useState(
    "Thank every reviewer by name, avoid sharing private order details publicly, and invite unhappy customers to contact support."
  );
  const [savingVoice, setSavingVoice] = React.useState(false);

  // Generator state
  const [selectedReviewId, setSelectedReviewId] = React.useState("");
  const [tone, setTone] = React.useState("professional");
  const [preferredLength, setPreferredLength] = React.useState("medium");
  const [generating, setGenerating] = React.useState(false);

  // Draft editor map
  const [draftEdits, setDraftEdits] = React.useState<Record<string, string>>({});
  const [busyId, setBusyId] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [revRes, respRes, voiceRes] = await Promise.all([
        liveApi.listReviews({ page: 1, page_size: 50 }),
        liveApi.listResponses(),
        liveApi.getBrandVoice().catch(() => null)
      ]);
      const revItems = revRes.items || [];
      setReviews(revItems);
      if (!selectedReviewId && revItems.length > 0) {
        setSelectedReviewId(revItems[0].id);
      }
      const respItems = respRes.items || [];
      setResponses(respItems);
      const edits: Record<string, string> = {};
      for (const r of respItems) {
        edits[r.id] = r.draft_body || "";
      }
      setDraftEdits(edits);

      if (voiceRes) {
        if (voiceRes.brand_personality) setBrandPersonality(voiceRes.brand_personality);
        if (voiceRes.communication_style) setCommunicationStyle(voiceRes.communication_style);
        if (voiceRes.default_tone) setDefaultTone(voiceRes.default_tone);
        if (Array.isArray(voiceRes.words_to_avoid)) {
          setWordsToAvoid(voiceRes.words_to_avoid.join(", "));
        }
        if (voiceRes.customer_service_guidelines) {
          setGuidelines(voiceRes.customer_service_guidelines);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load Reply Studio.");
    } finally {
      setLoading(false);
    }
  }, [selectedReviewId]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveVoice = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingVoice(true);
    try {
      await liveApi.updateBrandVoice({
        brand_personality: brandPersonality,
        preferred_language: "auto",
        communication_style: communicationStyle,
        default_tone: defaultTone,
        words_to_avoid: wordsToAvoid
          .split(",")
          .map((w) => w.trim())
          .filter(Boolean),
        customer_service_guidelines: guidelines
      });
      toast({
        title: "Brand Voice saved",
        description: "All new AI replies will follow your business voice and rules.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Could not save Brand Voice",
        description: err instanceof Error ? err.message : "Save failed",
        variant: "destructive"
      });
    } finally {
      setSavingVoice(false);
    }
  };

  const handleGenerate = async () => {
    if (!selectedReviewId) return;
    setGenerating(true);
    try {
      await liveApi.generateResponse(selectedReviewId, {
        tone,
        preferred_length: preferredLength
      });
      toast({
        title: "AI reply draft created",
        description: "Review, edit if needed, and approve before publishing.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Generation failed",
        description: err instanceof Error ? err.message : "Could not generate reply.",
        variant: "destructive"
      });
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveDraft = async (responseId: string) => {
    setBusyId(responseId);
    try {
      await liveApi.updateResponseDraft(responseId, {
        draft_body: draftEdits[responseId]
      });
      toast({
        title: "Draft updated & privacy scanned",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Save failed",
        description: err instanceof Error ? err.message : "Unable to save draft.",
        variant: "destructive"
      });
    } finally {
      setBusyId(null);
    }
  };

  const handleApprove = async (responseId: string) => {
    setBusyId(responseId);
    try {
      await liveApi.approveResponse(responseId, {
        human_reviewed_sensitive: true,
        approval_note: "Reviewed and approved by workspace operator."
      });
      toast({
        title: "Reply approved",
        description: "You can now publish this reply or copy it.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Approval blocked",
        description: err instanceof Error ? err.message : "Resolve privacy warnings first.",
        variant: "destructive"
      });
    } finally {
      setBusyId(null);
    }
  };

  const handlePublish = async (responseId: string, publishToGoogle: boolean) => {
    setBusyId(responseId);
    try {
      await liveApi.publishResponse(responseId, publishToGoogle);
      toast({
        title: publishToGoogle ? "Published to Google Business Profile" : "Marked as Published",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Publish failed",
        description:
          err instanceof Error
            ? err.message
            : "Connect Google Business Profile first, or use Mark Published after posting manually.",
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
        title="Could not load Reply Studio"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Reply Studio</h1>
          <p className="text-sm text-muted-foreground">
            Step 4: Generate polite, privacy-checked replies in your brand voice. Nothing publishes without your approval.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {/* Generate Reply Card */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Sparkles className="h-4 w-4 text-primary" />
            Generate a Customer Reply
          </CardTitle>
          <CardDescription>
            Choose one of your saved reviews, pick a tone and length, and let AI write a draft.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {reviews.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              You don&apos;t have any reviews yet.{" "}
              <Link href="/dashboard/reviews" className="font-medium text-primary underline">
                Add or import reviews first.
              </Link>
            </p>
          ) : (
            <div className="grid gap-3 md:grid-cols-12">
              <div className="space-y-1 md:col-span-6">
                <Label htmlFor="resp-review">Select Review</Label>
                <Select
                  id="resp-review"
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
              </div>
              <div className="space-y-1 md:col-span-2">
                <Label htmlFor="resp-tone">Tone</Label>
                <Select
                  id="resp-tone"
                  value={tone}
                  onChange={(e) => setTone(e.target.value)}
                >
                  <option value="professional">Professional</option>
                  <option value="friendly">Friendly</option>
                  <option value="empathetic">Empathetic</option>
                  <option value="formal">Formal</option>
                </Select>
              </div>
              <div className="space-y-1 md:col-span-2">
                <Label htmlFor="resp-len">Length</Label>
                <Select
                  id="resp-len"
                  value={preferredLength}
                  onChange={(e) => setPreferredLength(e.target.value)}
                >
                  <option value="short">Short</option>
                  <option value="medium">Medium</option>
                  <option value="detailed">Detailed</option>
                </Select>
              </div>
              <div className="flex items-end md:col-span-2">
                <Button
                  className="w-full"
                  disabled={generating}
                  onClick={() => void handleGenerate()}
                >
                  {generating ? "Writing..." : "Generate Draft"}
                </Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Response Drafts List */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Your Reply Drafts ({responses.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {responses.length === 0 ? (
            <EmptyState
              title="No reply drafts yet"
              description="Select a review above and click 'Generate Draft' to write your first privacy-checked reply."
            />
          ) : (
            responses.map((item) => {
              const risks: Array<Record<string, any>> = Array.isArray(item.privacy_risks)
                ? item.privacy_risks
                : [];
              return (
                <div
                  key={item.id}
                  className="space-y-3 rounded-lg border border-border p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        variant={
                          item.status === "published"
                            ? "success"
                            : item.status === "approved"
                              ? "default"
                              : "secondary"
                        }
                      >
                        {String(item.status || "draft").toUpperCase()}
                      </Badge>
                      <Badge variant="outline">
                        {String(item.response_category || "").replaceAll("_", " ")}
                      </Badge>
                      <Badge variant="outline">{item.tone}</Badge>
                      {item.requires_human_intervention ? (
                        <Badge variant="warning">
                          <ShieldAlert className="mr-1 h-3 w-3" />
                          Sensitive — Human Review Required
                        </Badge>
                      ) : null}
                    </div>
                  </div>

                  {risks.length > 0 ? (
                    <div className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive">
                      <strong>Privacy Check Warning:</strong>{" "}
                      {risks.map((r) => r.description || r.risk_type).join("; ")}
                    </div>
                  ) : null}

                  <Textarea
                    rows={4}
                    value={draftEdits[item.id] ?? item.draft_body ?? ""}
                    onChange={(e) =>
                      setDraftEdits((prev) => ({ ...prev, [item.id]: e.target.value }))
                    }
                    disabled={item.status === "published"}
                  />

                  {item.status !== "published" ? (
                    <div className="flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyId === item.id}
                        onClick={() => void handleSaveDraft(item.id)}
                      >
                        Save Edits
                      </Button>
                      {item.status !== "approved" ? (
                        <Button
                          size="sm"
                          disabled={busyId === item.id}
                          onClick={() => void handleApprove(item.id)}
                        >
                          <Check className="h-3.5 w-3.5" />
                          Approve Reply
                        </Button>
                      ) : (
                        <>
                          <Button
                            size="sm"
                            disabled={busyId === item.id}
                            onClick={() => void handlePublish(item.id, true)}
                          >
                            <Send className="h-3.5 w-3.5" />
                            Publish to Google
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyId === item.id}
                            onClick={() => void handlePublish(item.id, false)}
                          >
                            Mark Published Manually
                          </Button>
                        </>
                      )}
                    </div>
                  ) : null}
                </div>
              );
            })
          )}
        </CardContent>
      </Card>

      {/* Brand Voice Settings */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Brand Voice Settings</CardTitle>
          <CardDescription>
            Customize how AI writes replies for your business.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSaveVoice} className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="bv-personality">Brand Personality</Label>
              <Input
                id="bv-personality"
                required
                value={brandPersonality}
                onChange={(e) => setBrandPersonality(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="bv-style">Communication Style</Label>
              <Input
                id="bv-style"
                required
                value={communicationStyle}
                onChange={(e) => setCommunicationStyle(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="bv-tone">Default Tone</Label>
              <Select
                id="bv-tone"
                value={defaultTone}
                onChange={(e) => setDefaultTone(e.target.value)}
              >
                <option value="professional">Professional</option>
                <option value="friendly">Friendly</option>
                <option value="empathetic">Empathetic</option>
                <option value="formal">Formal</option>
              </Select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="bv-avoid">Words to Avoid (comma-separated)</Label>
              <Input
                id="bv-avoid"
                value={wordsToAvoid}
                onChange={(e) => setWordsToAvoid(e.target.value)}
              />
            </div>
            <div className="space-y-1 md:col-span-2">
              <Label htmlFor="bv-guide">Customer Service Guidelines</Label>
              <Textarea
                id="bv-guide"
                required
                rows={2}
                value={guidelines}
                onChange={(e) => setGuidelines(e.target.value)}
              />
            </div>
            <div>
              <Button type="submit" size="sm" disabled={savingVoice}>
                {savingVoice ? "Saving..." : "Save Brand Voice"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
