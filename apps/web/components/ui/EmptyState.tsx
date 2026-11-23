import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Nothing to show (and nothing is wrong). Say what the user can do next, if anything. */
export function EmptyState({ title, description, action, className }: { title: string; description?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("rounded-(--radius-card) border border-dashed border-line-strong px-6 py-10 text-center", className)}>
      <p className="text-sm font-medium text-text">{title}</p>
      {description && <p className="mx-auto mt-1 max-w-md text-sm text-muted">{description}</p>}
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

/** Something failed. Always surface the request id so it can be matched to server logs. */
export function ErrorState({
  title = "Something went wrong",
  message,
  requestId,
  onRetry,
  className,
}: {
  title?: string;
  message: string;
  requestId?: string | null;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div role="alert" className={cn("rounded-(--radius-card) border border-danger/30 bg-danger/5 p-4", className)}>
      <p className="text-sm font-medium text-danger">{title}</p>
      <p className="mt-1 text-sm text-muted">{message}</p>
      {requestId && <p className="mt-2 font-mono text-xs text-muted">request id: {requestId}</p>}
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-3 rounded-md border border-line-strong px-3 py-1.5 text-xs text-text hover:bg-white/8">
          Retry
        </button>
      )}
    </div>
  );
}

/** A section the backend reports as unavailable (module not loaded / no permission). Never fill it with made-up values. */
export function UnavailableNote({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted"><span className="font-medium text-warm">Unavailable. </span>{children}</p>;
}
