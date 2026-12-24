"use client";

import Link from "next/link";
import {
  ArrowRight,
  BarChart3,
  BookOpen,
  Brain,
  FileCheck2,
  MapPin,
  MessageSquareQuote,
  Plug,
  ShieldCheck,
  Sparkles
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from "@reviewguard/ui";

const FLOW_STEPS = [
  {
    number: "Step 1",
    icon: MapPin,
    title: "Add Your Business Location",
    href: "/dashboard/locations",
    cta: "Go to 1. Locations",
    summary:
      "Every review belongs to a business location (like your shop, clinic, office, or branch).",
    bullets: [
      "Open '1. Locations' in the left sidebar.",
      "Type your Location Name (e.g., Main Street Bakery), City, and Country, then click 'Add Location'.",
      "Starter plan includes up to 2 locations; upgrade in Plan & Billing if you manage more."
    ]
  },
  {
    number: "Step 2",
    icon: MessageSquareQuote,
    title: "Bring In Your Customer Reviews",
    href: "/dashboard/reviews",
    cta: "Go to 2. Reviews",
    summary:
      "Choose whichever way is easiest for you—manual paste, CSV file upload, or Google Business Profile sync.",
    bullets: [
      "Option A (Fastest): Click 'Add Review', pick your location, enter the reviewer's name, star rating (1–5), and paste the review comment.",
      "Option B (Bulk Upload): Click 'Import CSV', download the ready-made CSV template, fill in your reviews, and upload it.",
      "Option C (Automatic Google Sync): Go to 'Google Connect' to connect your official Google Business Profile once Google API credentials are set up."
    ]
  },
  {
    number: "Step 3",
    icon: Brain,
    title: "Run AI Review Check",
    href: "/dashboard/intelligence",
    cta: "Go to 3. AI Check",
    summary:
      "Let AI inspect each review to distinguish genuine customer feedback from potential spam, fake attacks, threats, or conflicts of interest.",
    bullets: [
      "Click 'AI Check' next to any review in '2. Reviews', OR open '3. AI Check' to paste any review directly.",
      "AI ReviewGuard shows 3 clear scores (Violation Likelihood, Evidence Strength, Confidence), explains the matching Google policy, and recommends your next step.",
      "Important: An unhappy 1-star review from a real customer is NEVER falsely marked as removable—you should reply politely in Step 4 instead."
    ]
  },
  {
    number: "Step 4",
    icon: Sparkles,
    title: "Draft & Approve Customer Replies",
    href: "/dashboard/responses",
    cta: "Go to 4. Reply Studio",
    summary:
      "Write polite, on-brand replies in seconds—with built-in privacy protection so staff never leak personal info.",
    bullets: [
      "Set your Brand Voice once at the bottom of '4. Reply Studio' (tone, words to avoid, service guidelines).",
      "Pick a review, choose Tone (Professional, Friendly, Empathetic, Formal) and Length (Short, Medium, Detailed), then click 'Generate Draft'.",
      "Review and edit the draft, click 'Approve Reply', and then click 'Publish to Google' (or copy and click 'Mark Published Manually'). Nothing publishes without your approval."
    ]
  },
  {
    number: "Step 5",
    icon: FileCheck2,
    title: "Collect Proof & Prepare Policy Reports (For Suspicious Reviews)",
    href: "/dashboard/reports",
    cta: "Go to 5. Reports & Evidence",
    summary:
      "When AI flags a real policy violation (like spam links, threats, or someone who was never a customer), organize your evidence cleanly.",
    bullets: [
      "Upload screenshots, PDF booking checks, or factual notes under 'Upload Proof or Investigation Note'.",
      "Select the suspicious review and click 'Generate Report Draft' to build a structured policy report.",
      "Review and click 'Approve Report', then open the official Google Reporting Tool link to submit it yourself (Google does not offer an automated deletion API). Finally, click 'I Submitted This to Google' and log the outcome."
    ]
  },
  {
    number: "Step 6",
    icon: BarChart3,
    title: "Track Analytics & Download Reports",
    href: "/dashboard/analytics",
    cta: "Go to 6. Analytics & Exports",
    summary:
      "Monitor average rating, sentiment breakdown, recurring complaints, and export clean CSV or PDF reports.",
    bullets: [
      "Filter metrics by all locations or a single location.",
      "Review frequently mentioned customer complaints and AI-grounded insights.",
      "Click 'Export CSV' or 'Export PDF' anytime to share a report with your team or stakeholders."
    ]
  }
];

export default function UserWorkingFlowGuidePage() {
  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <BookOpen className="h-5 w-5 text-primary" />
            <h1 className="text-2xl font-bold tracking-tight">
              How to Use AI ReviewGuard (Step-by-Step Guide)
            </h1>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            A simple, plain-English walkthrough of the exact daily workflow from start to finish.
          </p>
        </div>
        <Button size="sm" asChild>
          <Link href="/dashboard/locations">
            Start at Step 1
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </Button>
      </div>

      {/* Security & Transparency Note */}
      <Card className="border-primary/30 bg-primary/5">
        <CardContent className="flex flex-col gap-2 p-4 text-xs sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2.5">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
            <div>
              <p className="font-semibold text-foreground">
                Your data is 100% private and strictly controlled by you
              </p>
              <p className="text-muted-foreground">
                AI ReviewGuard never shows fake data in your workspace, never publishes replies without your approval, and never fabricates evidence.
              </p>
            </div>
          </div>
          <Badge variant="outline">Human-Approved Workflow</Badge>
        </CardContent>
      </Card>

      {/* 6 Numbered Steps */}
      <div className="grid gap-4">
        {FLOW_STEPS.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.number}>
              <CardHeader className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
                <div className="flex items-start gap-3">
                  <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <Icon className="h-5 w-5" />
                  </div>
                  <div>
                    <Badge variant="secondary" className="mb-1 text-[10px]">
                      {item.number}
                    </Badge>
                    <CardTitle className="text-base">{item.title}</CardTitle>
                    <CardDescription className="mt-0.5 text-xs">
                      {item.summary}
                    </CardDescription>
                  </div>
                </div>
                <Button size="sm" variant="outline" asChild>
                  <Link href={item.href}>
                    {item.cta}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </CardHeader>
              <CardContent>
                <ul className="list-disc space-y-1.5 pl-5 text-xs text-muted-foreground">
                  {item.bullets.map((b, idx) => (
                    <li key={idx}>{b}</li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          );
        })}
      </div>

      {/* Extra Features Quick Reference */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Plug className="h-4 w-4 text-primary" />
            Optional Workspace Extras
          </CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 text-xs sm:grid-cols-3">
          <div className="rounded-lg border border-border p-3">
            <p className="font-semibold text-foreground">Invite Your Team</p>
            <p className="mt-1 text-muted-foreground">
              Add Managers, Support Agents (can draft replies only), or Analysts (read-only) in{" "}
              <Link href="/dashboard/team" className="font-medium text-primary underline">
                Team
              </Link>
              .
            </p>
          </div>
          <div className="rounded-lg border border-border p-3">
            <p className="font-semibold text-foreground">Manage Plan &amp; Limits</p>
            <p className="mt-1 text-muted-foreground">
              Upgrade plans anytime and monitor your usage limits in{" "}
              <Link href="/dashboard/billing" className="font-medium text-primary underline">
                Plan &amp; Billing
              </Link>
              .
            </p>
          </div>
          <div className="rounded-lg border border-border p-3">
            <p className="font-semibold text-foreground">Agency White-Label</p>
            <p className="mt-1 text-muted-foreground">
              Agencies can sign up as a Marketing Agency to manage multiple clients and customize logos, colors, and PDF report footers.
            </p>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
