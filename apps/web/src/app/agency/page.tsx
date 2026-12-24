"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Building2, MapPin, Palette, RefreshCw } from "lucide-react";

import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState
} from "@reviewguard/ui";

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AgencyOverviewPage() {
  const [workspace, setWorkspace] = React.useState<Record<string, any> | null>(null);
  const [usage, setUsage] = React.useState<Record<string, any> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ws, usg] = await Promise.all([
        liveApi.getAgencyWorkspace(),
        liveApi.getAgencyUsage().catch(() => null)
      ]);
      setWorkspace(ws);
      setUsage(usg);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load agency workspace.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <DashboardSkeleton cards={4} />;
  if (error || !workspace) {
    return (
      <ErrorState
        title="Could not load Agency Home"
        message={error || "Agency workspace unavailable."}
        onRetry={() => void loadData()}
      />
    );
  }

  const summary = workspace.summary || workspace;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Agency Overview</h1>
          <p className="text-sm text-muted-foreground">
            {workspace.agency_name || "Agency Workspace"} &middot; Manage clients, locations, and white-label branding.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" asChild>
            <Link href="/agency/clients">
              Manage Clients
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Active Clients"
          value={String(summary.total_clients ?? summary.client_count ?? 0)}
          delta="Isolated per client"
          icon={<Building2 className="h-4 w-4" />}
        />
        <MetricCard
          label="Client Locations"
          value={String(summary.total_locations ?? summary.location_count ?? 0)}
          delta="Across portfolio"
          icon={<MapPin className="h-4 w-4" />}
        />
        <MetricCard
          label="Team Members"
          value={String(summary.team_member_count ?? 1)}
          delta="Agency staff"
        />
        <MetricCard
          label="Reviews Monitored"
          value={String(usage?.total_reviews ?? summary.total_reviews ?? 0)}
          delta="All client locations"
        />
      </section>

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">1. Add Clients</CardTitle>
            <CardDescription>
              Create each client account and invite the client owner to manage their Google access.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button size="sm" asChild>
              <Link href="/agency/clients">Open Clients</Link>
            </Button>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">2. Consolidated Reports</CardTitle>
            <CardDescription>
              Compare client performance and export branded CSV or PDF reports.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button size="sm" variant="outline" asChild>
              <Link href="/agency/reports">Open Reports</Link>
            </Button>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Palette className="h-4 w-4 text-primary" />
              3. White-Label Branding
            </CardTitle>
            <CardDescription>
              Customize your agency logo, colors, login page, and PDF report header.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button size="sm" variant="outline" asChild>
              <Link href="/agency/white-label">Configure Branding</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
