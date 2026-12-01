"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, ProtocolItem, SupportTicketItem } from "@/lib/api";
import { useDoctor } from "@/lib/doctor-context";
import { formatEasternDateTime } from "@/lib/datetime";

const cardClass = "border border-[#e8e8e8] bg-white shadow-sm";

const WORKFLOW_STEPS = [
  {
    step: "1. Enrol Patient & Discharge Plan",
    desc: "Add discharged patients on the Patients page (or upload a discharge summary) with phone, condition protocol, language, and consent.",
    href: "/",
    cta: "Go to Patients",
  },
  {
    step: "2. Connect WhatsApp & Test Check-ins",
    desc: "Link your WhatsApp QR in Settings or Check-in Lab, and run Voice, WhatsApp, or SMS check-in sessions.",
    href: "/simulator",
    cta: "Open Check-in Lab",
  },
  {
    step: "3. Respond to Triage Alerts",
    desc: "Watch the top Notification Bar or Triage Alerts page for Red/Amber risk scores, then acknowledge or resolve with a nurse note.",
    href: "/alerts",
    cta: "View Triage Alerts",
  },
  {
    step: "4. Book & Confirm Appointments",
    desc: "Schedule follow-up clinic slots or resolve 'Needs Manual Scheduling' escalations for any doctor.",
    href: "/appointments",
    cta: "Manage Appointments",
  },
];

const FAQS = [
  {
    q: "How do I connect Normal WhatsApp without Twilio?",
    a: "Open Settings or Check-in Lab, click Connect / Show QR under Normal WhatsApp Connection, and scan the QR code from WhatsApp → Linked Devices on your phone.",
  },
  {
    q: "Why does an alert require a resolution note before closing?",
    a: "CareBridge enforces clinical auditability: resolving a triage alert requires documenting what action the nurse or physician took (e.g., called patient, adjusted medication, booked ER/clinic visit).",
  },
  {
    q: "What happens when a patient replies STOP on WhatsApp or SMS?",
    a: "The patient is automatically marked opted out, future automated daily follow-ups stop immediately, and staff can resume consent from the patient's record or Settings.",
  },
  {
    q: "How are Green, Amber, and Red risk scores calculated?",
    a: "Each check-in combines condition-specific clinical red-flag rules, IoT vitals (if present), and ML risk scoring on a 0–100 scale: Green (<40), Amber (40–69), and Red (>=70 or hard emergency red-flag trigger).",
  },
];

export default function HelpSupportPage() {
  const { doctor } = useDoctor();
  const [protocols, setProtocols] = useState<ProtocolItem[]>([]);
  const [services, setServices] = useState<
    { id: string; name: string; url: string; ok: boolean; detail: string }[]
  >([]);
  const [waConnected, setWaConnected] = useState<boolean | null>(null);
  const [faqQuery, setFaqQuery] = useState("");
  const [tickets, setTickets] = useState<SupportTicketItem[]>([]);
  const [category, setCategory] = useState("WhatsApp / Messaging");
  const [priority, setPriority] = useState<"low" | "medium" | "high">("medium");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [diagRunning, setDiagRunning] = useState(false);

  const runDiagnostics = useCallback(async () => {
    setDiagRunning(true);
    try {
      const [svc, wa, protos, ticketRows] = await Promise.all([
        api.getServicesHealth(),
        api.getWhatsAppQrStatus().catch(() => null),
        api.getProtocols().catch(() => []),
        api.getSupportTickets().catch(() => []),
      ]);
      setServices(svc);
      setWaConnected(wa ? Boolean(wa.connected) : false);
      setProtocols(protos);
      setTickets(ticketRows);
    } finally {
      setDiagRunning(false);
    }
  }, []);

  useEffect(() => {
    void runDiagnostics();
  }, [runDiagnostics]);

  const filteredFaqs = FAQS.filter((item) => {
    const q = faqQuery.trim().toLowerCase();
    if (!q) return true;
    return item.q.toLowerCase().includes(q) || item.a.toLowerCase().includes(q);
  });

  const handleSubmitTicket = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!subject.trim() || !description.trim()) return;
    try {
      const created = await api.createSupportTicket({
        category,
        priority,
        subject: subject.trim(),
        description: description.trim(),
      });
      setTickets((prev) => [created, ...prev]);
      setSubject("");
      setDescription("");
      setMsg(`Support request ${created.ticket_code} saved to CareBridge support queue.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to submit support request");
    }
  };

  const handleCopyDiagnostics = async () => {
    const summary = [
      `CareBridge Diagnostics (${new Date().toISOString()})`,
      `Staff: ${doctor?.name} (${doctor?.role})`,
      `WhatsApp QR Connected: ${waConnected ? "Yes" : "No"}`,
      ...services.map((s) => `- ${s.name} (${s.url}): ${s.ok ? "Healthy" : `Offline (${s.detail})`}`),
    ].join("\n");
    try {
      await navigator.clipboard.writeText(summary);
      setMsg("Copied system diagnostics summary to clipboard.");
    } catch {
      setMsg("Diagnostics ready in the System Diagnostics panel above.");
    }
  };

  return (
    <div className="space-y-6 px-7 py-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-bold text-[#1a1a1a]">Help &amp; Clinical Support</h1>
          <p className="text-sm text-[#888]">
            CareBridge user guide, condition protocols, live diagnostics &amp; support requests
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => void runDiagnostics()} disabled={diagRunning}>
            {diagRunning ? "Checking..." : "Run Diagnostics"}
          </Button>
          <Button variant="outline" onClick={() => void handleCopyDiagnostics()}>
            Copy Diagnostics
          </Button>
        </div>
      </div>

      {msg && (
        <div className="rounded-lg border border-green-200 bg-green-50 px-4 py-2 text-sm text-green-800">
          {msg}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {WORKFLOW_STEPS.map((w) => (
          <Card key={w.step} className={cardClass}>
            <CardContent className="flex h-full flex-col justify-between gap-3 p-4 text-xs">
              <div>
                <h2 className="font-bold text-[#1a1a1a]">{w.step}</h2>
                <p className="mt-1.5 leading-relaxed text-[#666]">{w.desc}</p>
              </div>
              <Link href={w.href} className="font-semibold text-[#2d6a2e] hover:underline">
                {w.cta} →
              </Link>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">Live System Diagnostics</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid gap-2 sm:grid-cols-2">
              {services.map((s) => (
                <div key={s.id} className="flex items-center justify-between rounded-lg border border-[#eee] bg-[#fafafa] px-3 py-2">
                  <div>
                    <div className="font-semibold text-[#1a1a1a]">{s.name}</div>
                    <div className="text-[11px] text-[#888]">{s.url}</div>
                  </div>
                  <Badge
                    variant="outline"
                    className={
                      s.ok
                        ? "border-green-300 bg-green-50 text-green-800"
                        : "border-red-300 bg-red-50 text-red-700"
                    }
                  >
                    {s.ok ? "Online" : "Offline"}
                  </Badge>
                </div>
              ))}
            </div>
            <div className="flex items-center justify-between rounded-lg border border-[#eee] px-3 py-2">
              <span className="font-semibold text-[#1a1a1a]">Normal WhatsApp Gateway</span>
              <Badge
                variant="outline"
                className={
                  waConnected
                    ? "border-green-300 bg-green-50 text-green-800"
                    : "border-amber-300 bg-amber-50 text-amber-800"
                }
              >
                {waConnected ? "Connected" : "Needs QR Scan"}
              </Badge>
            </div>
            <div className="rounded-lg border border-[#eee] bg-[#fafafa] p-3">
              <div className="font-semibold text-[#1a1a1a]">
                Active Condition Protocols ({protocols.length})
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {protocols.map((p) => (
                  <Badge key={p.condition_id} variant="outline" className="border-[#ddd] bg-white text-[#444]">
                    {p.name}
                  </Badge>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>

        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">Submit Support Request / Report Issue</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmitTicket} className="space-y-3 text-xs">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">Category</label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  >
                    <option value="WhatsApp / Messaging">WhatsApp / Messaging</option>
                    <option value="Triage Alert">Triage Alert</option>
                    <option value="Appointments">Appointments</option>
                    <option value="Patient Enrollment">Patient Enrollment</option>
                    <option value="Bug / Technical">Bug / Technical</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">Priority</label>
                  <select
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as "low" | "medium" | "high")}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High (Urgent)</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Subject</label>
                <input
                  required
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Short summary of the issue or question..."
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                />
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Details</label>
                <textarea
                  required
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Include patient name/phone, channel (Voice/WhatsApp/SMS), and steps to reproduce..."
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                />
              </div>
              <Button type="submit" className="bg-[#2d6a2e] text-white hover:bg-[#245625]">
                Submit Support Ticket
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card className={cardClass}>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <CardTitle className="text-base">Frequently Asked Questions</CardTitle>
          <input
            type="search"
            value={faqQuery}
            onChange={(e) => setFaqQuery(e.target.value)}
            placeholder="Filter FAQs..."
            className="w-full rounded-lg border border-[#ddd] px-3 py-1.5 text-xs sm:w-64"
          />
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {filteredFaqs.map((item) => (
            <details key={item.q} className="rounded-lg border border-[#eee] bg-[#fafafa] px-4 py-3">
              <summary className="cursor-pointer font-semibold text-[#1a1a1a]">{item.q}</summary>
              <p className="mt-2 leading-relaxed text-[#555]">{item.a}</p>
            </details>
          ))}
          {filteredFaqs.length === 0 && (
            <p className="py-3 text-center text-[#888]">No FAQ topics match your search.</p>
          )}
        </CardContent>
      </Card>

      {tickets.length > 0 && (
        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">Recent Support Requests ({tickets.length})</CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-[#f0f0f0] text-xs">
            {tickets.map((t) => (
              <div key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div>
                  <span className="font-mono font-semibold text-[#2d6a2e]">{t.ticket_code}</span> ·{" "}
                  <span className="font-semibold text-[#1a1a1a]">{t.subject}</span>
                  <div className="text-[#777]">
                    {t.category} · {t.description}
                  </div>
                  {t.resolution_note && (
                    <div className="mt-0.5 text-[#2d6a2e]">Staff note: {t.resolution_note}</div>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className="capitalize">
                    {t.status.replace(/_/g, " ")}
                  </Badge>
                  <Badge variant="outline" className="uppercase">
                    {t.priority}
                  </Badge>
                  <span className="text-[#888]">{formatEasternDateTime(t.created_at)}</span>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
