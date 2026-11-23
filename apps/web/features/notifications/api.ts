/**
 * Notification endpoints (contract section "notifications"). Uses the shared ApiClient (cookie auth, CSRF,
 * refresh-on-401). Typed here because the shared endpoint map does not yet expose them.
 */
import { apiClient } from "@/lib/api/client";
import type { Ok, Page } from "@/lib/api/types";
import type { NotificationOut, NotificationQuery, PreferencesIn, PreferencesOut } from "./types";

const enc = encodeURIComponent;

export const notificationsApi = {
  list: (q?: NotificationQuery, signal?: AbortSignal) => apiClient.get<Page<NotificationOut>>("/notifications", q, signal),
  unreadCount: (signal?: AbortSignal) => apiClient.get<{ unread: number }>("/notifications/unread-count", undefined, signal),
  markRead: (id: string) => apiClient.post<NotificationOut>(`/notifications/${enc(id)}/read`),
  readAll: () => apiClient.post<Ok>("/notifications/read-all"),
  preferences: (signal?: AbortSignal) => apiClient.get<PreferencesOut>("/notifications/preferences", undefined, signal),
  updatePreferences: (b: PreferencesIn) => apiClient.put<PreferencesOut>("/notifications/preferences", b),
};
