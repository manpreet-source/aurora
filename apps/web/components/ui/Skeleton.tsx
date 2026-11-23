import { cn } from "@/lib/cn";

/** Decorative placeholder. Wrap groups in <LoadingState> so assistive tech hears "Loading". */
export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-aurora-pulse rounded-md bg-white/8", className)} />;
}

export function LoadingState({ label = "Loading", lines = 3, className }: { label?: string; lines?: number; className?: string }) {
  return (
    <div role="status" aria-live="polite" className={cn("space-y-2", className)}>
      <span className="sr-only">{label}…</span>
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} className={cn("h-4", i === lines - 1 ? "w-2/3" : "w-full")} />
      ))}
    </div>
  );
}
