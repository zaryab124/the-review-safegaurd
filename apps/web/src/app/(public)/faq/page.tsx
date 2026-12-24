"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";

import { Badge, Button, Card, cn } from "@reviewguard/ui";

const FAQ_ITEMS = [
  {
    q: "Does AI ReviewGuard automatically delete or suppress legitimate negative reviews?",
    a: "No. AI ReviewGuard is built strictly for legitimate policy governance. Authentic negative feedback (such as wait-time or service complaints) is explicitly classified as 'No Violation' and routed to Response Studio so your team can respond constructively and resolve operational issues."
  },
  {
    q: "How does AI ReviewGuard identify potential policy violations?",
    a: "Our modular AI Intelligence service evaluates reviews against documented platform guidelines—such as commercial spam, competitor links, conflict of interest from former employees, impersonation, off-topic content, and employee personal information exposure—and explains every detected signal."
  },
  {
    q: "Who approves review reports before they are submitted?",
    a: "By default, every prepared evidence dossier requires explicit human approval by an authorized Owner, Admin, or Agency Manager. All approval decisions are recorded in tenant-scoped audit logs."
  },
  {
    q: "How is multi-tenant customer data isolated between organizations?",
    a: "Every tenant-owned database table includes a mandatory tenant_id foreign key protected by PostgreSQL ENABLE and FORCE Row-Level Security policies, executed under a least-privilege NOBYPASSRLS runtime role with transaction-scoped SET LOCAL tenant context."
  },
  {
    q: "Can agencies manage multiple client brands with custom branding?",
    a: "Yes. The Agency Portal supports isolated client workspaces, client-specific dashboards, cross-client consolidated reports, scoped manager/analyst permissions, and white-label domain and report footer customization."
  },
  {
    q: "How do I bring reviews into my workspace?",
    a: "You can add reviews one by one, bulk-upload a CSV file using our ready-made template, or connect your official Google Business Profile via OAuth once Google Cloud API credentials are configured."
  }
];

export default function FaqPage() {
  const [openIndex, setOpenIndex] = React.useState<number | null>(0);

  return (
    <div className="mx-auto max-w-3xl space-y-10 px-6 py-16">
      <div className="space-y-3">
        <Badge variant="outline">FAQ & Governance</Badge>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
          Frequently asked questions
        </h1>
        <p className="text-base text-muted-foreground">
          Clear answers about policy compliance, AI transparency, multi-tenant
          security, and agency deployment.
        </p>
      </div>

      <div className="space-y-3">
        {FAQ_ITEMS.map((item, idx) => {
          const isOpen = openIndex === idx;
          return (
            <Card key={item.q} className="overflow-hidden">
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpenIndex(isOpen ? null : idx)}
                className="flex w-full items-center justify-between gap-4 px-5 py-4 text-left text-sm font-semibold hover:bg-muted/35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span>{item.q}</span>
                <ChevronDown
                  className={cn(
                    "h-4 w-4 shrink-0 text-muted-foreground transition-transform",
                    isOpen && "rotate-180"
                  )}
                />
              </button>
              {isOpen ? (
                <div className="border-t border-border px-5 py-4 text-sm leading-relaxed text-muted-foreground">
                  {item.a}
                </div>
              ) : null}
            </Card>
          );
        })}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card p-6">
        <div>
          <p className="font-semibold">Still have questions for IMPACT Enterprise?</p>
          <p className="text-xs text-muted-foreground">
            Our architecture and compliance team can walk through your rollout.
          </p>
        </div>
        <Button asChild>
          <Link href="/contact">Contact Our Team</Link>
        </Button>
      </div>
    </div>
  );
}
