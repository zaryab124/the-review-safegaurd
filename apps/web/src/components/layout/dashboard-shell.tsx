"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Brain,
  Building2,
  CreditCard,
  FileCheck2,
  FileSpreadsheet,
  KeyRound,
  LayoutDashboard,
  Lock,
  LogOut,
  MapPin,
  Menu,
  MessageSquareQuote,
  Palette,
  Plug,
  ScrollText,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  X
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
  Select,
  cn,
  useToast
} from "@reviewguard/ui";

import { useAuth } from "@/lib/auth-context";

export type PortalKey = "business" | "agency" | "admin";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  exact?: boolean;
}

const PORTAL_NAV: Record<PortalKey, NavItem[]> = {
  business: [
    { href: "/dashboard", label: "Home", icon: LayoutDashboard, exact: true },
    { href: "/dashboard/guide", label: "How to Use (Guide)", icon: BookOpen },
    { href: "/dashboard/locations", label: "1. Locations", icon: MapPin },
    { href: "/dashboard/reviews", label: "2. Reviews", icon: MessageSquareQuote },
    { href: "/dashboard/intelligence", label: "3. AI Check", icon: Brain },
    { href: "/dashboard/responses", label: "4. Reply Studio", icon: Sparkles },
    { href: "/dashboard/reports", label: "5. Reports & Evidence", icon: FileCheck2 },
    { href: "/dashboard/analytics", label: "6. Analytics & Exports", icon: BarChart3 },
    { href: "/dashboard/integrations", label: "Google Connect", icon: Plug },
    { href: "/dashboard/team", label: "Team", icon: Users },
    { href: "/dashboard/billing", label: "Plan & Billing", icon: CreditCard },
    { href: "/dashboard/settings", label: "Account Settings", icon: Settings }
  ],
  agency: [
    { href: "/agency", label: "Agency Home", icon: LayoutDashboard, exact: true },
    { href: "/agency/clients", label: "Clients", icon: Building2 },
    { href: "/agency/locations", label: "Client Locations", icon: MapPin },
    { href: "/agency/reports", label: "Client Reports", icon: FileSpreadsheet },
    { href: "/agency/permissions", label: "Team Access", icon: KeyRound },
    { href: "/agency/white-label", label: "Brand & White-Label", icon: Palette },
    { href: "/dashboard/guide", label: "How to Use (Guide)", icon: BookOpen }
  ],
  admin: [
    { href: "/admin", label: "Platform Overview", icon: LayoutDashboard, exact: true },
    { href: "/admin/tenants", label: "Tenants & Users", icon: Building2 },
    { href: "/admin/integrations", label: "Integrations", icon: Plug },
    { href: "/admin/subscriptions", label: "Plans & Billing", icon: CreditCard },
    { href: "/admin/governance", label: "AI Prompts & Policies", icon: Brain },
    { href: "/admin/support", label: "Support Tickets", icon: MessageSquareQuote },
    { href: "/admin/usage", label: "Usage & Costs", icon: BarChart3 },
    { href: "/admin/monitoring", label: "System Health", icon: Activity },
    { href: "/admin/audit-logs", label: "Audit Logs", icon: ScrollText }
  ]
};

export interface DashboardShellProps {
  portal: PortalKey;
  children: React.ReactNode;
}

export function DashboardShell({ portal, children }: DashboardShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { toast } = useToast();
  const {
    user,
    activeMembership,
    isLoading,
    isAuthenticated,
    adminSession,
    logout,
    switchTenant,
    elevateAdmin,
    clearAdminSession
  } = useAuth();

  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [elevateReason, setElevateReason] = React.useState(
    "Routine platform operations and monitoring check"
  );
  const [elevating, setElevating] = React.useState(false);

  React.useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      const next = encodeURIComponent(pathname || "/dashboard");
      router.replace(`/login?next=${next}`);
    }
  }, [isLoading, isAuthenticated, pathname, router]);

  if (isLoading || !isAuthenticated || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background px-6">
        <div className="space-y-2 text-center">
          <ShieldCheck className="mx-auto h-8 w-8 animate-pulse text-primary" />
          <p className="text-sm font-medium text-foreground">
            Verifying your secure session...
          </p>
          <p className="text-xs text-muted-foreground">
            AI ReviewGuard by IMPACT Enterprise
          </p>
        </div>
      </div>
    );
  }

  const isAgencyWorkspace =
    activeMembership?.tenant_type === "marketing_agency" || user.is_super_admin;
  const workspaceName = activeMembership?.tenant_name || "My Workspace";
  const roleLabel = (activeMembership?.role || user.active_role || "MEMBER").replaceAll(
    "_",
    " "
  );
  const navItems = PORTAL_NAV[portal];

  const isActive = (item: NavItem) => {
    if (item.exact) return pathname === item.href;
    return pathname === item.href || pathname.startsWith(`${item.href}/`);
  };

  const handleSignOut = async () => {
    await logout();
    toast({
      title: "Signed out",
      description: "Your session has been securely closed.",
      variant: "default"
    });
    router.replace("/login");
  };

  const handleSwitchTenant = async (tenantId: string) => {
    try {
      const updated = await switchTenant(tenantId);
      const nextMem = updated?.memberships.find((m) => m.tenant_id === tenantId);
      toast({
        title: "Workspace switched",
        description: `Active workspace: ${nextMem?.tenant_name || "Updated"}`,
        variant: "success"
      });
      if (nextMem?.tenant_type === "marketing_agency") {
        router.push("/agency");
      } else {
        router.push("/dashboard");
      }
    } catch (err) {
      toast({
        title: "Unable to switch workspace",
        description: err instanceof Error ? err.message : "Switch failed",
        variant: "destructive"
      });
    }
  };

  const handleAdminElevate = async (e: React.FormEvent) => {
    e.preventDefault();
    setElevating(true);
    try {
      await elevateAdmin(elevateReason);
      toast({
        title: "Admin session elevated",
        description: "Privileged step-up admin token active for 30 minutes.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Admin elevation denied",
        description: err instanceof Error ? err.message : "Insufficient privileges",
        variant: "destructive"
      });
    } finally {
      setElevating(false);
    }
  };

  const renderNav = (onNavigate?: () => void) => (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center gap-2.5 border-b border-border px-5">
        <Link
          href="/dashboard"
          className="flex items-center gap-2.5"
          onClick={onNavigate}
        >
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <ShieldCheck className="h-4.5 w-4.5" />
          </div>
          <div className="leading-tight">
            <span className="block text-sm font-semibold tracking-tight">
              AI ReviewGuard
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
              IMPACT Enterprise
            </span>
          </div>
        </Link>
      </div>

      <div className="border-b border-border px-4 py-3 space-y-2">
        <div>
          <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            Active Workspace
          </p>
          {user.memberships.length > 1 ? (
            <Select
              aria-label="Switch active workspace"
              className="mt-1 h-8 text-xs font-medium"
              value={user.active_tenant_id || ""}
              onChange={(e) => void handleSwitchTenant(e.target.value)}
            >
              {user.memberships.map((m) => (
                <option key={m.tenant_id} value={m.tenant_id}>
                  {m.tenant_name}
                </option>
              ))}
            </Select>
          ) : (
            <p className="mt-0.5 truncate px-1 text-sm font-semibold">
              {workspaceName}
            </p>
          )}
        </div>

        {(isAgencyWorkspace || user.is_super_admin) && (
          <div className="flex flex-wrap gap-1 pt-0.5">
            <Link
              href="/dashboard"
              onClick={onNavigate}
              className={cn(
                "rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                portal === "business"
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-muted"
              )}
            >
              Business
            </Link>
            {isAgencyWorkspace && (
              <Link
                href="/agency"
                onClick={onNavigate}
                className={cn(
                  "rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                  portal === "agency"
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-muted"
                )}
              >
                Agency
              </Link>
            )}
            {user.is_super_admin && (
              <Link
                href="/admin"
                onClick={onNavigate}
                className={cn(
                  "rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                  portal === "admin"
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-muted"
                )}
              >
                Admin
              </Link>
            )}
          </div>
        )}
      </div>

      <nav
        aria-label="Workspace navigation"
        className="flex-1 space-y-0.5 overflow-y-auto px-3 py-3"
      >
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = isActive(item);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={onNavigate}
              className={cn(
                "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                active
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      <div className="border-t border-border p-3">
        <div className="rounded-lg border border-border bg-muted/35 p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate text-xs font-semibold">{user.full_name}</span>
            <Badge variant="outline" className="text-[10px]">
              {roleLabel}
            </Badge>
          </div>
          <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
            {user.email}
          </p>
          <div className="mt-2.5 flex items-center gap-1.5">
            <Button
              variant="outline"
              size="sm"
              className="h-7 flex-1 text-xs"
              onClick={() => void handleSignOut()}
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign Out
            </Button>
          </div>
        </div>
      </div>
    </div>
  );

  // Enforce strict role gates before rendering portal content
  let gateContent: React.ReactNode = null;
  if (portal === "agency" && !isAgencyWorkspace) {
    gateContent = (
      <Card className="mx-auto max-w-lg">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <Building2 className="h-5 w-5 text-primary" />
            Agency Workspace Required
          </CardTitle>
          <CardDescription>
            Your active workspace ({workspaceName}) is a Business account. Create an
            Agency account or switch to an Agency workspace to manage multiple clients.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Button asChild>
            <Link href="/dashboard">Return to Business Home</Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/signup">Register Agency Account</Link>
          </Button>
        </CardContent>
      </Card>
    );
  } else if (portal === "admin" && !user.is_super_admin) {
    gateContent = (
      <Card className="mx-auto max-w-lg">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg text-destructive">
            <Lock className="h-5 w-5" />
            Platform Administrator Access Required
          </CardTitle>
          <CardDescription>
            This area is restricted to authorized IMPACT Enterprise Super
            Administrators with step-up elevation tokens.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild>
            <Link href="/dashboard">Return to Your Workspace</Link>
          </Button>
        </CardContent>
      </Card>
    );
  } else if (portal === "admin" && user.is_super_admin && !adminSession) {
    gateContent = (
      <Card className="mx-auto max-w-lg">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <ShieldCheck className="h-5 w-5 text-primary" />
            Step-Up Admin Elevation Required
          </CardTitle>
          <CardDescription>
            For security, Platform Admin actions require a separate 30-minute audited
            admin token (`X-Admin-Authorization`). Enter your operational reason below.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleAdminElevate} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="admin-reason">Audit Reason</Label>
              <Input
                id="admin-reason"
                required
                minLength={8}
                value={elevateReason}
                onChange={(e) => setElevateReason(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={elevating}>
              {elevating ? "Authorizing..." : "Authorize Privileged Session (30 min)"}
            </Button>
          </form>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="flex min-h-screen bg-background">
      <aside className="hidden w-64 shrink-0 border-r border-border bg-card lg:block">
        <div className="sticky top-0 h-screen">{renderNav()}</div>
      </aside>

      {mobileOpen ? (
        <div
          className="fixed inset-0 z-50 flex bg-black/50 lg:hidden"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setMobileOpen(false);
          }}
        >
          <aside className="relative h-full w-72 border-r border-border bg-card shadow-xl">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation menu"
              className="absolute top-4 right-3 rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <X className="h-4 w-4" />
            </button>
            {renderNav(() => setMobileOpen(false))}
          </aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-border bg-background/95 px-4 backdrop-blur-xs sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-border text-foreground lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-sm">
              <span className="font-semibold text-foreground">{workspaceName}</span>
              <Badge variant="secondary" className="hidden text-[11px] sm:inline-flex">
                <ShieldCheck className="mr-1 h-3 w-3 text-primary" />
                Secured
              </Badge>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {portal === "admin" && adminSession ? (
              <Button
                variant="outline"
                size="sm"
                onClick={clearAdminSession}
              >
                End Admin Elevation
              </Button>
            ) : null}
            <Button variant="outline" size="sm" asChild>
              <Link href="/dashboard/guide">
                <BookOpen className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">How to Use</span>
              </Link>
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {gateContent ?? children}
        </main>
      </div>
    </div>
  );
}
