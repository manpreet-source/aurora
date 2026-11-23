import { ApiError } from "./errors";

/** Where approvals are decided (Security Centre queue). */
export const APPROVALS_HREF = "/security";

export interface ApprovalNeeded {
  approvalId: string;
  href: string;
}

/**
 * Approval-bound actions answer `409 approval_required` with `details.approval_id`. Returns the approval to link to
 * (never decides or self-approves anything), or null for any other error.
 */
export function approvalNeeded(err: unknown): ApprovalNeeded | null {
  if (!(err instanceof ApiError)) return null;
  const id = err.approvalId;
  return id ? { approvalId: id, href: `${APPROVALS_HREF}?approval=${encodeURIComponent(id)}` } : null;
}

export type ApprovalOutcome<R> = { status: "done"; result: R } | { status: "needs_approval"; approval: ApprovalNeeded };

/**
 * Run an action; if the backend demands approval, report the approval id instead of throwing.
 * Retry by calling `run(approvalId)` once the approval is granted (approvals are single-use and bound to the exact action).
 */
export async function runWithApproval<R>(run: (approvalId?: string) => Promise<R>, approvalId?: string): Promise<ApprovalOutcome<R>> {
  try {
    return { status: "done", result: await run(approvalId) };
  } catch (e) {
    const approval = approvalNeeded(e);
    if (approval) return { status: "needs_approval", approval };
    throw e;
  }
}
