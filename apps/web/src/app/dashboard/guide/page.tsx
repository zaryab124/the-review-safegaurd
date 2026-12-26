"use client";

import Link from "next/link";
import { ArrowRight, BookOpen, Download, FileText, Globe, Layers } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from "@reviewguard/ui";

const SIMPLE_3_STEPS = [
  {
    step: "Step 1",
    icon: Globe,
    title: "Enter Your Business Website or Location Link Once & Load Reviews in Bulk",
    description:
      "Open 'Bulk Review Automation' and paste your business website link, Google Maps link, or business name & city.",
    bullets: [
      "Load all your reviews at once by pasting multiple reviews, uploading a CSV / Google Takeout JSON file, or connecting your Google Business Profile for official auto-sync.",
      "Click 'Load Business & Auto-Classify All Reviews (1★–5★)' — every review is analyzed and grouped automatically in seconds.",
      "Need to check just 1 quick review link instead? Tap the 'Check 1 Review' tab at the top right."
    ]
  },
  {
    step: "Step 2",
    icon: Layers,
    title: "View Classified 1★, 2★, 3★, 4★ & 5★ Star Buckets Automatically",
    description:
      "All reviews are sorted into clickable star cards showing which ones break Google's rules versus real customer complaints.",
    bullets: [
      "Click any Star Card (1-Star, 2-Star, 3-Star, 4-Star, or 5-Star) to inspect that group.",
      "Each review shows a plain-English verdict: Strong Removal Case (Red), Needs Proof (Amber), Real Customer Complaint (Blue), or Positive Review (Green).",
      "Use the Smart Filter checkbox to include only policy-violating reviews in your bulk appeal."
    ]
  },
  {
    step: "Step 3",
    icon: FileText,
    title: "Appeal All 1★, 2★ & 3★ Reviews Together in One Click",
    description:
      "No more submitting one review at a time — generate ONE Master Bulk Google Appeal Pack & PDF Dossier.",
    bullets: [
      "Click 'Appeal All 1★', 'Appeal All 2★', 'Appeal All 3★', or 'Appeal All 1★ + 2★ + 3★ Together'.",
      "Click '1. Copy Full Bulk Appeal Text' and '2. Download Bulk Appeal PDF' (a single formatted dossier covering every selected review).",
      "Click '3A. Open Google Bulk Support Form' (to attach your 1 PDF dossier in a single Google submission) or '3B. Google Review Removal Tool', then click '4. Mark All Submitted' to track every appeal in My Appeals & History."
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
              How It Works (3 Simple Steps)
            </h1>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            Enter your business once, auto-classify all 1★–5★ reviews in bulk, and prepare ONE master Google appeal pack.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" asChild>
            <a href="/AI-ReviewGuard-User-Guide.pdf" download>
              <Download className="h-3.5 w-3.5" />
              Download PDF Guide
            </a>
          </Button>
          <Button size="sm" asChild>
            <Link href="/dashboard">
              Open Bulk Automation
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>

      <div className="grid gap-4">
        {SIMPLE_3_STEPS.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.step}>
              <CardHeader className="flex flex-row items-start gap-3">
                <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <Icon className="h-5 w-5" />
                </div>
                <div>
                  <Badge variant="secondary" className="mb-1 text-[10px]">
                    {item.step}
                  </Badge>
                  <CardTitle className="text-base">{item.title}</CardTitle>
                  <CardDescription className="mt-0.5 text-xs">
                    {item.description}
                  </CardDescription>
                </div>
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

      <Card className="border-border bg-muted/20">
        <CardContent className="p-4 text-xs text-muted-foreground leading-relaxed">
          <strong className="text-foreground">Why Google requires your 1-click upload inside Google Support:</strong>{" "}
          Google does not provide any delete-review API and blocks unauthorized scraping or bots. AI ReviewGuard automates everything Google allows — bulk 1★–5★ classification, policy matching, polite replies, and generating ONE complete Master Bulk Appeal Letter + PDF Dossier ready to attach in a single Google Business Profile Support submission.
        </CardContent>
      </Card>
    </div>
  );
}
