"use client";

import * as React from "react";

export interface AsyncResourceState<T> {
  data: T | null;
  isLoading: boolean;
  error: string | null;
  refetch: () => Promise<void>;
  setData: React.Dispatch<React.SetStateAction<T | null>>;
}

export function useDashboardData<T>(
  fetcher: () => Promise<T>,
  deps: React.DependencyList = []
): AsyncResourceState<T> {
  const [data, setData] = React.useState<T | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const result = await fetcher();
      setData(result);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unexpected error while loading dashboard data."
      );
    } finally {
      setIsLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  React.useEffect(() => {
    void load();
  }, [load]);

  return { data, isLoading, error, refetch: load, setData };
}
