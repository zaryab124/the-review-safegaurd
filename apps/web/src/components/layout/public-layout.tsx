"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, ShieldCheck, X } from "lucide-react";

import { Badge, Button, cn } from "@reviewguard/ui";

import { useAuth } from "@/lib/auth-context";

const PUBLIC_NAV = [
  { href: "/features", label: "Features" },
  { href: "/how-it-works", label: "How It Works" },
  { href: "/pricing", label: "Pricing" },
  { href: "/faq", label: "FAQ" },
  { href: "/contact", label: "Contact" }
];

export function PublicNavbar() {
  const pathname = usePathname();
  const { isAuthenticated } = useAuth();
  const [mobileOpen, setMobileOpen] = React.useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/95 backdrop-blur-xs">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-6">
        <Link href="/" className="flex items-center gap-2.5">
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

        <nav aria-label="Main navigation" className="hidden items-center gap-1 md:flex">
          {PUBLIC_NAV.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                  active
                    ? "bg-muted text-foreground"
                    : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="hidden items-center gap-2 md:flex">
          {isAuthenticated ? (
            <Button size="sm" asChild>
              <Link href="/dashboard">Open My Workspace</Link>
            </Button>
          ) : (
            <>
              <Button variant="outline" size="sm" asChild>
                <Link href="/login">Sign in</Link>
              </Button>
              <Button size="sm" asChild>
                <Link href="/signup">Create Account</Link>
              </Button>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-label="Toggle menu"
          aria-expanded={mobileOpen}
          className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-border text-foreground md:hidden"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
        </button>
      </div>

      {mobileOpen ? (
        <div className="border-t border-border bg-background px-6 py-4 md:hidden">
          <nav className="flex flex-col gap-1">
            {PUBLIC_NAV.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className="rounded-md px-3 py-2 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="mt-4 flex flex-col gap-2 border-t border-border pt-4">
            {isAuthenticated ? (
              <Button size="sm" asChild>
                <Link href="/dashboard" onClick={() => setMobileOpen(false)}>
                  Open My Workspace
                </Link>
              </Button>
            ) : (
              <>
                <Button variant="outline" size="sm" asChild>
                  <Link href="/login" onClick={() => setMobileOpen(false)}>
                    Sign in
                  </Link>
                </Button>
                <Button size="sm" asChild>
                  <Link href="/signup" onClick={() => setMobileOpen(false)}>
                    Create Account
                  </Link>
                </Button>
              </>
            )}
          </div>
        </div>
      ) : null}
    </header>
  );
}

export function PublicFooter() {
  return (
    <footer className="border-t border-border bg-muted/20">
      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-12 md:grid-cols-4">
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-primary" />
            <span className="font-semibold tracking-tight">AI ReviewGuard</span>
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Reputation intelligence by IMPACT Enterprise. Identify suspicious reviews,
            collect supporting evidence, prepare policy reports, and reply to real
            customers safely.
          </p>
          <Badge variant="outline">Isolated Multi-Tenant Security</Badge>
        </div>

        <div className="space-y-2 text-sm">
          <p className="font-semibold">Product</p>
          <ul className="space-y-1.5 text-xs text-muted-foreground">
            <li><Link href="/features" className="hover:text-foreground">Platform Features</Link></li>
            <li><Link href="/how-it-works" className="hover:text-foreground">How It Works</Link></li>
            <li><Link href="/pricing" className="hover:text-foreground">Pricing Plans</Link></li>
            <li><Link href="/faq" className="hover:text-foreground">FAQ & Compliance</Link></li>
          </ul>
        </div>

        <div className="space-y-2 text-sm">
          <p className="font-semibold">Get Started</p>
          <ul className="space-y-1.5 text-xs text-muted-foreground">
            <li><Link href="/signup" className="hover:text-foreground">Create Business Account</Link></li>
            <li><Link href="/signup" className="hover:text-foreground">Create Agency Account</Link></li>
            <li><Link href="/login" className="hover:text-foreground">Sign In to Workspace</Link></li>
            <li><Link href="/reset-password" className="hover:text-foreground">Reset Password</Link></li>
          </ul>
        </div>

        <div className="space-y-2 text-sm">
          <p className="font-semibold">Company</p>
          <ul className="space-y-1.5 text-xs text-muted-foreground">
            <li><Link href="/contact" className="hover:text-foreground">Contact Sales</Link></li>
            <li><Link href="/how-it-works" className="hover:text-foreground">Working Flow Guide</Link></li>
          </ul>
        </div>
      </div>

      <div className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-2 px-6 py-4 text-xs text-muted-foreground sm:flex-row sm:items-center">
          <span>© 2026 IMPACT Enterprise. All rights reserved.</span>
          <span>Policy-first reputation intelligence • Human-approved actions only</span>
        </div>
      </div>
    </footer>
  );
}
