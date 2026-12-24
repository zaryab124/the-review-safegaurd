"use client";

import * as React from "react";
import Link from "next/link";
import { Check } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Switch
} from "@reviewguard/ui";

const PLANS = [
  {
    name: "Starter Business",
    description: "For single or regional businesses starting structured review governance.",
    monthlyUsd: 149,
    annualUsd: 119,
    highlighted: false,
    cta: "Start Free Trial",
    href: "/signup?plan=starter",
    features: [
      "Up to 3 business locations",
      "500 AI policy analyses / month",
      "Review triage table & detail drawer",
      "Response Studio templates",
      "3 team member seats"
    ]
  },
  {
    name: "Growth Multi-Location",
    description: "For expanding brands needing approval workflows and deeper analytics.",
    monthlyUsd: 399,
    annualUsd: 329,
    highlighted: true,
    cta: "Start Growth Trial",
    href: "/signup?plan=growth",
    features: [
      "Up to 15 business locations",
      "2,500 AI policy analyses / month",
      "Evidence Vault & human approval gates",
      "Anomaly cluster detection",
      "10 team seats with RBAC scopes",
      "Slack & webhook alert integrations"
    ]
  },
  {
    name: "Agency Partner",
    description: "For reputation agencies managing multiple client brands and teams.",
    monthlyUsd: 899,
    annualUsd: 749,
    highlighted: false,
    cta: "Launch Agency Trial",
    href: "/signup?plan=agency",
    features: [
      "Up to 15 client workspaces (50 locations)",
      "10,000 AI policy analyses / month",
      "Client-specific dashboards & permissions",
      "Consolidated executive reports",
      "Full white-label domain & report footer"
    ]
  },
  {
    name: "Enterprise (IMPACT)",
    description: "Custom multi-tenant scale, SSO/SAML, and dedicated SLA support.",
    monthlyUsd: null,
    annualUsd: null,
    highlighted: false,
    cta: "Contact IMPACT Sales",
    href: "/contact",
    features: [
      "Unlimited locations & custom AI quotas",
      "Dedicated compliance onboarding",
      "SAML / OIDC Enterprise SSO",
      "Custom audit log retention & SIEM export",
      "99.95% uptime SLA"
    ]
  }
];

export default function PricingPage() {
  const [annual, setAnnual] = React.useState(true);

  return (
    <div className="mx-auto max-w-6xl space-y-10 px-6 py-16">
      <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
        <div className="max-w-2xl space-y-3">
          <Badge variant="outline">Transparent Pricing</Badge>
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
            Predictable plans for businesses and agencies
          </h1>
          <p className="text-base text-muted-foreground">
            Every plan includes PostgreSQL Row-Level Security tenant isolation,
            evidence checklists, and transparent AI rationales.
          </p>
        </div>

        <div className="flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-2.5 text-sm">
          <span className={!annual ? "font-semibold" : "text-muted-foreground"}>
            Monthly
          </span>
          <Switch
            checked={annual}
            onCheckedChange={setAnnual}
            aria-label="Toggle annual billing discount"
          />
          <span className={annual ? "font-semibold" : "text-muted-foreground"}>
            Annual
          </span>
          <Badge variant="success">Save ~18%</Badge>
        </div>
      </div>

      <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
        {PLANS.map((plan) => {
          const price = annual ? plan.annualUsd : plan.monthlyUsd;
          return (
            <Card
              key={plan.name}
              className={
                plan.highlighted ? "border-primary shadow-sm" : "border-border"
              }
            >
              <CardHeader className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-base">{plan.name}</CardTitle>
                  {plan.highlighted ? <Badge>Popular</Badge> : null}
                </div>
                <CardDescription className="min-h-[40px] text-xs">
                  {plan.description}
                </CardDescription>
                <div className="pt-2">
                  {price !== null ? (
                    <div className="flex items-baseline gap-1">
                      <span className="text-3xl font-bold tabular-nums">
                        ${price}
                      </span>
                      <span className="text-xs text-muted-foreground">/mo</span>
                    </div>
                  ) : (
                    <span className="text-2xl font-bold">Custom</span>
                  )}
                </div>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {plan.features.map((feat) => (
                  <div key={feat} className="flex items-start gap-2 text-xs">
                    <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                    <span className="text-muted-foreground">{feat}</span>
                  </div>
                ))}
              </CardContent>
              <CardFooter>
                <Button
                  variant={plan.highlighted ? "default" : "outline"}
                  size="sm"
                  className="w-full"
                  asChild
                >
                  <Link href={plan.href}>{plan.cta}</Link>
                </Button>
              </CardFooter>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
