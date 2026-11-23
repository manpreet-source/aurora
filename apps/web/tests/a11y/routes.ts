/** Routes from CONTRACT section 10. Public = auth pages; the rest need a session. */
export const PUBLIC_ROUTES = ["/login", "/register"] as const;
export const APP_ROUTES = [
  "overview", "chat", "agents", "research", "knowledge", "learning", "self-improvement", "models",
  "experiments", "simulator", "innovation", "quantum", "cognitive", "robotics", "security",
  "analytics", "task-history", "settings", "notifications",
].map((s) => `/${s}`);
