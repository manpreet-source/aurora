import { isAbortError } from "./errors";

export interface PollerOptions<T> {
  fetcher: (signal: AbortSignal) => Promise<T>;
  /** null/undefined = fetch once, no repetition. */
  intervalMs?: number | null;
  onData: (data: T) => void;
  onError: (error: unknown) => void;
  onLoading?: (loading: boolean) => void;
  /** Stop polling once this returns true (e.g. terminal task status). */
  stopWhen?: (data: T) => boolean;
  /** Skip ticks while hidden. */
  isHidden?: () => boolean;
  /** Max multiplier applied to the interval after consecutive failures. */
  maxBackoff?: number;
}

export interface Poller {
  start(): void;
  stop(): void;
  /** Fetch now (cancels any in-flight fetch), then continue the schedule. */
  refresh(): Promise<void>;
}

/** Framework-free polling loop with abort, single in-flight request, exponential backoff on errors. */
export function createPoller<T>(o: PollerOptions<T>): Poller {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let ctrl: AbortController | null = null;
  let running = false;
  let failures = 0;

  const clear = (): void => {
    if (timer) clearTimeout(timer);
    timer = null;
  };
  const schedule = (): void => {
    if (!running || !o.intervalMs) return;
    const mult = Math.min(2 ** failures, o.maxBackoff ?? 8);
    timer = setTimeout(() => void tick(), o.intervalMs * mult);
  };

  async function run(): Promise<void> {
    ctrl?.abort();
    const mine = new AbortController();
    ctrl = mine;
    o.onLoading?.(true);
    try {
      const data = await o.fetcher(mine.signal);
      if (mine.signal.aborted) return;
      failures = 0;
      o.onData(data);
      if (o.stopWhen?.(data)) running = false;
    } catch (e) {
      if (mine.signal.aborted || isAbortError(e)) return;
      failures += 1;
      o.onError(e);
    } finally {
      if (ctrl === mine) {
        ctrl = null;
        o.onLoading?.(false);
      }
    }
  }

  async function tick(): Promise<void> {
    if (!running) return;
    if (o.isHidden?.()) {
      schedule();
      return;
    }
    await run();
    schedule();
  }

  return {
    start() {
      if (running) return;
      running = true;
      failures = 0;
      void tick();
    },
    stop() {
      running = false;
      clear();
      ctrl?.abort();
      ctrl = null;
    },
    async refresh() {
      clear();
      const was = running;
      running = true;
      await run();
      if (!was && !o.intervalMs) running = false;
      schedule();
    },
  };
}
