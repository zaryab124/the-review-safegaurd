export type ServiceHealthStatus = "healthy" | "degraded" | "unhealthy";

export type DependencyStatus = "ok" | "degraded" | "unavailable";

export interface DependencyCheck {
  status: DependencyStatus;
  latency_ms: number | null;
  detail: string;
}

export interface AdapterStatus {
  name: string;
  mode: "production" | "dev_adapter";
  configured: boolean;
  note: string;
}

export interface HealthSummaryResponse {
  service: string;
  organization: string;
  version: string;
  environment: string;
  api_version: string;
  status: ServiceHealthStatus;
  uptime_seconds: number;
  timestamp: string;
}

export interface LivenessResponse {
  status: "alive";
  timestamp: string;
}

export interface ReadinessResponse {
  status: ServiceHealthStatus;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  dependencies: {
    database: DependencyCheck;
    redis: DependencyCheck;
  };
  adapters: Record<string, AdapterStatus>;
}
