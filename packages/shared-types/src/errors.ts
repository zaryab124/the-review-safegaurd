export interface ApiErrorDetail {
  field?: string;
  message: string;
  type?: string;
}

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id: string;
    status_code: number;
    timestamp: string;
    details?: ApiErrorDetail[] | Record<string, unknown>;
  };
}
