"use client";

import * as React from "react";
import {
  Activity,
  Building2,
  Database,
  Layers,
  Lock,
  RefreshCw,
  Server,
  ShieldCheck
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Separator
} from "@reviewguard/ui";

import {
  fetchFoundationTelemetry,
  type FoundationTelemetry
} from "@/lib/api-client";
import { publicEnv } from "@/lib/env";

interface StatusDashboardProps {
  initialTelemetry: FoundationTelemetry;
}

function statusBadgeVariant(
  status: string | undefined
): "success" | "warning" | "destructive" | "secondary" {
  if (status === "healthy" || status === "ok") return "success";
  if (status === "degraded") return "warning";
  if (status === "unhealthy" || status === "unavailable") return "destructive";
  return "secondary";
}

export function StatusDashboard({ initialTelemetry }: StatusDashboardProps) {
  const [telemetry, setTelemetry] =
    React.useState<FoundationTelemetry>(initialTelemetry);
  const [isRefreshing, setIsRefreshing] = React.useState(false);

  const handleRefresh = React.useCallback(async () => {
    setIsRefreshing(true);
    try {
      const updated = await fetchFoundationTelemetry(publicEnv.apiBaseUrl);
      setTelemetry(updated);
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  const health = telemetry.health.data;
  const readiness = telemetry.readiness.data;
  const modules = telemetry.modules.data?.modules ?? [];
  const dbCheck = readiness?.dependencies.database;
  const redisCheck = readiness?.dependencies.redis;
  const adapters = readiness ? Object.entries(readiness.adapters) : [];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-8 px-6 py-10">
      <header className="flex flex-col justify-between gap-4 border-b border-border pb-6 md:flex-row md:items-center">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="default">Phase 0 Foundation</Badge>
            <Badge variant="outline">{publicEnv.orgName}</Badge>
            <Badge variant="secondary">API v1</Badge>
          </div>
          <h1 className="flex items-center gap-3 text-3xl font-bold tracking-tight">
            <ShieldCheck className="h-8 w-8 text-primary" />
            {publicEnv.appName}
          </h1>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Multi-tenant AI reputation intelligence platform for identifying
            suspicious reviews, detecting potential policy violations,
            collecting verifiable evidence, and preparing legitimate review
            reports.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            onClick={handleRefresh}
            disabled={isRefreshing}
          >
            <RefreshCw
              className={`h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`}
            />
            {isRefreshing ? "Probing..." : "Refresh Health"}
          </Button>
          <Button asChild size="sm">
            <a
              href={`${publicEnv.apiBaseUrl}/docs`}
              target="_blank"
              rel="noreferrer"
            >
              OpenAPI v1 Docs
            </a>
          </Button>
        </div>
      </header>

      <section className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base">
                <Server className="h-4 w-4 text-primary" />
                FastAPI Backend
              </CardTitle>
              <Badge variant={statusBadgeVariant(health?.status)}>
                {health ? health.status : "unreachable"}
              </Badge>
            </div>
            <CardDescription>{publicEnv.apiBaseUrl}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            {health ? (
              <>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Version</span>
                  <span className="font-mono">{health.version}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Environment</span>
                  <span className="font-mono">{health.environment}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-muted-foreground">Uptime</span>
                  <span className="font-mono">{health.uptime_seconds}s</span>
                </div>
              </>
            ) : (
              <p className="text-xs text-muted-foreground">
                {telemetry.health.error || "Unable to reach backend API."}
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base">
                <Database className="h-4 w-4 text-primary" />
                PostgreSQL + RLS
              </CardTitle>
              <Badge variant={statusBadgeVariant(dbCheck?.status)}>
                {dbCheck?.status ?? "unknown"}
              </Badge>
            </div>
            <CardDescription>SQLAlchemy 2.0 + Alembic + FORCE RLS</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Latency</span>
              <span className="font-mono">
                {dbCheck?.latency_ms != null ? `${dbCheck.latency_ms} ms` : "—"}
              </span>
            </div>
            <p className="pt-1 text-xs text-muted-foreground">
              {dbCheck?.detail ??
                "Start PostgreSQL via Docker Compose to validate readiness."}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-center justify-between">
              <CardTitle className="flex items-center gap-2 text-base">
                <Activity className="h-4 w-4 text-primary" />
                Redis + ARQ Queue
              </CardTitle>
              <Badge variant={statusBadgeVariant(redisCheck?.status)}>
                {redisCheck?.status ?? "unknown"}
              </Badge>
            </div>
            <CardDescription>Async background job transport</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1 text-sm">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Latency</span>
              <span className="font-mono">
                {redisCheck?.latency_ms != null
                  ? `${redisCheck.latency_ms} ms`
                  : "—"}
              </span>
            </div>
            <p className="pt-1 text-xs text-muted-foreground">
              {redisCheck?.detail ??
                "Start Redis via Docker Compose to validate queue transport."}
            </p>
          </CardContent>
        </Card>
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <Layers className="h-5 w-5 text-primary" />
              Modular Domain Services
            </CardTitle>
            <CardDescription>
              Isolated service boundaries under <code>/services</code> with
              transparent development adapters.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {modules.length > 0 ? (
              modules.map((mod, idx) => (
                <div key={mod.id}>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="font-medium">{mod.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {mod.description}
                      </p>
                      <p className="mt-1 font-mono text-xs text-muted-foreground">
                        {mod.service_path}
                      </p>
                    </div>
                    <Badge
                      variant={
                        mod.adapter_mode === "production"
                          ? "success"
                          : "warning"
                      }
                    >
                      {mod.adapter_mode === "production"
                        ? "production"
                        : "dev adapter"}
                    </Badge>
                  </div>
                  {idx < modules.length - 1 ? (
                    <Separator className="mt-4" />
                  ) : null}
                </div>
              ))
            ) : (
              <p className="text-sm text-muted-foreground">
                Start the FastAPI backend to load live service capability
                metadata from <code>/api/v1/platform/modules</code>.
              </p>
            )}
          </CardContent>
        </Card>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-lg">
                <Building2 className="h-5 w-5 text-primary" />
                Multi-Tenant Isolation Hierarchy
              </CardTitle>
              <CardDescription>
                Shared PostgreSQL database protected by mandatory{" "}
                <code>tenant_id</code> keys and <code>FORCE ROW LEVEL SECURITY</code>.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-2 font-mono text-xs">
                <div className="rounded-md border border-border bg-muted/40 p-2.5">
                  tenants (root)
                </div>
                <div className="rounded-md border border-border bg-muted/40 p-2.5">
                  agencies (tenant_id)
                </div>
                <div className="rounded-md border border-border bg-muted/40 p-2.5">
                  businesses (tenant_id)
                </div>
                <div className="rounded-md border border-border bg-muted/40 p-2.5">
                  locations (tenant_id)
                </div>
                <div className="rounded-md border border-border bg-muted/40 p-2.5">
                  team_members (tenant_id)
                </div>
                <div className="rounded-md border border-border bg-muted/40 p-2.5">
                  audit_logs (tenant_id)
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                Runtime API queries execute under the least-privilege{" "}
                <code>reviewguard_app</code> role with transaction-scoped{" "}
                <code>SET LOCAL app.current_tenant_id</code>.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-lg">
                <Lock className="h-5 w-5 text-primary" />
                Active Integration Adapters
              </CardTitle>
              <CardDescription>
                No fake production integrations: unprovisioned credentials run
                explicitly labeled development adapters.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {adapters.length > 0 ? (
                adapters.map(([key, adapter]) => (
                  <div
                    key={key}
                    className="flex items-start justify-between gap-3 text-sm"
                  >
                    <div>
                      <p className="font-medium">{adapter.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {adapter.note}
                      </p>
                    </div>
                    <Badge
                      variant={
                        adapter.mode === "production" ? "success" : "warning"
                      }
                    >
                      {adapter.mode}
                    </Badge>
                  </div>
                ))
              ) : (
                <p className="text-xs text-muted-foreground">
                  Adapter statuses will populate once{" "}
                  <code>/api/v1/health/ready</code> responds.
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      </section>

      <footer className="flex flex-col items-start justify-between gap-2 border-t border-border pt-4 text-xs text-muted-foreground sm:flex-row sm:items-center">
        <span>
          {publicEnv.appName} v{publicEnv.appVersion} &middot; Owned by{" "}
          {publicEnv.orgName}
        </span>
        <span className="font-mono">
          Last probed: {new Date(telemetry.fetchedAt).toUTCString()}
        </span>
      </footer>
    </div>
  );
}
