"use client";

import * as React from "react";

import { ToastProvider } from "@reviewguard/ui";

import { AuthProvider } from "@/lib/auth-context";

export function AppProviders({ children }: { children: React.ReactNode }) {
  return (
    <ToastProvider>
      <AuthProvider>{children}</AuthProvider>
    </ToastProvider>
  );
}
