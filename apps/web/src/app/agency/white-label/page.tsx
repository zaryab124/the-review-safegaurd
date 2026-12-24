"use client";

import * as React from "react";
import { Palette, RefreshCw } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState,
  Input,
  Label,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AgencyWhiteLabelPage() {
  const { toast } = useToast();
  const [eligible, setEligible] = React.useState(false);
  const [brandName, setBrandName] = React.useState("");
  const [logoUrl, setLogoUrl] = React.useState("");
  const [primaryColor, setPrimaryColor] = React.useState("#1D4ED8");
  const [loginHeadline, setLoginHeadline] = React.useState("");
  const [reportFooter, setReportFooter] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getWhiteLabel();
      setEligible(Boolean(res.white_label_eligible));
      const cfg = res.config || {};
      setBrandName(cfg.brand_name || "");
      setLogoUrl(cfg.logo_url || "");
      setPrimaryColor(cfg.primary_color_hex || "#1D4ED8");
      setLoginHeadline(cfg.login_branding?.headline || "");
      setReportFooter(cfg.report_branding?.footer_text || "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load white-label settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await liveApi.updateWhiteLabel({
        brand_name: brandName.trim(),
        logo_url: logoUrl.trim() || null,
        primary_color_hex: primaryColor,
        login_branding: {
          headline: loginHeadline.trim() || `${brandName.trim()} Client Portal`,
          subheadline: "Sign in to review your reputation reports."
        },
        report_branding: {
          footer_text: reportFooter.trim() || `Prepared by ${brandName.trim()}.`
        }
      });
      toast({ title: "White-label branding saved", variant: "success" });
      await loadData();
    } catch (err) {
      toast({
        title: "Save failed",
        description: err instanceof Error ? err.message : "Check your inputs (HTTPS logo URL, hex color).",
        variant: "destructive"
      });
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load White-Label Settings"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">White-Label Branding</h1>
          <p className="text-sm text-muted-foreground">
            Customize your agency name, logo, colors, login headline, and PDF report branding.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant={eligible ? "success" : "secondary"}>
            {eligible ? "Eligible Plan" : "Upgrade to Agency Plan"}
          </Badge>
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Palette className="h-4 w-4 text-primary" />
            Brand Configuration
          </CardTitle>
          <CardDescription>
            Logo URLs must use `https://` for XSS safety.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSave} className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="wl-name">Agency Brand Name *</Label>
              <Input
                id="wl-name"
                required
                value={brandName}
                onChange={(e) => setBrandName(e.target.value)}
                placeholder="Your Agency Brand"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="wl-logo">Logo HTTPS URL</Label>
              <Input
                id="wl-logo"
                type="url"
                value={logoUrl}
                onChange={(e) => setLogoUrl(e.target.value)}
                placeholder="https://yourdomain.com/logo.png"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="wl-color">Primary Brand Color (Hex)</Label>
              <Input
                id="wl-color"
                value={primaryColor}
                onChange={(e) => setPrimaryColor(e.target.value)}
                placeholder="#1D4ED8"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="wl-headline">Login Screen Headline</Label>
              <Input
                id="wl-headline"
                value={loginHeadline}
                onChange={(e) => setLoginHeadline(e.target.value)}
                placeholder="Sign in to Client Portal"
              />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="wl-footer">PDF Report Footer Text</Label>
              <Input
                id="wl-footer"
                value={reportFooter}
                onChange={(e) => setReportFooter(e.target.value)}
                placeholder="Confidential Reputation Report"
              />
            </div>
            <div>
              <Button type="submit" size="sm" disabled={saving || !eligible}>
                {saving ? "Saving..." : "Save Branding"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
