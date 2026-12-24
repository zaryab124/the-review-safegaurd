import { NextResponse } from "next/server";

import { fetchFoundationTelemetry } from "@/lib/api-client";
import { getServerApiBaseUrl, publicEnv } from "@/lib/env";

export const dynamic = "force-dynamic";

export async function GET() {
  const apiBaseUrl = getServerApiBaseUrl();
  const telemetry = await fetchFoundationTelemetry(apiBaseUrl);

  return NextResponse.json({
    service: `${publicEnv.appName} Web`,
    organization: publicEnv.orgName,
    version: publicEnv.appVersion,
    status: "healthy",
    timestamp: new Date().toISOString(),
    upstream_api: {
      base_url: apiBaseUrl,
      reachable: telemetry.health.ok,
      health_status: telemetry.health.data?.status ?? "unreachable",
      readiness_status: telemetry.readiness.data?.status ?? "unreachable",
      database_status:
        telemetry.readiness.data?.dependencies.database.status ?? "unavailable",
      redis_status:
        telemetry.readiness.data?.dependencies.redis.status ?? "unavailable"
    }
  });
}
