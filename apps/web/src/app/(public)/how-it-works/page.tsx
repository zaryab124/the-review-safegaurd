import Link from "next/link";
import { ArrowRight, CheckCircle2 } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from "@reviewguard/ui";

const STEPS = [
  {
    step: "01",
    title: "Ingest Multi-Location Reviews",
    description:
      "Reviews from connected locations flow through our asynchronous ARQ ingestion pipeline and are normalized into tenant-isolated records.",
    outcomes: [
      "Unified timeline across Google, Yelp, Trustpilot, and Facebook",
      "Automatic duplicate burst and velocity tracking",
      "Strict tenant_id isolation enforced at database level"
    ]
  },
  {
    step: "02",
    title: "Analyze Policy Signals with Gemini AI",
    description:
      "The AI Intelligence service evaluates review text against platform-specific policy rules, assigning a suspicion score, confidence level, and human-readable rationale.",
    outcomes: [
      "Separates genuine negative service feedback from policy violations",
      "Highlights exact clauses (spam, conflict of interest, PII, impersonation)",
      "Zero black-box decisions—every signal is auditable"
    ]
  },
  {
    step: "03",
    title: "Collect Verifiable Evidence & Approve",
    description:
      "Analysts attach supporting screenshots, CRM cross-checks, or HR attestations in the Review Details Drawer before submitting dossiers for approval.",
    outcomes: [
      "Structured evidence completeness checklist",
      "Role-based approval gate before any external submission",
      "Immutable audit trail for compliance review"
    ]
  },
  {
    step: "04",
    title: "Report Violators & Respond to Real Customers",
    description:
      "Approved reports move into moderation tracking, while authentic customer reviews are routed to Response Studio for empathetic, policy-safe replies.",
    outcomes: [
      "End-to-end report status tracking (Draft -> Approval -> Under Review -> Resolved)",
      "Faster response coverage across all locations",
      "Consolidated executive reporting for leadership and agency clients"
    ]
  }
];

export default function HowItWorksPage() {
  return (
    <div className="mx-auto max-w-5xl space-y-12 px-6 py-16">
      <div className="max-w-2xl space-y-3">
        <Badge variant="outline">Workflow Architecture</Badge>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
          How AI ReviewGuard works
        </h1>
        <p className="text-base text-muted-foreground">
          A transparent four-stage operating model engineered to protect brand
          integrity while respecting platform policies and authentic customer voices.
        </p>
      </div>

      <div className="space-y-5">
        {STEPS.map((item) => (
          <Card key={item.step}>
            <CardHeader className="pb-3">
              <div className="flex items-center gap-3">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border bg-muted font-mono text-xs font-semibold text-primary">
                  {item.step}
                </span>
                <CardTitle className="text-lg">{item.title}</CardTitle>
              </div>
              <CardDescription className="pt-1 leading-relaxed">
                {item.description}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="grid gap-2 text-xs text-muted-foreground sm:grid-cols-3">
                {item.outcomes.map((outcome) => (
                  <li
                    key={outcome}
                    className="flex items-start gap-2 rounded-md border border-border bg-muted/25 p-3"
                  >
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                    <span>{outcome}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="flex flex-wrap gap-3">
        <Button asChild>
          <Link href="/signup">
            Create Free Workspace
            <ArrowRight className="h-4 w-4" />
          </Link>
        </Button>
        <Button variant="outline" asChild>
          <Link href="/login">Sign In</Link>
        </Button>
        <Button variant="ghost" asChild>
          <Link href="/pricing">View Pricing Tiers</Link>
        </Button>
      </div>
    </div>
  );
}
