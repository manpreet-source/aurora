export interface NavItem {
  slug: string;
  label: string;
}

/** Mirrors backend/aurora/contracts/nav.py NAV_PAGES (slug + label, same order); tests/nav.test.ts keeps them in sync.
 * Every page is implemented; honesty is shown with badges, not per-page status. */
export const NAV_ITEMS: readonly NavItem[] = [
  { slug: "overview", label: "Overview" },
  { slug: "chat", label: "Intelligence Chat" },
  { slug: "agents", label: "Agent Network" },
  { slug: "research", label: "Research Laboratory" },
  { slug: "knowledge", label: "Knowledge & Memory" },
  { slug: "learning", label: "Continuous Learning" },
  { slug: "self-improvement", label: "Self-Improvement" },
  { slug: "models", label: "Model Centre" },
  { slug: "experiments", label: "Experiment Studio" },
  { slug: "simulator", label: "Reality Simulator" },
  { slug: "innovation", label: "Innovation Lab" },
  { slug: "quantum", label: "Quantum Laboratory" },
  { slug: "cognitive", label: "Cognitive Research" },
  { slug: "robotics", label: "Robotics Integration" },
  { slug: "security", label: "Security Centre" },
  { slug: "analytics", label: "Analytics" },
  { slug: "task-history", label: "Task History" },
  { slug: "settings", label: "Settings" },
];

export function navLabel(pathname: string): string {
  const slug = pathname.split("/")[1] ?? "";
  if (slug === "notifications") return "Notifications";
  return NAV_ITEMS.find((n) => n.slug === slug)?.label ?? "Aurora";
}
