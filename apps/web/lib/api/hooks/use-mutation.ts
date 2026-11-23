"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export interface MutationResult<A extends unknown[], R> {
  mutate: (...args: A) => Promise<R>;
  pending: boolean;
  error: unknown;
  data: R | undefined;
  reset: () => void;
}

/** Wrap a write call. `mutate` rethrows so callers can branch on ApiError; state mirrors the last call. */
export function useMutation<A extends unknown[], R>(fn: (...args: A) => Promise<R>): MutationResult<A, R> {
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const [s, setS] = useState<{ pending: boolean; error: unknown; data: R | undefined }>({
    pending: false,
    error: null,
    data: undefined,
  });
  const mutate = useCallback(async (...args: A): Promise<R> => {
    setS((p) => ({ ...p, pending: true, error: null }));
    try {
      const data = await fnRef.current(...args);
      if (alive.current) setS({ pending: false, error: null, data });
      return data;
    } catch (error) {
      if (alive.current) setS((p) => ({ ...p, pending: false, error }));
      throw error;
    }
  }, []);
  const reset = useCallback(() => setS({ pending: false, error: null, data: undefined }), []);
  return { mutate, ...s, reset };
}
