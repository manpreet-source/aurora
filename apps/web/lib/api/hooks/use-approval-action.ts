"use client";

import { useCallback, useState } from "react";
import { runWithApproval, type ApprovalNeeded } from "../approvals";

export interface ApprovalActionState<R> {
  /** Run (or retry with a granted approval id). Resolves to the result, or null when approval is pending/needed. */
  run: (approvalId?: string) => Promise<R | null>;
  pending: boolean;
  /** Set when the backend answered approval_required; link to it, retry with the same id once approved. */
  approval: ApprovalNeeded | null;
  error: unknown;
  result: R | undefined;
  reset: () => void;
}

/** Wrap an approval-bound mutation. Non-approval errors land in `error`; they are never swallowed. */
export function useApprovalAction<R>(action: (approvalId?: string) => Promise<R>): ApprovalActionState<R> {
  const [s, setS] = useState<{ pending: boolean; approval: ApprovalNeeded | null; error: unknown; result: R | undefined }>({
    pending: false,
    approval: null,
    error: null,
    result: undefined,
  });
  const run = useCallback(
    async (approvalId?: string): Promise<R | null> => {
      setS((p) => ({ ...p, pending: true, error: null }));
      try {
        const out = await runWithApproval(action, approvalId);
        if (out.status === "done") {
          setS({ pending: false, approval: null, error: null, result: out.result });
          return out.result;
        }
        setS((p) => ({ ...p, pending: false, approval: out.approval }));
        return null;
      } catch (error) {
        setS((p) => ({ ...p, pending: false, error }));
        return null;
      }
    },
    [action],
  );
  const reset = useCallback(() => setS({ pending: false, approval: null, error: null, result: undefined }), []);
  return { run, ...s, reset };
}
