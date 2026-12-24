import type { Metadata } from "next";

import { AppProviders } from "@/components/providers";
import { publicEnv } from "@/lib/env";

import "./globals.css";

export const metadata: Metadata = {
  title: `${publicEnv.appName} — ${publicEnv.orgName}`,
  description:
    "AI-powered multi-tenant reputation intelligence platform by IMPACT Enterprise for identifying suspicious reviews, verifying policy violations, and managing customer feedback."
};

export default function RootLayout({
  children
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-background text-foreground antialiased">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
