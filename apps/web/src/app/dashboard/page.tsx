"use client";

import * as React from "react";
import { Layers, ShieldCheck } from "lucide-react";

import { cn } from "@reviewguard/ui";

import { BulkAutomationPanel } from "@/components/dashboard/bulk-automation-panel";
import { SingleReviewChecker } from "@/components/dashboard/single-review-checker";

export default function BusinessAutomationHubPage() {
  const [mode, setMode] = React.useState<"bulk" | "single">("bulk");

  return (
    <div className="space-y-6">
      {/* Clean Plain-English Header + 2-Tab Mode Switcher */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
            {mode === "bulk"
              ? "Bulk Location Auto-Classifier & One-Time Google Appeal"
              : "Check 1 Single Google Review"}
          </h1>
          <p className="text-sm text-muted-foreground">
            {mode === "bulk"
              ? "Put your business website or Google location link once -> automatically sort all 1★, 2★, 3★, 4★ & 5★ reviews -> generate ONE bulk appeal dossier to submit to Google."
              : "Need to check just one quick review link? Paste the link, pick the stars, and get an instant appeal letter & polite reply."}
          </p>
        </div>

        <div className="inline-flex rounded-xl border border-border bg-muted/40 p-1">
          <button
            type="button"
            onClick={() => setMode("bulk")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
              mode === "bulk"
                ? "bg-background text-foreground shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Layers className="h-3.5 w-3.5 text-primary" />
            Bulk Location &amp; 1★–5★ Appeal
          </button>
          <button
            type="button"
            onClick={() => setMode("single")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
              mode === "single"
                ? "bg-background text-foreground shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <ShieldCheck className="h-3.5 w-3.5 text-primary" />
            Check 1 Review
          </button>
        </div>
      </div>

      {mode === "bulk" ? <BulkAutomationPanel /> : <SingleReviewChecker />}
    </div>
  );
}
