import type {
  HealthSummaryResponse,
  PlatformModuleCapability,
  ReadinessResponse
} from "@reviewguard/shared-types";

export interface PlatformModulesPayload {
  organization: string;
  product: string;
  api_version: string;
  multi_tenancy_model: string;
  modules: PlatformModuleCapability[];
}

export interface ApiProbeResult<T> {
  ok: boolean;
  status: number | null;
  data: T | null;
  error: string | null;
}

export async function fetchApiJson<T>(
  baseUrl: string,
  path: string,
  timeoutMs = 3500
): Promise<ApiProbeResult<T>> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const url = `${baseUrl.replace(/\/+$/, "")}${path}`;

  try {
    const response = await fetch(url, {
      method: "GET",
      headers: {
        Accept: "application/json"
      },
      cache: "no-store",
      signal: controller.signal
    });

    const contentType = response.headers.get("content-type") || "";
    const parsed = contentType.includes("application/json")
      ? ((await response.json()) as T)
      : null;

    return {
      ok: response.ok,
      status: response.status,
      data: parsed,
      error: response.ok ? null : `HTTP ${response.status}`
    };
  } catch (err) {
    return {
      ok: false,
      status: null,
      data: null,
      error: err instanceof Error ? err.message : "Backend unreachable"
    };
  } finally {
    clearTimeout(timer);
  }
}

export interface FoundationTelemetry {
  health: ApiProbeResult<HealthSummaryResponse>;
  readiness: ApiProbeResult<ReadinessResponse>;
  modules: ApiProbeResult<PlatformModulesPayload>;
  fetchedAt: string;
}

export async function fetchFoundationTelemetry(
  baseUrl: string
): Promise<FoundationTelemetry> {
  const [health, readiness, modules] = await Promise.all([
    fetchApiJson<HealthSummaryResponse>(baseUrl, "/health"),
    fetchApiJson<ReadinessResponse>(baseUrl, "/health/ready"),
    fetchApiJson<PlatformModulesPayload>(baseUrl, "/platform/modules")
  ]);

  return {
    health,
    readiness,
    modules,
    fetchedAt: new Date().toISOString()
  };
}
