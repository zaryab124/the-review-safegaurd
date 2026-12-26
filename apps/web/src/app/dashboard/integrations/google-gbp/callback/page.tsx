"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";

import { Button, Card, CardContent, CardHeader, CardTitle, useToast } from "@reviewguard/ui";

import { liveApi } from "@/lib/live-api";

function GbpOAuthCallbackInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();

  const [statusText, setStatusText] = React.useState(
    "Connecting your Google Business Profile account..."
  );
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [doneSummary, setDoneSummary] = React.useState<string | null>(null);
  const ranRef = React.useRef(false);

  React.useEffect(() => {
    if (ranRef.current) return;
    ranRef.current = true;

    const oauthError = searchParams.get("error");
    const state = searchParams.get("state");
    const code = searchParams.get("code");

    if (oauthError) {
      setErrorMsg(`Google authorization was cancelled or denied (${oauthError}).`);
      return;
    }
    if (!state || !code) {
      setErrorMsg("Missing Google OAuth code or state. Please start connecting again from the dashboard.");
      return;
    }

    (async () => {
      try {
        setStatusText("1/2: Securely exchanging Google authorization tokens...");
        await liveApi.completeGbpOAuth({ state, code });

        setStatusText(
          "2/2: Auto-discovering your Google Business locations, pulling all reviews & classifying 1★–5★ buckets..."
        );
        const syncRes = await liveApi.syncBulkGbp();
        const summary = `Synced ${syncRes.locations_synced} location(s), pulled ${syncRes.reviews_created} new review(s), and auto-classified ${syncRes.classified_count} review(s) into 1★–5★ buckets!`;
        setDoneSummary(summary);
        toast({
          title: "Google Business Profile Connected & Synced!",
          description: summary,
          variant: "success"
        });
        setTimeout(() => {
          router.replace("/dashboard");
        }, 1400);
      } catch (err) {
        const msg =
          err instanceof Error
            ? err.message
            : "Could not complete Google Business Profile connection.";
        setErrorMsg(msg);
      }
    })();
  }, [router, searchParams, toast]);

  return (
    <div className="mx-auto max-w-lg py-12">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-lg">
            {errorMsg ? (
              <AlertTriangle className="h-5 w-5 text-destructive" />
            ) : doneSummary ? (
              <CheckCircle2 className="h-5 w-5 text-emerald-600" />
            ) : (
              <Loader2 className="h-5 w-5 animate-spin text-primary" />
            )}
            Google Business Profile Auto-Sync
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          {errorMsg ? (
            <>
              <p className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive">
                {errorMsg}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button asChild>
                  <Link href="/dashboard">Return to Bulk Review Automation</Link>
                </Button>
                <Button variant="outline" asChild>
                  <Link href="/dashboard/integrations/google-business-profile">
                    Try Connecting Again
                  </Link>
                </Button>
              </div>
            </>
          ) : doneSummary ? (
            <>
              <p className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3 text-xs text-foreground">
                {doneSummary}
              </p>
              <p className="text-xs text-muted-foreground">
                Opening your classified 1★–5★ Bulk Appeal dashboard now...
              </p>
            </>
          ) : (
            <p className="text-xs text-muted-foreground leading-relaxed">{statusText}</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function GoogleGbpCallbackPage() {
  return (
    <React.Suspense
      fallback={
        <div className="py-12 text-center text-sm text-muted-foreground">
          Completing Google Business Profile connection...
        </div>
      }
    >
      <GbpOAuthCallbackInner />
    </React.Suspense>
  );
}
