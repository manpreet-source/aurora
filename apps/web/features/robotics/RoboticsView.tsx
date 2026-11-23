"use client";
import { useState } from "react";
import { Tabs } from "@/components/ui/Tabs";
import { can, roboticsApi, useLoad } from "./api";
import { AdaptersPanel } from "./AdaptersPanel";
import { ControlPanel } from "./ControlPanel";
import { DevicesPanel } from "./DevicesPanel";
import { ProfilesPanel } from "./ProfilesPanel";
import { ErrBox } from "./shared";

export function RoboticsView() {
  const me = useLoad((s) => roboticsApi.me(s), "me");
  const adapters = useLoad((s) => roboticsApi.adapters(s), "adapters:top");
  const devices = useLoad((s) => roboticsApi.devices(s), "devices");
  const [tab, setTab] = useState("devices");
  const [selected, setSelected] = useState<string | null>(null);
  const perms = me.data?.permissions;
  const device = devices.data?.find((d) => d.id === selected) ?? null;
  const adapter = adapters.data?.find((a) => a.name === device?.adapter);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      <header>
        <h1 className="text-2xl font-semibold tracking-tight">Robotics</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Adapter registry, robot profiles and a simulated robot. Every command is high risk and needs a human approval bound to the exact
          device, action and parameters. No physical robot is connected; real adapters report unavailable.
        </p>
      </header>
      {me.error && !me.data ? <ErrBox error={me.error} onRetry={me.reload} title="Could not load your permissions" /> : (
        <Tabs
          label="Robotics sections" value={tab} onChange={setTab}
          items={[
            { id: "devices", label: "Devices", content: <DevicesPanel devices={devices} adapters={adapters.data ?? []} canManage={can(perms, "robotics:manage")} selected={selected} onSelect={(id) => { setSelected(id); setTab("control"); }} /> },
            { id: "control", label: "Control & log", content: <ControlPanel device={device} adapter={adapter} canActuate={can(perms, "robotics:actuate")} /> },
            { id: "adapters", label: "Adapters", content: <AdaptersPanel /> },
            { id: "profiles", label: "Profiles", content: <ProfilesPanel canManage={can(perms, "robotics:manage")} adapters={adapters.data ?? []} /> },
          ]}
        />
      )}
    </div>
  );
}
