export interface CareBridgePreferences {
  liveWebSocket: boolean;
  pollIntervalSec: number;
  showAppointmentReminders: boolean;
  soundEnabled: boolean;
  defaultChannel: "voice" | "whatsapp" | "sms";
  defaultLanguage: string;
}

export const DEFAULT_PREFERENCES: CareBridgePreferences = {
  liveWebSocket: true,
  pollIntervalSec: 8,
  showAppointmentReminders: true,
  soundEnabled: false,
  defaultChannel: "voice",
  defaultLanguage: "en",
};

const PREFS_KEY = "carebridge_preferences_v1";
const SEEN_NOTIFS_KEY = "carebridge_seen_notifications_v1";
const SUPPORT_TICKETS_KEY = "carebridge_support_tickets_v1";

export const PREFS_UPDATED_EVENT = "carebridge-preferences-updated";

export function loadPreferences(): CareBridgePreferences {
  if (typeof window === "undefined") return DEFAULT_PREFERENCES;
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    if (!raw) return DEFAULT_PREFERENCES;
    return { ...DEFAULT_PREFERENCES, ...JSON.parse(raw) };
  } catch {
    return DEFAULT_PREFERENCES;
  }
}

export function savePreferences(prefs: CareBridgePreferences): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  window.dispatchEvent(new CustomEvent(PREFS_UPDATED_EVENT, { detail: prefs }));
}

export function loadSeenNotificationIds(): Set<string> {
  if (typeof window === "undefined") return new Set();
  try {
    const raw = localStorage.getItem(SEEN_NOTIFS_KEY);
    return new Set(raw ? (JSON.parse(raw) as string[]) : []);
  } catch {
    return new Set();
  }
}

export function saveSeenNotificationIds(ids: Set<string>): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(SEEN_NOTIFS_KEY, JSON.stringify(Array.from(ids).slice(-200)));
}

export interface SupportTicket {
  id: string;
  category: string;
  priority: "low" | "medium" | "high";
  subject: string;
  description: string;
  reporter: string;
  createdAt: string;
  status: "submitted";
}

export function loadSupportTickets(): SupportTicket[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(SUPPORT_TICKETS_KEY);
    return raw ? (JSON.parse(raw) as SupportTicket[]) : [];
  } catch {
    return [];
  }
}

export function saveSupportTicket(ticket: SupportTicket): SupportTicket[] {
  const next = [ticket, ...loadSupportTickets()].slice(0, 20);
  if (typeof window !== "undefined") {
    localStorage.setItem(SUPPORT_TICKETS_KEY, JSON.stringify(next));
  }
  return next;
}
