"use client";

import * as React from "react";
import { BarChart3, Download, RefreshCw } from "lucide-react";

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
  Select,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function BusinessAnalyticsPage() {
  const { toast } = useToast();
  const [data, setData] = React.useState<Record<string, any> | null>(null);
  const [locationId, setLocationId] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [exporting, setExporting] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAnalyticsDashboard({
        location_id: locationId || undefined
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load analytics.");
    } finally {
      setLoading(false);
    }
  }, [locationId]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleExport = async (format: "csv" | "pdf") => {
    setExporting(true);
    try {
      await liveApi.exportAnalytics(format, locationId || undefined);
      toast({
        title: `${format.toUpperCase()} report downloaded`,
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Export failed",
        description: err instanceof Error ? err.message : "Unable to export report.",
        variant: "destructive"
      });
    } finally {
      setExporting(false);
    }
  };

  if (loading) return <DashboardSkeleton cards={4} />;
  if (error || !data) {
    return (
      <ErrorState
        title="Could not load analytics"
        message={error || "No analytics available."}
        onRetry={() => void loadData()}
      />
    );
  }

  const dash = data.dashboard || {};
  const adv = data.advanced || {};
  const locations: Array<{ id: string; name: string }> = data.available_locations || [];
  const complaints: Array<Record<string, any>> = adv.frequently_mentioned_complaints || [];
  const insights: Array<Record<string, any>> = data.ai_insights || [];
  const sentiment = dash.sentiment_distribution || {};
  const totalReviews = Number(dash.total_review_count || 0);

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Analytics &amp; Exports</h1>
          <p className="text-sm text-muted-foreground">
            Step 6: View real review metrics from your workspace and download CSV or PDF summaries.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select
            className="h-8 w-44 text-xs"
            value={locationId}
            onChange={(e) => setLocationId(e.target.value)}
          >
            <option value="">All locations</option>
            {locations.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </Select>
          <Button
            variant="outline"
            size="sm"
            disabled={exporting}
            onClick={() => void handleExport("csv")}
          >
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
          <Button
            size="sm"
            disabled={exporting}
            onClick={() => void handleExport("pdf")}
          >
            <Download className="h-3.5 w-3.5" />
            Export PDF
          </Button>
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Total Reviews"
          value={String(totalReviews)}
          delta="Stored in workspace"
          tone="default"
          icon={<BarChart3 className="h-4 w-4" />}
        />
        <MetricCard
          label="Average Rating"
          value={totalReviews > 0 ? `${Number(dash.average_rating || 0).toFixed(2)} ★` : "—"}
          delta="Across selected filter"
          tone="positive"
        />
        <MetricCard
          label="Response Rate"
          value={`${Number(dash.response_rate_pct || 0).toFixed(0)}%`}
          delta={`${dash.unresolved_customer_complaints_count ?? 0} unresolved complaints`}
          tone="default"
        />
        <MetricCard
          label="Potential Violations"
          value={String(dash.potential_policy_violations_total ?? 0)}
          delta="Flagged by AI Check"
          tone="danger"
        />
      </section>

      {totalReviews === 0 ? (
        <EmptyState
          title="No analytics data yet"
          description="Add or import reviews on the Reviews page to see live sentiment trends, recurring complaints, and downloadable PDF/CSV reports."
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Sentiment Breakdown</CardTitle>
              <CardDescription>Computed strictly from your real reviews.</CardDescription>
            </CardHeader>
            <CardContent className="grid grid-cols-3 gap-3 text-center text-xs">
              <div className="rounded-lg border border-border p-4">
                <p className="text-muted-foreground">Positive</p>
                <p className="mt-1 text-xl font-bold text-emerald-600">
                  {sentiment.positive ?? 0}
                </p>
              </div>
              <div className="rounded-lg border border-border p-4">
                <p className="text-muted-foreground">Neutral / Mixed</p>
                <p className="mt-1 text-xl font-bold">
                  {(sentiment.neutral ?? 0) + (sentiment.mixed ?? 0)}
                </p>
              </div>
              <div className="rounded-lg border border-border p-4">
                <p className="text-muted-foreground">Negative</p>
                <p className="mt-1 text-xl font-bold text-destructive">
                  {sentiment.negative ?? 0}
                </p>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Frequently Mentioned Complaints</CardTitle>
              <CardDescription>Top operational issues mentioned in negative reviews.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {complaints.length === 0 ? (
                <p className="text-muted-foreground">No recurring complaint clusters detected.</p>
              ) : (
                complaints.slice(0, 6).map((c) => (
                  <div
                    key={c.theme_key}
                    className="flex items-center justify-between rounded-lg border border-border p-2.5"
                  >
                    <span className="font-medium">{c.label}</span>
                    <Badge variant="outline">{c.mention_count} mention(s)</Badge>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle className="text-base">AI-Grounded Business Insights</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-xs">
              {insights.length === 0 ? (
                <p className="text-muted-foreground">
                  Add more reviews to generate grounded trend recommendations.
                </p>
              ) : (
                insights.map((ins, i) => (
                  <div key={i} className="rounded-lg border border-border bg-muted/25 p-3">
                    <p className="font-semibold text-foreground">{ins.title || "Insight"}</p>
                    <p className="mt-0.5 text-muted-foreground">{ins.message}</p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
