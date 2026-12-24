"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ShieldCheck } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Input,
  Label,
  useToast
} from "@reviewguard/ui";

import { useAuth } from "@/lib/auth-context";
import { liveApi } from "@/lib/live-api";

interface AgencyBrandingInfo {
  white_labeled?: boolean;
  brand_name?: string;
  logo_url?: string | null;
  primary_color_hex?: string;
  login_branding?: {
    headline?: string;
    subheadline?: string;
    hide_powered_by?: boolean;
  };
}

function LoginFormInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const agencySlug = searchParams.get("agency");
  const nextPath = searchParams.get("next");
  const { toast } = useToast();
  const { login, isAuthenticated } = useAuth();

  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [errorMessage, setErrorMessage] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);
  const [branding, setBranding] = React.useState<AgencyBrandingInfo | null>(null);

  React.useEffect(() => {
    if (isAuthenticated) {
      router.replace(nextPath && nextPath.startsWith("/") ? nextPath : "/dashboard");
    }
  }, [isAuthenticated, nextPath, router]);

  React.useEffect(() => {
    let active = true;
    if (!agencySlug) {
      setBranding(null);
      return;
    }
    liveApi
      .getPublicAgencyBranding(agencySlug)
      .then((res) => {
        if (active) setBranding(res as AgencyBrandingInfo);
      })
      .catch(() => {
        if (active) setBranding(null);
      });
    return () => {
      active = false;
    };
  }, [agencySlug]);

  const isWhiteLabeled = Boolean(branding?.white_labeled);
  const brandName = isWhiteLabeled && branding?.brand_name ? branding.brand_name : "AI ReviewGuard";
  const primaryColor = isWhiteLabeled ? branding?.primary_color_hex : undefined;
  const headline =
    isWhiteLabeled && branding?.login_branding?.headline
      ? branding.login_branding.headline
      : "Sign in to your account";
  const subheadline =
    isWhiteLabeled && branding?.login_branding?.subheadline
      ? branding.login_branding.subheadline
      : "Enter your email and password to open your private workspace.";
  const hidePoweredBy = Boolean(isWhiteLabeled && branding?.login_branding?.hide_powered_by);

  const handleLogin = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    setSubmitting(true);
    try {
      const profile = await login(email.trim(), password);
      toast({
        title: `Welcome back, ${profile.full_name}`,
        description: "You are securely signed in.",
        variant: "success"
      });
      if (nextPath && nextPath.startsWith("/") && !nextPath.startsWith("//")) {
        router.replace(nextPath);
        return;
      }
      const activeMem = profile.memberships.find(
        (m) => m.tenant_id === profile.active_tenant_id
      );
      if (activeMem?.tenant_type === "marketing_agency") {
        router.replace("/agency");
      } else {
        router.replace("/dashboard");
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Invalid email or password.";
      setErrorMessage(msg);
      toast({
        title: "Sign in failed",
        description: msg,
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-md flex-col justify-center px-6 py-16">
      <Card className="overflow-hidden">
        {isWhiteLabeled && primaryColor ? (
          <div className="h-1.5 w-full" style={{ backgroundColor: primaryColor }} />
        ) : null}
        <CardHeader className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {isWhiteLabeled && branding?.logo_url ? (
                <img
                  src={branding.logo_url}
                  alt={brandName}
                  className="h-6 w-6 rounded object-contain"
                />
              ) : (
                <div
                  className="flex h-6 w-6 items-center justify-center rounded-md text-white"
                  style={{
                    backgroundColor: primaryColor || "hsl(var(--primary))"
                  }}
                >
                  <ShieldCheck className="h-4 w-4" />
                </div>
              )}
              <span className="text-sm font-semibold">{brandName}</span>
            </div>
            <Badge variant="outline">
              {isWhiteLabeled ? "Agency Portal" : "Secure Sign-In"}
            </Badge>
          </div>
          <CardTitle className="text-xl">{headline}</CardTitle>
          <CardDescription>{subheadline}</CardDescription>
        </CardHeader>

        <CardContent>
          <form onSubmit={handleLogin} className="space-y-4">
            {errorMessage ? (
              <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                {errorMessage}
              </div>
            ) : null}

            <div className="space-y-1.5">
              <Label htmlFor="login-email">Email</Label>
              <Input
                id="login-email"
                type="email"
                required
                autoComplete="email"
                placeholder="you@yourcompany.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <Label htmlFor="login-password">Password</Label>
                <Link
                  href="/reset-password"
                  className="text-[11px] font-medium text-primary hover:underline"
                >
                  Forgot password?
                </Link>
              </div>
              <Input
                id="login-password"
                type="password"
                required
                autoComplete="current-password"
                placeholder="Enter your password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>

            <Button
              type="submit"
              className="w-full"
              disabled={submitting}
              style={
                isWhiteLabeled && primaryColor
                  ? { backgroundColor: primaryColor, borderColor: primaryColor }
                  : undefined
              }
            >
              {submitting ? "Signing in..." : `Sign in${isWhiteLabeled ? ` to ${brandName}` : ""}`}
            </Button>
          </form>
        </CardContent>

        <CardFooter className="flex-col items-stretch gap-2 border-t border-border pt-4 text-xs text-muted-foreground">
          <div className="flex items-center justify-between">
            <span>New to {brandName}?</span>
            <Link href="/signup" className="font-medium text-primary hover:underline">
              Create free account
            </Link>
          </div>
          {!hidePoweredBy ? (
            <p className="text-center text-[10px] text-muted-foreground">
              AI ReviewGuard • IMPACT Enterprise
            </p>
          ) : null}
        </CardFooter>
      </Card>
    </div>
  );
}

export default function LoginPage() {
  return (
    <React.Suspense
      fallback={
        <div className="mx-auto max-w-md px-6 py-16 text-center text-sm text-muted-foreground">
          Loading sign-in...
        </div>
      }
    >
      <LoginFormInner />
    </React.Suspense>
  );
}
