"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { SeverityBadge } from "@/components/severity-badge";
import { api, AlertItem, getAlertsWsUrl, KpiMetrics } from "@/lib/api";
import { formatEasternDateTime } from "@/lib/datetime";

const cardClass = "border border-[#e8e8e8] bg-white shadow-sm";

export default function AlertsPage() {
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [kpis, setKpis] = useState<KpiMetrics | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [wsLive, setWsLive] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchAll = useCallback(async () => {
    try {
      const [alertData, kpiData] = await Promise.all([api.getAlerts(), api.getKpis()]);
      setAlerts(alertData);
      setKpis(kpiData);
    } catch {
      /* ignore */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchAll();
    const interval = setInterval(() => void fetchAll(), 8000);

    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(getAlertsWsUrl());
      ws.onopen = () => setWsLive(true);
      ws.onclose = () => setWsLive(false);
      ws.onmessage = () => {
        void fetchAll();
      };
    } catch {
      setWsLive(false);
    }

    return () => {
      clearInterval(interval);
      ws?.close();
    };
  }, [fetchAll]);

  const handleAcknowledge = async (id: string) => {
    setErrorMsg(null);
    try {
      await api.updateAlertStatus(id, "acknowledged", notes[id]);
      await fetchAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to acknowledge alert");
    }
  };

  const handleResolve = async (id: string) => {
    const note = (notes[id] || "").trim();
    if (!note) {
      setErrorMsg("Please enter a nurse resolution note before closing the alert.");
      return;
    }
    setErrorMsg(null);
    try {
      await api.updateAlertStatus(id, "resolved", note);
      await fetchAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to resolve alert");
    }
  };

  const filtered = alerts.filter((a) => {
    const st = a.status || (a.acknowledged ? "acknowledged" : "open");
    if (statusFilter !== "all" && st !== statusFilter) return false;
    if (severityFilter !== "all" && a.severity !== severityFilter) return false;
    return true;
  });

  return (
    <div className="space-y-6 px-7 py-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-bold text-[#1a1a1a]">Triage Dashboard &amp; Live Alerts</h1>
          <p className="text-xs text-[#666]">
            Ranked by hybrid Risk Score (0-100) &bull;{" "}
            <span className={wsLive ? "font-semibold text-[#2d6a2e]" : "text-[#888]"}>
              {wsLive ? "WebSocket Live Feed Connected" : "Polling Mode"}
            </span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {(["all", "open", "acknowledged", "resolved"] as const).map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => setStatusFilter(s)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize ${
                statusFilter === s
                  ? "border-[#2d6a2e] bg-[#2d6a2e] text-white"
                  : "border-[#ddd] bg-white text-[#444]"
              }`}
            >
              {s}
            </button>
          ))}
          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5 text-xs text-[#333]"
          >
            <option value="all">All Risk Levels</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>
      </div>

      {kpis && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Card className={cardClass}>
            <CardContent className="p-4">
              <p className="text-xs text-[#777]">Enrolled Patients</p>
              <p className="mt-1 text-2xl font-bold text-[#1a1a1a]">{kpis.enrolled_patients}</p>
            </CardContent>
          </Card>
          <Card className={cardClass}>
            <CardContent className="p-4">
              <p className="text-xs text-[#777]">Check-in Completion</p>
              <p className="mt-1 text-2xl font-bold text-[#2d6a2e]">{kpis.checkin_completion_rate}%</p>
            </CardContent>
          </Card>
          <Card className={cardClass}>
            <CardContent className="p-4">
              <p className="text-xs text-[#777]">Open Alerts</p>
              <p className="mt-1 text-2xl font-bold text-[#dc2626]">{kpis.open_alerts}</p>
            </CardContent>
          </Card>
          <Card className={cardClass}>
            <CardContent className="p-4">
              <p className="text-xs text-[#777]">Avg Resolve Time</p>
              <p className="mt-1 text-2xl font-bold text-[#1a1a1a]">{kpis.avg_alert_resolve_minutes} min</p>
            </CardContent>
          </Card>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">
          {errorMsg}
        </div>
      )}

      {loading ? (
        <div className="p-8 text-center text-[#888]">Loading...</div>
      ) : filtered.length === 0 ? (
        <Card className={cardClass}>
          <CardContent className="p-8 text-center text-[#888]">No alerts matching filter.</CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {filtered.map((alert) => {
            const alertStatus = alert.status || (alert.acknowledged ? "acknowledged" : "open");
            return (
              <Card
                key={alert.id}
                className={`${cardClass} ${
                  alertStatus === "open" ? "border-red-200" : "opacity-90"
                }`}
              >
                <CardContent className="flex flex-col gap-4 p-4 lg:flex-row lg:items-start lg:justify-between">
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <SeverityBadge severity={alert.severity} />
                      <Badge variant="outline" className="border-[#ddd] bg-[#fafafa] text-[#111]">
                        Risk Score: {alert.risk_score ?? 50}/100
                      </Badge>
                      <Badge variant="outline" className="border-[#ddd] bg-[#fafafa] capitalize text-[#333]">
                        {alertStatus}
                      </Badge>
                      <Badge variant="outline" className="border-[#ddd] bg-[#fafafa] text-[#555]">
                        {alert.alert_type}
                      </Badge>
                      {alert.patient_name && (
                        <Link
                          href={`/patients/${alert.patient_id}`}
                          className="text-sm font-semibold text-[#2563eb] hover:underline"
                        >
                          {alert.patient_name} &rarr;
                        </Link>
                      )}
                    </div>
                    <p className="whitespace-pre-line text-sm text-[#222]">{alert.message}</p>
                    {alert.triggered_rules && alert.triggered_rules.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {alert.triggered_rules.map((r, i) => (
                          <span
                            key={`${r.rule_id}-${i}`}
                            className="rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 border border-amber-200"
                          >
                            {r.description} (+{r.points} pts{r.hard ? ", HARD" : ""})
                          </span>
                        ))}
                      </div>
                    )}
                    {alert.resolution_note && (
                      <p className="text-xs text-[#2d6a2e]">
                        <strong>Nurse note:</strong> {alert.resolution_note}
                      </p>
                    )}
                    <p className="text-xs text-[#888]">
                      {alert.created_at ? formatEasternDateTime(alert.created_at) : ""}
                    </p>
                  </div>

                  {alertStatus !== "resolved" && (
                    <div className="flex w-full flex-col gap-2 lg:w-72 shrink-0">
                      <input
                        type="text"
                        placeholder="Mandatory nurse resolution note..."
                        value={notes[alert.id] ?? ""}
                        onChange={(e) => setNotes((prev) => ({ ...prev, [alert.id]: e.target.value }))}
                        className="rounded-lg border border-[#ddd] px-3 py-1.5 text-xs outline-none focus:border-[#2d6a2e]"
                      />
                      <div className="flex gap-2">
                        {alertStatus === "open" && (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => void handleAcknowledge(alert.id)}
                            className="flex-1 rounded-[10px] border-[#e0e0e0] bg-[#fafafa] hover:bg-[#f0f0f0]"
                          >
                            Acknowledge
                          </Button>
                        )}
                        <Button
                          size="sm"
                          onClick={() => void handleResolve(alert.id)}
                          className="flex-1 rounded-[10px] bg-[#2d6a2e] text-white hover:bg-[#245625]"
                        >
                          Resolve Alert
                        </Button>
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
