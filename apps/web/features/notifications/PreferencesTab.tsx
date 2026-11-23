"use client";
import { useEffect, useState } from "react";
import { Button, ErrorState, LoadingState, useToast } from "@/components/ui";
import { describeError } from "@/lib/api/errors";
import { usePolling } from "@/lib/api/hooks/use-polling";
import { notificationsApi } from "./api";
import { channelFor, kindLabel } from "./logic";
import { NOTIFICATION_KINDS, SEVERITIES, type ChannelPref, type Severity } from "./types";

export function PreferencesTab() {
  const { toast } = useToast();
  const q = usePolling((s) => notificationsApi.preferences(s));
  const [channels, setChannels] = useState<Record<string, ChannelPref>>({});
  const [minSeverity, setMinSeverity] = useState<Severity>("info");
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (q.data) { setChannels(q.data.channels); setMinSeverity(q.data.min_severity); }
  }, [q.data]);

  if (q.loading && !q.data) return <LoadingState label="Loading preferences" lines={4} />;
  if (q.error && !q.data) return <ErrorState title="Preferences unavailable" message={describeError(q.error)} onRetry={() => void q.refetch()} />;

  const set = (kind: string, patch: Partial<ChannelPref>) =>
    setChannels((c) => ({ ...c, [kind]: { ...channelFor(c, kind), ...patch } }));

  const save = async () => {
    setSaving(true);
    try {
      const out = await notificationsApi.updatePreferences({ channels, min_severity: minSeverity });
      setChannels(out.channels);
      setMinSeverity(out.min_severity);
      toast("Preferences saved.", "ok");
    } catch (e) {
      toast(`Could not save preferences. ${describeError(e)}`, "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={(e) => { e.preventDefault(); void save(); }} className="max-w-2xl space-y-5">
      <div>
        <label htmlFor="min-sev" className="block text-xs font-medium text-muted">Minimum severity</label>
        <select id="min-sev" value={minSeverity} onChange={(e) => setMinSeverity(e.target.value as Severity)} className="mt-1 h-10 rounded-lg border border-line-strong bg-bg-2 px-3 text-sm">
          {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </div>
      <fieldset>
        <legend className="mb-2 text-xs font-medium text-muted">Delivery per type</legend>
        <p className="mb-2 text-xs text-muted">Webhook delivery only happens if an administrator has configured a webhook; this setting does not create one.</p>
        <ul className="divide-y divide-line rounded-(--radius-card) border border-line">
          {NOTIFICATION_KINDS.map((k) => {
            const c = channelFor(channels, k);
            return (
              <li key={k} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
                <span className="text-sm">{kindLabel(k)}</span>
                <span className="flex gap-4 text-sm">
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={c.in_app} onChange={(e) => set(k, { in_app: e.target.checked })} className="size-4 accent-[var(--color-accent)]" />
                    In-app<span className="sr-only"> for {kindLabel(k)}</span>
                  </label>
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={c.webhook} onChange={(e) => set(k, { webhook: e.target.checked })} className="size-4 accent-[var(--color-accent)]" />
                    Webhook<span className="sr-only"> for {kindLabel(k)}</span>
                  </label>
                </span>
              </li>
            );
          })}
        </ul>
      </fieldset>
      <Button type="submit" variant="primary" loading={saving}>Save preferences</Button>
    </form>
  );
}
