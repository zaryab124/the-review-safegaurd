"use client";

import * as React from "react";
import { CreditCard, RefreshCw } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function BusinessBillingPage() {
  const { toast } = useToast();
  const [plans, setPlans] = React.useState<Array<Record<string, any>>>([]);
  const [sub, setSub] = React.useState<Record<string, any> | null>(null);
  const [usage, setUsage] = React.useState<Record<string, any> | null>(null);
  const [invoices, setInvoices] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [busyPlan, setBusyPlan] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [plansRes, subRes, usageRes, invRes] = await Promise.all([
        liveApi.listBillingPlans(),
        liveApi.getSubscription().catch(() => null),
        liveApi.getBillingUsage().catch(() => null),
        liveApi.listInvoices().catch(() => ({ items: [] }))
      ]);
      setPlans(plansRes.items || []);
      setSub(subRes?.subscription || subRes);
      setUsage(usageRes);
      setInvoices(invRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load billing details.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleChoosePlan = async (planCode: string) => {
    setBusyPlan(planCode);
    try {
      if (sub?.id) {
        await liveApi.changePlan(planCode, "monthly");
      } else {
        await liveApi.selectSubscription(planCode, "monthly");
      }
      toast({
        title: `Plan updated to ${planCode.toUpperCase()}`,
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Plan change failed",
        description: err instanceof Error ? err.message : "Could not change plan.",
        variant: "destructive"
      });
    } finally {
      setBusyPlan(null);
    }
  };

  const handleCancel = async () => {
    if (!window.confirm("Schedule subscription cancellation at the end of the current period?")) {
      return;
    }
    setBusyPlan("cancel");
    try {
      await liveApi.cancelSubscription("Requested by account owner");
      toast({ title: "Cancellation scheduled", variant: "default" });
      await loadData();
    } catch (err) {
      toast({
        title: "Cancel failed",
        description: err instanceof Error ? err.message : "Unable to cancel.",
        variant: "destructive"
      });
    } finally {
      setBusyPlan(null);
    }
  };

  if (loading) return <DashboardSkeleton cards={3} />;
  if (error) {
    return (
      <ErrorState
        title="Unable to load Plan & Billing"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  const currentPlanCode = sub?.plan_tier || "starter";
  const metrics: Array<Record<string, any>> = Array.isArray(usage?.metrics)
    ? usage.metrics
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Plan &amp; Billing</h1>
          <p className="text-sm text-muted-foreground">
            Manage your workspace plan, track real usage limits, and view invoices.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      {/* Active Subscription Summary */}
      <Card>
        <CardHeader className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <CreditCard className="h-4 w-4 text-primary" />
              Current Plan: {String(currentPlanCode).toUpperCase()}
            </CardTitle>
            <CardDescription>
              Status: {sub?.status || "active"} &middot; Billing cycle:{" "}
              {sub?.billing_cycle || "monthly"}
            </CardDescription>
          </div>
          {sub?.id && !sub?.cancel_at_period_end ? (
            <Button
              variant="outline"
              size="sm"
              disabled={busyPlan === "cancel"}
              onClick={() => void handleCancel()}
            >
              Cancel at Period End
            </Button>
          ) : null}
        </CardHeader>
        {metrics.length > 0 ? (
          <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {metrics.map((m) => (
              <div key={m.metric_name} className="rounded-lg border border-border p-3 text-xs">
                <p className="font-medium capitalize text-muted-foreground">
                  {String(m.metric_name).replaceAll("_", " ")}
                </p>
                <p className="mt-1 text-base font-bold">
                  {m.used} / {m.limit}
                </p>
              </div>
            ))}
          </CardContent>
        ) : null}
      </Card>

      {/* Plan Selector */}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {plans.map((p) => {
          const isCurrent = p.code === currentPlanCode;
          const price = p.is_custom_pricing
            ? "Custom"
            : `$${Math.round((p.monthly_price_cents || 0) / 100)}/mo`;
          return (
            <Card key={p.code} className={isCurrent ? "border-primary" : ""}>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-base">{p.display_name}</CardTitle>
                  {isCurrent ? <Badge variant="success">Current</Badge> : null}
                </div>
                <p className="text-2xl font-bold">{price}</p>
                <CardDescription className="text-xs">{p.description}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <ul className="space-y-1 text-muted-foreground">
                  <li>Up to {p.limits?.location_limit} locations</li>
                  <li>Up to {p.limits?.ai_analysis_limit} AI analyses / month</li>
                  <li>Up to {p.limits?.report_generation_limit} policy reports / month</li>
                  <li>{p.white_label_enabled ? "White-label branding included" : "Standard branding"}</li>
                </ul>
                {!p.is_custom_pricing ? (
                  <Button
                    size="sm"
                    variant={isCurrent ? "outline" : "default"}
                    className="w-full"
                    disabled={isCurrent || busyPlan === p.code}
                    onClick={() => void handleChoosePlan(p.code)}
                  >
                    {isCurrent
                      ? "Active Plan"
                      : busyPlan === p.code
                        ? "Updating..."
                        : `Switch to ${p.display_name}`}
                  </Button>
                ) : (
                  <Button size="sm" variant="outline" className="w-full" disabled>
                    Contact IMPACT Sales
                  </Button>
                )}
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Real Invoice History */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Invoice History ({invoices.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          {invoices.length === 0 ? (
            <p>No invoices generated yet.</p>
          ) : (
            invoices.map((inv) => (
              <div
                key={inv.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium text-foreground">
                  {inv.invoice_number} — ${(Number(inv.amount_due_cents || 0) / 100).toFixed(2)}{" "}
                  {inv.currency}
                </span>
                <Badge variant={inv.status === "paid" ? "success" : "secondary"}>
                  {inv.status}
                </Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
