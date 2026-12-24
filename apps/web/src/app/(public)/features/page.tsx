import Link from "next/link";
import {
  BarChart3,
  Brain,
  Building2,
  FileCheck2,
  Lock,
  MessageSquareQuote,
  Plug,
  Sparkles
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardDescription,
  CardHeader,
  CardTitle
} from "@reviewguard/ui";

const FEATURE_GROUPS = [
  {
    icon: Brain,
    tag: "AI Intelligence",
    title: "Gemini Policy Violation Classification",
    description:
      "Scores every incoming review against platform guidelines including commercial spam, conflict of interest, off-topic commentary, harassment, impersonation, and PII exposure."
  },
  {
    icon: MessageSquareQuote,
    tag: "Review Triage",
    title: "Searchable Multi-Location Review Queue",
    description:
      "Filter reviews by star rating, sentiment, AI classification, evidence completion, workflow state, and location—with a full context drawer on every row."
  },
  {
    icon: FileCheck2,
    tag: "Compliance",
    title: "Evidence Vault & Human Approval Gates",
    description:
      "Attach verifiable screenshots, CRM booking checks, and policy references. Reports remain in approval queues until an authorized operator signs off."
  },
  {
    icon: Sparkles,
    tag: "Customer Care",
    title: "Response Studio",
    description:
      "For authentic critical or positive reviews, generate tone-calibrated, privacy-safe draft responses without leaking sensitive customer details."
  },
  {
    icon: Building2,
    tag: "Agencies",
    title: "Client Portfolios & White-Label Delivery",
    description:
      "Manage dozens of client brands from a single agency console with scoped team permissions, consolidated executive rollups, and custom domain branding."
  },
  {
    icon: Lock,
    tag: "Security",
    title: "PostgreSQL Row-Level Security Isolation",
    description:
      "Every tenant-owned table enforces tenant_id isolation via FORCE ROW LEVEL SECURITY and least-privilege runtime database roles."
  },
  {
    icon: BarChart3,
    tag: "Analytics",
    title: "Sentiment, Rating Trends & Location SLAs",
    description:
      "Track longitudinal rating recovery, response coverage, resolution turnaround times, and cross-location anomaly clusters."
  },
  {
    icon: Plug,
    tag: "Integrations",
    title: "Modular Ingestion & Alert Connectors",
    description:
      "Designed for Google Business Profile, Yelp, Trustpilot, Facebook, and Slack/webhook notifications behind transparent adapter boundaries."
  }
];

export default function FeaturesPage() {
  return (
    <div className="mx-auto max-w-6xl space-y-12 px-6 py-16">
      <div className="max-w-2xl space-y-3">
        <Badge variant="outline">Product Features</Badge>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
          Purpose-built intelligence for reputation governance
        </h1>
        <p className="text-base text-muted-foreground">
          AI ReviewGuard pairs structured Gemini analysis with rigorous evidence
          workflows so businesses and agencies act quickly and legitimately.
        </p>
      </div>

      <div className="grid gap-5 md:grid-cols-2">
        {FEATURE_GROUPS.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.title}>
              <CardHeader className="space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-muted/40 text-primary">
                    <Icon className="h-4.5 w-4.5" />
                  </div>
                  <Badge variant="secondary">{item.tag}</Badge>
                </div>
                <CardTitle className="text-base">{item.title}</CardTitle>
                <CardDescription className="leading-relaxed">
                  {item.description}
                </CardDescription>
              </CardHeader>
            </Card>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card p-6">
        <div>
          <h2 className="text-lg font-semibold">Start managing your reviews in minutes</h2>
          <p className="text-sm text-muted-foreground">
            Create your private workspace, add your location, and run your first AI review check.
          </p>
        </div>
        <div className="flex gap-3">
          <Button variant="outline" asChild>
            <Link href="/how-it-works">How It Works</Link>
          </Button>
          <Button asChild>
            <Link href="/signup">Create Free Account</Link>
          </Button>
        </div>
      </div>
    </div>
  );
}
