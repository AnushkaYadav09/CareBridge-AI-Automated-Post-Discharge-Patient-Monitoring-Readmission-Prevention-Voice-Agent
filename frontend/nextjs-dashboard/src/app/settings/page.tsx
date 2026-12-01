"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, PatientSummary } from "@/lib/api";
import { useDoctor } from "@/lib/doctor-context";
import {
  CareBridgePreferences,
  DEFAULT_PREFERENCES,
  loadPreferences,
  savePreferences,
  saveSeenNotificationIds,
} from "@/lib/preferences";

const cardClass = "border border-[#e8e8e8] bg-white shadow-sm";

export default function SettingsPage() {
  const { doctor } = useDoctor();
  const [prefs, setPrefs] = useState<CareBridgePreferences>(DEFAULT_PREFERENCES);
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [services, setServices] = useState<
    { id: string; name: string; url: string; ok: boolean; detail: string }[]
  >([]);
  const [waStatus, setWaStatus] = useState<{
    connected: boolean;
    phone: string | null;
    has_qr: boolean;
    qr_data_url: string | null;
    last_error: string | null;
  } | null>(null);
  const [testPhone, setTestPhone] = useState("+91");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [svcHealth, wa, pList] = await Promise.all([
        api.getServicesHealth(),
        api.getWhatsAppQrStatus().catch(() => null),
        api.getPatients().catch(() => []),
      ]);
      setServices(svcHealth);
      if (wa) setWaStatus(wa);
      setPatients(pList);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    setPrefs(loadPreferences());
    void loadAll();
  }, [loadAll]);

  const updatePref = <K extends keyof CareBridgePreferences>(key: K, value: CareBridgePreferences[K]) => {
    const next = { ...prefs, [key]: value };
    setPrefs(next);
    savePreferences(next);
    setMsg("Notification and workspace settings saved.");
    setErr(null);
  };

  const handleConnectWa = async () => {
    setBusyKey("wa_connect");
    setErr(null);
    setMsg(null);
    try {
      const res = await api.connectWhatsAppQr();
      setWaStatus(res);
      setMsg(res.connected ? `Connected WhatsApp (${res.phone})` : "QR generated — scan from WhatsApp Linked Devices.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to initialize WhatsApp QR");
    } finally {
      setBusyKey(null);
    }
  };

  const handleLogoutWa = async () => {
    setBusyKey("wa_logout");
    setErr(null);
    setMsg(null);
    try {
      await api.logoutWhatsAppQr();
      const res = await api.getWhatsAppQrStatus();
      setWaStatus(res);
      setMsg("Disconnected Normal WhatsApp session.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to disconnect WhatsApp");
    } finally {
      setBusyKey(null);
    }
  };

  const handleSendTestWa = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusyKey("wa_test");
    setErr(null);
    setMsg(null);
    try {
      const res = await api.sendTestNormalWhatsApp(
        testPhone.trim(),
        "Hello from CareBridge Settings test message."
      );
      setMsg(`Test WhatsApp message sent to ${res.to} (from ${res.from}).`);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to send test message");
    } finally {
      setBusyKey(null);
    }
  };

  const handlePatientScheduleChange = async (
    patientId: string,
    patch: { channel?: string; language?: string; preferred_call_time?: string; schedule_paused?: boolean }
  ) => {
    setBusyKey(`pat:${patientId}`);
    setErr(null);
    setMsg(null);
    try {
      await api.updatePatientSchedule(patientId, patch);
      setMsg("Patient check-in schedule updated.");
      const updated = await api.getPatients();
      setPatients(updated);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to update patient schedule");
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-6 px-7 py-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-bold text-[#1a1a1a]">Settings &amp; Preferences</h1>
          <p className="text-sm text-[#888]">
            Manage notification bar alerts, WhatsApp pairing, patient check-in schedules &amp; service health
          </p>
        </div>
        <Button variant="outline" onClick={() => void loadAll()}>
          Refresh Status
        </Button>
      </div>

      {msg && (
        <div className="rounded-lg border border-green-200 bg-green-50 px-4 py-2 text-sm text-green-800">
          {msg}
        </div>
      )}
      {err && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">
          {err}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">Profile &amp; Notification Bar</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <div className="rounded-lg border border-[#eee] bg-[#fafafa] p-3">
              <div className="font-semibold text-[#1a1a1a]">{doctor?.name}</div>
              <div className="text-[#666]">
                {doctor?.email || "Staff account"} · Role: <span className="uppercase">{doctor?.role}</span>
              </div>
            </div>

            <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-[#eee] p-3">
              <div>
                <div className="font-semibold text-[#1a1a1a]">Real-time WebSocket Alerts</div>
                <div className="text-[#777]">Stream new triage alerts into the notification bar immediately</div>
              </div>
              <input
                type="checkbox"
                checked={prefs.liveWebSocket}
                onChange={(e) => updatePref("liveWebSocket", e.target.checked)}
                className="h-4 w-4 accent-[#2d6a2e]"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-[#eee] p-3">
              <div>
                <div className="font-semibold text-[#1a1a1a]">Include Appointment Escalations</div>
                <div className="text-[#777]">Show pending manual clinic slots in the bell dropdown</div>
              </div>
              <input
                type="checkbox"
                checked={prefs.showAppointmentReminders}
                onChange={(e) => updatePref("showAppointmentReminders", e.target.checked)}
                className="h-4 w-4 accent-[#2d6a2e]"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-[#eee] p-3">
              <div>
                <div className="font-semibold text-[#1a1a1a]">Alert Chime Sound</div>
                <div className="text-[#777]">Play a soft sound when a new open triage alert arrives</div>
              </div>
              <input
                type="checkbox"
                checked={prefs.soundEnabled}
                onChange={(e) => updatePref("soundEnabled", e.target.checked)}
                className="h-4 w-4 accent-[#2d6a2e]"
              />
            </label>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Polling Interval</label>
                <select
                  value={prefs.pollIntervalSec}
                  onChange={(e) => updatePref("pollIntervalSec", Number(e.target.value))}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value={5}>Every 5 seconds</option>
                  <option value={8}>Every 8 seconds (Default)</option>
                  <option value={15}>Every 15 seconds</option>
                  <option value={30}>Every 30 seconds</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Default Check-in Channel</label>
                <select
                  value={prefs.defaultChannel}
                  onChange={(e) =>
                    updatePref("defaultChannel", e.target.value as CareBridgePreferences["defaultChannel"])
                  }
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value="voice">Voice Call</option>
                  <option value="whatsapp">WhatsApp</option>
                  <option value="sms">SMS</option>
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  saveSeenNotificationIds(new Set());
                  setMsg("Cleared read state for notifications — all open items show as unread again.");
                }}
              >
                Reset Read Notifications
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setPrefs(DEFAULT_PREFERENCES);
                  savePreferences(DEFAULT_PREFERENCES);
                  setMsg("Restored default workspace settings.");
                }}
              >
                Reset Defaults
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card className={cardClass}>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">Normal WhatsApp Connection</CardTitle>
            <Badge
              variant="outline"
              className={
                waStatus?.connected
                  ? "border-green-300 bg-green-50 text-green-800"
                  : "border-amber-300 bg-amber-50 text-amber-800"
              }
            >
              {waStatus?.connected ? `Connected (${waStatus.phone || "Linked"})` : "Not Connected"}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <p className="text-[#666]">
              Send real check-ins and interactive replies directly from your linked WhatsApp number without Twilio.
            </p>
            {waStatus?.qr_data_url && !waStatus.connected && (
              <div className="flex flex-col items-center rounded-xl border border-[#eee] bg-[#fafafa] p-4">
                <img src={waStatus.qr_data_url} alt="WhatsApp QR Code" className="h-44 w-44 rounded-lg bg-white p-2 shadow-sm" />
                <p className="mt-2 text-[11px] text-[#666]">
                  Open WhatsApp → Linked Devices → Link a Device and scan this QR code.
                </p>
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                disabled={busyKey === "wa_connect"}
                onClick={() => void handleConnectWa()}
                className="bg-[#2d6a2e] text-white hover:bg-[#245625]"
              >
                {waStatus?.connected ? "Refresh Pairing" : "Connect / Show QR"}
              </Button>
              {waStatus?.connected && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={busyKey === "wa_logout"}
                  onClick={() => void handleLogoutWa()}
                >
                  Disconnect WhatsApp
                </Button>
              )}
              <Link href="/simulator">
                <Button type="button" variant="outline">
                  Open Check-in Lab →
                </Button>
              </Link>
            </div>

            <form onSubmit={handleSendTestWa} className="flex flex-wrap items-center gap-2 pt-2">
              <input
                value={testPhone}
                onChange={(e) => setTestPhone(e.target.value)}
                placeholder="+9198XXXXXXXX"
                className="min-w-[180px] flex-1 rounded-lg border border-[#ddd] px-3 py-2"
              />
              <Button
                type="submit"
                variant="outline"
                disabled={!waStatus?.connected || busyKey === "wa_test"}
              >
                {busyKey === "wa_test" ? "Sending..." : "Send Test WhatsApp"}
              </Button>
            </form>
            {waStatus?.last_error && (
              <div className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
                Gateway note: {waStatus.last_error}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className={cardClass}>
        <CardHeader>
          <CardTitle className="text-base">Patient Automated Check-in Channels &amp; Schedules</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="divide-y divide-[#f0f0f0] text-xs">
            {patients.slice(0, 10).map((p) => (
              <div key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-[180px]">
                  <Link href={`/patients/${p.id}`} className="font-semibold text-[#1a1a1a] hover:text-[#2d6a2e] hover:underline">
                    {p.name}
                  </Link>
                  <div className="text-[#777]">
                    {p.phone} · {p.reason || p.condition_id || "General"}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label={`Channel for ${p.name}`}
                    value={p.channel || "voice"}
                    disabled={busyKey === `pat:${p.id}`}
                    onChange={(e) => void handlePatientScheduleChange(p.id, { channel: e.target.value })}
                    className="rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
                  >
                    <option value="voice">Voice</option>
                    <option value="whatsapp">WhatsApp</option>
                    <option value="sms">SMS</option>
                  </select>
                  <select
                    aria-label={`Language for ${p.name}`}
                    value={p.language || "en"}
                    disabled={busyKey === `pat:${p.id}`}
                    onChange={(e) => void handlePatientScheduleChange(p.id, { language: e.target.value })}
                    className="rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
                  >
                    <option value="en">English (en)</option>
                    <option value="hi">Hindi (hi)</option>
                    <option value="ta">Tamil (ta)</option>
                    <option value="te">Telugu (te)</option>
                    <option value="bn">Bengali (bn)</option>
                    <option value="mr">Marathi (mr)</option>
                    <option value="es">Spanish (es)</option>
                  </select>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busyKey === `pat:${p.id}`}
                    onClick={() =>
                      void handlePatientScheduleChange(p.id, { schedule_paused: !p.schedule_paused })
                    }
                  >
                    {p.schedule_paused ? "Resume Schedule" : "Pause Schedule"}
                  </Button>
                </div>
              </div>
            ))}
            {patients.length === 0 && (
              <p className="py-4 text-center text-[#888]">No patients enrolled yet.</p>
            )}
          </div>
        </CardContent>
      </Card>

      <Card className={cardClass}>
        <CardHeader>
          <CardTitle className="text-base">Backend Microservices Health</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {services.map((s) => (
              <div key={s.id} className="rounded-xl border border-[#eee] bg-[#fafafa] p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#1a1a1a]">{s.name}</span>
                  <Badge
                    variant="outline"
                    className={
                      s.ok
                        ? "border-green-300 bg-green-50 text-green-800"
                        : "border-red-300 bg-red-50 text-red-700"
                    }
                  >
                    {s.ok ? "Healthy" : "Offline"}
                  </Badge>
                </div>
                <div className="mt-1 text-[11px] text-[#777]">{s.url}</div>
                <div className="mt-0.5 text-[11px] text-[#999]">Status: {s.detail}</div>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
