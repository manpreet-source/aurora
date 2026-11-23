"use client";

import { useCallback, useRef, useState } from "react";
import type { AgentTurn } from "./agent-types";
import { ApiError, chatApi, errorInfo } from "./api";

/** Agent / research turns. They run through POST /agent-roster/{key}/invoke and are recorded server-side as agent runs. */
export function useAgentTurns() {
  const [turns, setTurns] = useState<AgentTurn[]>([]);
  const busy = useRef(false);
  const [running, setRunning] = useState(false);

  const patch = useCallback((id: string, p: Partial<AgentTurn>) => setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, ...p } : t))), []);

  const loadTimeline = useCallback(
    async (id: string, runId: string) => {
      const [run, ex] = await Promise.allSettled([chatApi.getRun(runId), chatApi.toolExecutions(runId)]);
      const problems: string[] = [];
      if (run.status === "rejected") problems.push(`run record: ${errorInfo(run.reason).message}`);
      if (ex.status === "rejected") problems.push(`tool log: ${errorInfo(ex.reason).message}`);
      patch(id, {
        run: run.status === "fulfilled" ? run.value : null,
        executions: ex.status === "fulfilled" ? [...ex.value.items].reverse() : null,
        timelineError: problems.length ? problems.join("; ") : null,
      });
    },
    [patch],
  );

  const run = useCallback(
    async (agentKey: string, agentName: string, input: string, research: boolean, modelId: string | null): Promise<void> => {
      if (busy.current) return;
      busy.current = true;
      setRunning(true);
      const id = `turn-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      setTurns((ts) => [
        ...ts,
        { id, agentKey, agentName, input, research, createdAt: new Date().toISOString(), state: "running", out: null, error: null, requestId: null, approvalId: null, run: null, executions: null, timelineError: null },
      ]);
      try {
        const out = await chatApi.invoke(agentKey, { input, model_id: modelId });
        patch(id, { state: "done", out });
        await loadTimeline(id, out.run_id);
      } catch (e) {
        const info = errorInfo(e);
        if (e instanceof ApiError && e.code === "approval_required") {
          const aid = (e.details as { approval_id?: string } | null)?.approval_id ?? null;
          patch(id, { state: "approval_required", error: info.message, requestId: info.requestId, approvalId: aid });
        } else {
          patch(id, { state: "error", error: info.message, requestId: info.requestId });
        }
      } finally {
        busy.current = false;
        setRunning(false);
      }
    },
    [loadTimeline, patch],
  );

  const reset = useCallback(() => setTurns([]), []);
  return { turns, running, run, reset };
}
