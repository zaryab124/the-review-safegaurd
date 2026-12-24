"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Brain,
  CheckCircle2,
  Circle,
  FileCheck2,
  MapPin,
  MessageSquareQuote,
  RefreshCw,
  Sparkles,
  Star
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState
} from "@reviewguard/ui";

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { useAuth } from "@/lib/auth-context";
import { liveApi } from "@/lib/live-api";

export default function BusinessHomePage() {
  const { activeMembership, user } = useAuth();
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [locationsCount, setLocationsCount] = React.useState(0);
  const [analytics, setAnalytics] = React.useState<Record<string, any> | null>(null);
  const [reportsAnalytics, setReportsAnalytics] = React.useState<Record<string, any> | null>(null);
  const [responsesCount, setResponsesCount] = React.useState(0);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [locs, dash, rep, resps] = await Promise.all([
        liveApi.listLocations(),
        liveApi.getAnalyticsDashboard(),
        liveApi.getReportsAnalytics(),
        liveApi.listResponses()
      ]);
      setLocationsCount(locs.items.length);
      setAnalytics(dash);
      setReportsAnalytics(rep);
      setResponsesCount(resps.items.length);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workspace overview.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <DashboardSkeleton cards={4} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load your workspace"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  const kpis = analytics?.dashboard || {};
  const totalReviews = Number(kpis.total_review_count || 0);
  const avgRating = Number(kpis.average_rating || 0);
  const potentialViolations = Number(kpis.potential_policy_violations_total || 0);
  const responseRate = Number(kpis.response_rate_pct || 0);
  const totalReports = Number(reportsAnalytics?.cases_detected || reportsAnalytics?.total_reports || 0);
  const insights: Array<{ title?: string; message?: string; category?: string }> =
    Array.isArray(analytics?.ai_insights) ? analytics.ai_insights : [];

  const checklist = [
    {
      done: locationsCount > 0,
      step: "Step 1",
      title: "Add your business location",
      description: "Create a location (e.g., Downtown Store or Main Clinic) or connect Google Business Profile.",
      href: "/dashboard/locations",
      cta: locationsCount > 0 ? "Manage Locations" : "Add Location"
    },
    {
      done: totalReviews > 0,
      step: "Step 2",
      title: "Add or import customer reviews",
      description: "Paste a review directly, upload a CSV file, or sync from Google Business Profile.",
      href: "/dashboard/reviews",
      cta: totalReviews > 0 ? "View Reviews" : "Add Reviews"
    },
    {
      done: potentialViolations > 0 || totalReports > 0 || totalReviews > 0,
      step: "Step 3",
      title: "Check reviews with AI",
      description: "Detect spam, fake reviews, threats, or genuine customer complaints in one click.",
      href: "/dashboard/intelligence",
      cta: "Open AI Check"
    },
    {
      done: responsesCount > 0 || totalReports > 0,
      step: "Step 4",
      title: "Reply to customers or prepare a policy report",
      description: "Draft polite replies in Reply Studio or gather proof in Reports & Evidence.",
      href: "/dashboard/responses",
      cta: "Open Reply Studio"
    }
  ];

  const completedSteps = checklist.filter((c) => c.done).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Welcome, {user?.full_name}
          </h1>
          <p className="text-sm text-muted-foreground">
            Workspace: <span className="font-medium text-foreground">{activeMembership?.tenant_name}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button variant="outline" size="sm" asChild>
            <Link href="/dashboard/guide">
              <BookOpen className="h-3.5 w-3.5" />
              Working Flow Guide
            </Link>
          </Button>
          <Button size="sm" asChild>
            <Link href="/dashboard/reviews">
              Add / Manage Reviews
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>

      {/* Live KPI Cards */}
      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Business Locations"
          value={String(locationsCount)}
          delta={locationsCount === 0 ? "Add your first location" : "Active in workspace"}
          tone="default"
          icon={<MapPin className="h-4 w-4" />}
        />
        <MetricCard
          label="Total Reviews"
          value={String(totalReviews)}
          delta={totalReviews === 0 ? "Import CSV or add review" : `Avg ${avgRating.toFixed(1)} ★`}
          tone={totalReviews > 0 ? "positive" : "default"}
          icon={<MessageSquareQuote className="h-4 w-4" />}
        />
        <MetricCard
          label="Potential Policy Violations"
          value={String(potentialViolations)}
          delta={`${totalReports} report draft(s)`}
          tone={potentialViolations > 0 ? "danger" : "default"}
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <MetricCard
          label="Reply Response Rate"
          value={`${responseRate.toFixed(0)}%`}
          delta={`${responsesCount} reply draft(s)`}
          tone={responseRate >= 80 ? "positive" : "default"}
          icon={<Star className="h-4 w-4" />}
        />
      </section>

      {/* Guided Getting Started Flow */}
      <Card>
        <CardHeader className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
          <div>
            <CardTitle className="text-base">Quick Start Checklist</CardTitle>
            <CardDescription>
              Follow these 4 simple steps to start managing your reviews—no technical setup needed.
            </CardDescription>
          </div>
          <Badge variant={completedSteps === 4 ? "success" : "secondary"}>
            {completedSteps} of 4 completed
          </Badge>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-2">
          {checklist.map((item) => (
            <div
              key={item.step}
              className="flex items-start justify-between gap-3 rounded-lg border border-border p-4"
            >
              <div className="flex items-start gap-3">
                {item.done ? (
                  <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
                ) : (
                  <Circle className="mt-0.5 h-5 w-5 shrink-0 text-muted-foreground" />
                )}
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-primary">
                    {item.step}
                  </p>
                  <p className="text-sm font-semibold">{item.title}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {item.description}
                  </p>
                </div>
              </div>
              <Button variant={item.done ? "outline" : "default"} size="sm" asChild>
                <Link href={item.href}>{item.cta}</Link>
              </Button>
            </div>
          ))}
        </CardContent>
      </Card>

      {/* Real Grounded Insights or Clean Empty State */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Brain className="h-4 w-4 text-primary" />
              AI Insights from Your Reviews
            </CardTitle>
            <CardDescription>
              Automatically generated strictly from your actual stored reviews.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {insights.length === 0 ? (
              <p className="rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground">
                No insights yet. Once you add or sync reviews, AI ReviewGuard will highlight
                recurring customer themes and emerging issues here.
              </p>
            ) : (
              insights.slice(0, 4).map((ins, idx) => (
                <div key={idx} className="rounded-lg border border-border bg-muted/25 p-3 text-xs">
                  <p className="font-semibold text-foreground">{ins.title || "Customer Insight"}</p>
                  <p className="mt-1 text-muted-foreground">{ins.message}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Quick Actions</CardTitle>
            <CardDescription>Jump straight into common daily tasks.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2">
            <Button variant="outline" className="justify-start" asChild>
              <Link href="/dashboard/intelligence">
                <Brain className="h-4 w-4 text-primary" />
                Paste & Check a Review
              </Link>
            </Button>
            <Button variant="outline" className="justify-start" asChild>
              <Link href="/dashboard/responses">
                <Sparkles className="h-4 w-4 text-primary" />
                Generate Customer Reply
              </Link>
            </Button>
            <Button variant="outline" className="justify-start" asChild>
              <Link href="/dashboard/reports">
                <FileCheck2 className="h-4 w-4 text-primary" />
                Upload Proof & Report
              </Link>
            </Button>
            <Button variant="outline" className="justify-start" asChild>
              <Link href="/dashboard/analytics">
                <ArrowRight className="h-4 w-4 text-primary" />
                Export CSV / PDF Report
              </Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
