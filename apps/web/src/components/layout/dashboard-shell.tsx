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
  ChevronDown,
  ChevronRight,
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

const BUSINESS_PRIMARY_NAV: NavItem[] = [
  { href: "/dashboard", label: "Bulk Review Automation", icon: ShieldCheck, exact: true },
  { href: "/dashboard/cases", label: "My Appeals & History", icon: FileCheck2 },
  { href: "/dashboard/guide", label: "How It Works (3 Steps)", icon: BookOpen },
  { href: "/dashboard/settings", label: "Account & Settings", icon: Settings }
];

const BUSINESS_ADVANCED_NAV: NavItem[] = [
  { href: "/dashboard/locations", label: "Business Locations", icon: MapPin },
  { href: "/dashboard/reviews", label: "All Reviews & CSV", icon: MessageSquareQuote },
  { href: "/dashboard/responses", label: "Reply Studio & Voice", icon: Sparkles },
  { href: "/dashboard/reports", label: "Detailed Reports", icon: FileCheck2 },
  { href: "/dashboard/analytics", label: "Analytics & PDF Export", icon: BarChart3 },
  { href: "/dashboard/integrations", label: "Google Auto-Sync", icon: Plug },
  { href: "/dashboard/team", label: "Team Members", icon: Users },
  { href: "/dashboard/billing", label: "Plan & Billing", icon: CreditCard }
];

const PORTAL_NAV: Record<PortalKey, NavItem[]> = {
  business: BUSINESS_PRIMARY_NAV,
  agency: [
    { href: "/agency", label: "Agency Home", icon: LayoutDashboard, exact: true },
    { href: "/agency/clients", label: "Clients", icon: Building2 },
    { href: "/agency/locations", label: "Client Locations", icon: MapPin },
    { href: "/agency/reports", label: "Client Reports", icon: FileSpreadsheet },
    { href: "/agency/permissions", label: "Team Access", icon: KeyRound },
    { href: "/agency/white-label", label: "Brand & White-Label", icon: Palette },
    { href: "/dashboard", label: "Quick Review Checker", icon: ShieldCheck }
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
  const isOnAdvancedRoute = BUSINESS_ADVANCED_NAV.some(
    (item) => pathname === item.href || pathname.startsWith(`${item.href}/`)
  );
  const [showAdvanced, setShowAdvanced] = React.useState(isOnAdvancedRoute);
  const [elevateReason, setElevateReason] = React.useState(
    "Routine platform operations and monitoring check"
  );
  const [elevating, setElevating] = React.useState(false);

  React.useEffect(() => {
    if (isOnAdvancedRoute) setShowAdvanced(true);
  }, [isOnAdvancedRoute]);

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
            Opening your account...
          </p>
        </div>
      </div>
    );
  }

  const isAgencyWorkspace =
    activeMembership?.tenant_type === "marketing_agency" || user.is_super_admin;
  const workspaceName = activeMembership?.tenant_name || "My Business";
  const navItems = PORTAL_NAV[portal];

  const isActive = (item: NavItem) => {
    if (item.exact) return pathname === item.href;
    return pathname === item.href || pathname.startsWith(`${item.href}/`);
  };

  const handleSignOut = async () => {
    await logout();
    toast({
      title: "Signed out",
      description: "You have been safely signed out.",
      variant: "default"
    });
    router.replace("/login");
  };

  const handleSwitchTenant = async (tenantId: string) => {
    try {
      const updated = await switchTenant(tenantId);
      const nextMem = updated?.memberships.find((m) => m.tenant_id === tenantId);
      toast({
        title: "Switched business",
        description: nextMem?.tenant_name || "Updated",
        variant: "success"
      });
      router.push(nextMem?.tenant_type === "marketing_agency" ? "/agency" : "/dashboard");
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
        title: "Admin session unlocked",
        description: "Active for 30 minutes.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Admin access denied",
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
              Simple Review Help
            </span>
          </div>
        </Link>
      </div>

      <div className="border-b border-border px-4 py-3 space-y-2">
        <div>
          <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
            Your Business
          </p>
          {user.memberships.length > 1 ? (
            <Select
              aria-label="Switch active business"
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
              Simple View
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
        className="flex-1 space-y-1 overflow-y-auto px-3 py-3"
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
                "flex items-center gap-2.5 rounded-md px-3 py-2.5 text-sm font-medium transition-colors",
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

        {portal === "business" ? (
          <div className="pt-3">
            <button
              type="button"
              onClick={() => setShowAdvanced((prev) => !prev)}
              className="flex w-full items-center justify-between rounded-md px-3 py-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground hover:bg-muted/60 hover:text-foreground"
            >
              <span>More Tools</span>
              {showAdvanced ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
            </button>
            {showAdvanced ? (
              <div className="mt-1 space-y-0.5 pl-1">
                {BUSINESS_ADVANCED_NAV.map((item) => {
                  const Icon = item.icon;
                  const active = isActive(item);
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={onNavigate}
                      className={cn(
                        "flex items-center gap-2.5 rounded-md px-3 py-2 text-xs font-medium transition-colors",
                        active
                          ? "bg-primary/10 text-primary"
                          : "text-muted-foreground hover:bg-muted/70 hover:text-foreground"
                      )}
                    >
                      <Icon className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{item.label}</span>
                    </Link>
                  );
                })}
              </div>
            ) : null}
          </div>
        ) : null}
      </nav>

      <div className="border-t border-border p-3">
        <div className="rounded-lg border border-border bg-muted/35 p-3">
          <span className="block truncate text-xs font-semibold">{user.full_name}</span>
          <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
            {user.email}
          </p>
          <Button
            variant="outline"
            size="sm"
            className="mt-2.5 h-7 w-full text-xs"
            onClick={() => void handleSignOut()}
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </Button>
        </div>
      </div>
    </div>
  );

  let gateContent: React.ReactNode = null;
  if (portal === "agency" && !isAgencyWorkspace) {
    gateContent = (
      <Card className="mx-auto max-w-lg">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            <Building2 className="h-5 w-5 text-primary" />
            Agency Account Required
          </CardTitle>
          <CardDescription>
            This section is for Marketing Agencies managing multiple clients.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Button asChild>
            <Link href="/dashboard">Go to Review Checker</Link>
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
            Admin Access Required
          </CardTitle>
          <CardDescription>
            This area is restricted to authorized platform administrators.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Button asChild>
            <Link href="/dashboard">Return to Review Checker</Link>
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
            Confirm Admin Access
          </CardTitle>
          <CardDescription>
            Enter a brief reason to unlock a 30-minute admin session.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleAdminElevate} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="admin-reason">Reason</Label>
              <Input
                id="admin-reason"
                required
                minLength={8}
                value={elevateReason}
                onChange={(e) => setElevateReason(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={elevating}>
              {elevating ? "Authorizing..." : "Unlock Admin Session"}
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
              aria-label="Close menu"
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
              aria-label="Open menu"
              className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-border text-foreground lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-sm">
              <span className="font-semibold text-foreground">{workspaceName}</span>
              <Badge variant="secondary" className="hidden text-[11px] sm:inline-flex">
                Private &amp; Secured
              </Badge>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {portal === "admin" && adminSession ? (
              <Button variant="outline" size="sm" onClick={clearAdminSession}>
                End Admin Session
              </Button>
            ) : null}
            <Button variant="outline" size="sm" asChild>
              <Link href="/dashboard/cases">My Appeals</Link>
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {gateContent ?? children}
        </main>
      </div>
    </div>
  );
}
