"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { api, AlertItem, AppointmentItem, getAlertsWsUrl } from "@/lib/api";
import { formatEasternDateTime } from "@/lib/datetime";
import {
  CareBridgePreferences,
  DEFAULT_PREFERENCES,
  loadPreferences,
  loadSeenNotificationIds,
  PREFS_UPDATED_EVENT,
  saveSeenNotificationIds,
} from "@/lib/preferences";

interface NotificationEntry {
  key: string;
  kind: "alert" | "appointment";
  id: string;
  patientId: string;
  title: string;
  message: string;
  severity: "critical" | "high" | "medium" | "low";
  timestamp: string | null;
  href: string;
  actionableAlert: boolean;
  isOpen: boolean;
}

function playSoftChime() {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(660, ctx.currentTime);
    gain.gain.setValueAtTime(0.05, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.25);
  } catch {
    /* ignore audio errors before user gesture */
  }
}

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"unread" | "all">("unread");
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [seenIds, setSeenIds] = useState<Set<string>>(new Set());
  const [prefs, setPrefs] = useState<CareBridgePreferences>(DEFAULT_PREFERENCES);
  const [wsLive, setWsLive] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const prevOpenAlertCountRef = useRef<number | null>(null);

  useEffect(() => {
    setPrefs(loadPreferences());
    setSeenIds(loadSeenNotificationIds());
    const onPrefs = (e: Event) => {
      const custom = e as CustomEvent<CareBridgePreferences>;
      setPrefs(custom.detail || loadPreferences());
    };
    window.addEventListener(PREFS_UPDATED_EVENT, onPrefs);
    return () => window.removeEventListener(PREFS_UPDATED_EVENT, onPrefs);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [alertList, apptList] = await Promise.all([
        api.getAlerts(),
        prefs.showAppointmentReminders ? api.getAppointments() : Promise.resolve([]),
      ]);
      const openAlertCount = alertList.filter((a) => !a.acknowledged && a.status !== "resolved").length;
      if (
        prevOpenAlertCountRef.current !== null &&
        openAlertCount > prevOpenAlertCountRef.current &&
        prefs.soundEnabled
      ) {
        playSoftChime();
      }
      prevOpenAlertCountRef.current = openAlertCount;
      setAlerts(alertList);
      setAppointments(apptList);
    } catch {
      /* ignore polling error */
    }
  }, [prefs.showAppointmentReminders, prefs.soundEnabled]);

  useEffect(() => {
    void refresh();
    const ms = Math.max(4, prefs.pollIntervalSec || 8) * 1000;
    const timer = setInterval(() => void refresh(), ms);

    let ws: WebSocket | null = null;
    if (prefs.liveWebSocket) {
      try {
        ws = new WebSocket(getAlertsWsUrl());
        ws.onopen = () => setWsLive(true);
        ws.onclose = () => setWsLive(false);
        ws.onmessage = () => void refresh();
      } catch {
        setWsLive(false);
      }
    } else {
      setWsLive(false);
    }

    return () => {
      clearInterval(timer);
      ws?.close();
    };
  }, [refresh, prefs.liveWebSocket, prefs.pollIntervalSec]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    const onPointerDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open]);

  const entries = useMemo<NotificationEntry[]>(() => {
    const alertEntries: NotificationEntry[] = alerts.slice(0, 20).map((a) => {
      const st = a.status || (a.acknowledged ? "acknowledged" : "open");
      const sev = (a.severity === "critical" || a.severity === "high" || a.severity === "medium" || a.severity === "low"
        ? a.severity
        : "medium") as NotificationEntry["severity"];
      return {
        key: `alert:${a.id}`,
        kind: "alert",
        id: a.id,
        patientId: a.patient_id,
        title: `${a.patient_name || "Patient"} · ${a.alert_type.replace(/_/g, " ")}`,
        message: a.message,
        severity: sev,
        timestamp: a.created_at,
        href: `/patients/${a.patient_id}`,
        actionableAlert: st === "open",
        isOpen: st === "open",
      };
    });

    const apptEntries: NotificationEntry[] = appointments
      .filter((ap) => ap.status === "pending_manual" || ap.status === "pending_confirmation")
      .slice(0, 10)
      .map((ap) => ({
        key: `appt:${ap.id}`,
        kind: "appointment",
        id: ap.id,
        patientId: ap.patient_id,
        title: `${ap.patient_name || "Patient"} · ${ap.appointment_type}`,
        message:
          ap.status === "pending_manual"
            ? "Needs manual doctor slot assignment"
            : "Awaiting appointment slot confirmation",
        severity: ap.status === "pending_manual" ? "high" : "medium",
        timestamp: ap.scheduled_at || ap.created_at,
        href: "/appointments",
        actionableAlert: false,
        isOpen: true,
      }));

    return [...alertEntries, ...apptEntries].sort(
      (a, b) => new Date(b.timestamp || 0).getTime() - new Date(a.timestamp || 0).getTime()
    );
  }, [alerts, appointments]);

  const unreadEntries = useMemo(
    () => entries.filter((e) => e.isOpen && !seenIds.has(e.key)),
    [entries, seenIds]
  );

  const visibleEntries = tab === "unread" ? unreadEntries : entries;

  const markSeen = (key: string) => {
    const next = new Set(seenIds);
    next.add(key);
    setSeenIds(next);
    saveSeenNotificationIds(next);
  };

  const handleMarkAllRead = () => {
    const next = new Set(seenIds);
    entries.forEach((e) => next.add(e.key));
    setSeenIds(next);
    saveSeenNotificationIds(next);
  };

  const handleAcknowledge = async (entry: NotificationEntry) => {
    setBusyId(entry.id);
    try {
      await api.updateAlertStatus(entry.id, "acknowledged", "Acknowledged from notification bar");
      markSeen(entry.key);
      await refresh();
    } catch {
      /* ignore */
    } finally {
      setBusyId(null);
    }
  };

  const sevDot = (sev: NotificationEntry["severity"]) => {
    if (sev === "critical") return "bg-red-600";
    if (sev === "high") return "bg-orange-500";
    if (sev === "medium") return "bg-amber-500";
    return "bg-emerald-500";
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label={`Notifications (${unreadEntries.length} unread)`}
        className="relative flex h-9 w-9 cursor-pointer items-center justify-center rounded-lg text-[#555] transition-colors hover:bg-[#f3f4f6] hover:text-[#1a1a1a]"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path d="M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.73 21a2 2 0 01-3.46 0" />
        </svg>
        {unreadEntries.length > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full border-2 border-white bg-[#e74c3c] px-1 text-[10px] font-bold leading-none text-white">
            {unreadEntries.length > 9 ? "9+" : unreadEntries.length}
          </span>
        )}
      </button>

      {open && (
        <div
          aria-label="Notification bar"
          className="absolute right-0 top-11 z-50 w-[370px] max-w-[92vw] overflow-hidden rounded-xl border border-[#e5e7eb] bg-white shadow-xl"
        >
          <div className="flex items-center justify-between border-b border-[#f0f0f0] px-4 py-3">
            <div className="flex items-center gap-2">
              <span className="text-sm font-bold text-[#1a1a1a]">Notifications</span>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                  wsLive ? "bg-green-50 text-[#2d6a2e]" : "bg-gray-100 text-[#666]"
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${wsLive ? "bg-[#2d6a2e]" : "bg-gray-400"}`} />
                {wsLive ? "Live" : "Polling"}
              </span>
            </div>
            <div className="flex items-center gap-2">
              {unreadEntries.length > 0 && (
                <button
                  type="button"
                  onClick={handleMarkAllRead}
                  className="cursor-pointer text-[11px] font-medium text-[#2d6a2e] hover:underline"
                >
                  Mark all read
                </button>
              )}
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close notifications"
                className="cursor-pointer rounded px-1.5 py-0.5 text-xs text-[#888] hover:bg-[#f5f5f5]"
              >
                ✕
              </button>
            </div>
          </div>

          <div className="flex gap-1 border-b border-[#f0f0f0] bg-[#fafafa] px-4 py-2 text-xs">
            <button
              type="button"
              onClick={() => setTab("unread")}
              className={`cursor-pointer rounded-md px-2.5 py-1 font-medium ${
                tab === "unread" ? "bg-[#2d6a2e] text-white" : "text-[#555] hover:bg-[#eee]"
              }`}
            >
              Unread ({unreadEntries.length})
            </button>
            <button
              type="button"
              onClick={() => setTab("all")}
              className={`cursor-pointer rounded-md px-2.5 py-1 font-medium ${
                tab === "all" ? "bg-[#2d6a2e] text-white" : "text-[#555] hover:bg-[#eee]"
              }`}
            >
              All ({entries.length})
            </button>
          </div>

          <div className="max-h-[360px] overflow-y-auto divide-y divide-[#f3f4f6]">
            {visibleEntries.length === 0 ? (
              <div className="px-4 py-8 text-center text-xs text-[#888]">
                {tab === "unread"
                  ? "All caught up! No unread alerts or pending bookings."
                  : "No recent notifications."}
              </div>
            ) : (
              visibleEntries.map((item) => {
                const isUnread = item.isOpen && !seenIds.has(item.key);
                return (
                  <div
                    key={item.key}
                    className={`px-4 py-3 text-xs transition-colors hover:bg-[#fafafa] ${
                      isUnread ? "bg-green-50/35" : ""
                    }`}
                  >
                    <div className="flex items-start gap-2.5">
                      <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${sevDot(item.severity)}`} />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2">
                          <Link
                            href={item.href}
                            onClick={() => {
                              markSeen(item.key);
                              setOpen(false);
                            }}
                            className="truncate font-semibold text-[#1a1a1a] hover:text-[#2d6a2e] hover:underline"
                          >
                            {item.title}
                          </Link>
                          <span className="shrink-0 text-[10px] uppercase text-[#888]">
                            {item.kind === "alert" ? item.severity : "schedule"}
                          </span>
                        </div>
                        <p className="mt-0.5 line-clamp-2 text-[#555]">{item.message}</p>
                        <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                          <span className="text-[10px] text-[#999]">
                            {item.timestamp ? formatEasternDateTime(item.timestamp) : "Just now"}
                          </span>
                          <div className="flex items-center gap-2">
                            {item.actionableAlert && (
                              <button
                                type="button"
                                disabled={busyId === item.id}
                                onClick={() => void handleAcknowledge(item)}
                                className="cursor-pointer rounded border border-[#2d6a2e] px-2 py-0.5 text-[10px] font-medium text-[#2d6a2e] hover:bg-[#2d6a2e] hover:text-white disabled:opacity-50"
                              >
                                {busyId === item.id ? "Saving..." : "Acknowledge"}
                              </button>
                            )}
                            <Link
                              href={item.href}
                              onClick={() => {
                                markSeen(item.key);
                                setOpen(false);
                              }}
                              className="text-[10px] font-medium text-[#555] hover:text-[#2d6a2e] hover:underline"
                            >
                              Open →
                            </Link>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          <div className="flex items-center justify-between border-t border-[#f0f0f0] bg-[#fafafa] px-4 py-2.5 text-[11px]">
            <Link
              href="/alerts"
              onClick={() => setOpen(false)}
              className="font-semibold text-[#2d6a2e] hover:underline"
            >
              View Triage Alerts →
            </Link>
            <Link
              href="/settings"
              onClick={() => setOpen(false)}
              className="text-[#666] hover:text-[#1a1a1a] hover:underline"
            >
              Notification Settings
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
