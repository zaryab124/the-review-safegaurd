"use client";

import * as React from "react";
import { Download, RefreshCw } from "lucide-react";

import {
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AgencyReportsPage() {
  const { toast } = useToast();
  const [data, setData] = React.useState<Record<string, any> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAgencyAnalytics();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load agency reports.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleExport = async (format: "csv" | "pdf") => {
    try {
      await liveApi.exportAnalytics(format);
      toast({ title: `Exported ${format.toUpperCase()} report`, variant: "success" });
    } catch (err) {
      toast({
        title: "Export failed",
        description: err instanceof Error ? err.message : "Failed",
        variant: "destructive"
      });
    }
  };

  if (loading) return <DashboardSkeleton cards={3} />;
  if (error || !data) {
    return (
      <ErrorState
        title="Could not load consolidated reports"
        message={error || "No data available."}
        onRetry={() => void loadData()}
      />
    );
  }

  const dash = data.dashboard || {};
  const clients: Array<Record<string, any>> = data.agency?.client_comparison || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Consolidated Agency Reports</h1>
          <p className="text-sm text-muted-foreground">
            Compare all managed clients and export white-labeled PDF or CSV summaries.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => void handleExport("csv")}>
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
          <Button size="sm" onClick={() => void handleExport("pdf")}>
            <Download className="h-3.5 w-3.5" />
            Export PDF
          </Button>
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      <section className="grid gap-4 sm:grid-cols-3">
        <MetricCard label="Total Portfolio Reviews" value={String(dash.total_review_count ?? 0)} />
        <MetricCard
          label="Portfolio Average Rating"
          value={dash.total_review_count ? `${Number(dash.average_rating || 0).toFixed(2)} ★` : "—"}
        />
        <MetricCard
          label="Response Rate"
          value={`${Number(dash.response_rate_pct || 0).toFixed(0)}%`}
        />
      </section>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Client Comparison ({clients.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {clients.length === 0 ? (
            <EmptyState
              title="No client review metrics yet"
              description="Add clients, locations, and reviews to compare client performance here."
            />
          ) : (
            clients.map((c, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium">{c.client_name}</span>
                <span className="text-muted-foreground">
                  {c.review_count} reviews &middot; {Number(c.average_rating || 0).toFixed(1)} ★
                </span>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
