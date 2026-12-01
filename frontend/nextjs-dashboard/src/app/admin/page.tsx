"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  api,
  AuditLogItem,
  PatientSummary,
  ProtocolItem,
  StaffUserItem,
  SupportTicketItem,
} from "@/lib/api";
import { useDoctor } from "@/lib/doctor-context";

export default function AdminConsolePage() {
  const { doctor } = useDoctor();
  const [protocols, setProtocols] = useState<ProtocolItem[]>([]);
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [users, setUsers] = useState<StaffUserItem[]>([]);
  const [doctors, setDoctors] = useState<{ id: string; name: string; specialty: string }[]>([]);
  const [tickets, setTickets] = useState<SupportTicketItem[]>([]);
  const [audits, setAudits] = useState<AuditLogItem[]>([]);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Doctor & slot form
  const [docName, setDocName] = useState("");
  const [docSpec, setDocSpec] = useState("Cardiology & Post-Discharge");
  const [slotDoctorId, setSlotDoctorId] = useState("");
  const [slotStartDt, setSlotStartDt] = useState("");
  const [ticketNotes, setTicketNotes] = useState<Record<string, string>>({});

  // Enrol patient form
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("+91");
  const [age, setAge] = useState("65");
  const [gender, setGender] = useState("male");
  const [language, setLanguage] = useState("hi");
  const [channel, setChannel] = useState("voice");
  const [conditionId, setConditionId] = useState("proto-chf");
  const [callTime, setCallTime] = useState("09:00");
  const [consentGiven, setConsentGiven] = useState(false);

  // User form
  const [uEmail, setUEmail] = useState("");
  const [uName, setUName] = useState("");
  const [uPass, setUPass] = useState("");
  const [uRole, setURole] = useState<"nurse" | "admin">("nurse");

  const loadAll = useCallback(async () => {
    try {
      const [pList, protos] = await Promise.all([api.getPatients(), api.getProtocols()]);
      setPatients(pList);
      setProtocols(protos);
      if (doctor?.role === "admin") {
        const [uList, aList, dList, tList] = await Promise.all([
          api.getUsers(),
          api.getAuditLogs(40),
          api.getDoctors(),
          api.getSupportTickets(),
        ]);
        setUsers(uList);
        setAudits(aList);
        setDoctors(dList);
        setTickets(tList);
        if (dList.length > 0 && !slotDoctorId) setSlotDoctorId(dList[0].id);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load admin data");
    }
  }, [doctor?.role]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  if (doctor?.role !== "admin") {
    return (
      <div className="p-8">
        <Card className="border border-amber-200 bg-amber-50">
          <CardContent className="p-6 text-sm text-amber-900">
            Admin Console requires <strong>admin</strong> role. Sign in with{" "}
            <code>admin@carebridge.ai</code> on the login page.
          </CardContent>
        </Card>
      </div>
    );
  }

  const handleEnroll = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    if (!consentGiven) {
      setErrorMsg("Patient consent must be ticked before enrolling.");
      return;
    }
    try {
      const res = await api.enrollPatient({
        name,
        phone,
        age: age ? Number(age) : undefined,
        gender,
        language,
        channel,
        consent_given: consentGiven,
        condition_id: conditionId,
        preferred_call_time: callTime,
      });
      setStatusMsg(`Enrolled ${res.name} (${res.condition_id}) and scheduled check-in.`);
      setName("");
      setConsentGiven(false);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Enrollment failed");
    }
  };

  const handleTogglePause = async (p: PatientSummary) => {
    setErrorMsg(null);
    try {
      await api.updatePatientSchedule(p.id, { schedule_paused: !p.schedule_paused });
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Schedule update failed");
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      await api.createUser({ email: uEmail, name: uName, password: uPass, role: uRole });
      setUEmail("");
      setUName("");
      setUPass("");
      setStatusMsg(`Created ${uRole} account.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "User creation failed");
    }
  };

  const handleCreateDoctor = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      const res = await api.createDoctor({
        name: docName.trim(),
        specialty: docSpec.trim(),
        generate_default_slots: true,
      });
      setDocName("");
      setStatusMsg(`Added ${res.name} (${res.specialty}) with ${res.slots_created} clinic slots.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to create doctor");
    }
  };

  const handleCreateSlot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!slotDoctorId || !slotStartDt) return;
    setErrorMsg(null);
    try {
      await api.createDoctorSlot(slotDoctorId, {
        slot_start: new Date(slotStartDt).toISOString(),
      });
      setSlotStartDt("");
      setStatusMsg("Added custom doctor availability slot.");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to add slot");
    }
  };

  const handleResolveTicket = async (ticketId: string, status: "in_progress" | "resolved") => {
    setErrorMsg(null);
    try {
      await api.updateSupportTicket(ticketId, {
        status,
        resolution_note: ticketNotes[ticketId]?.trim() || undefined,
      });
      setStatusMsg(`Updated ticket status to ${status}.`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Ticket update failed");
    }
  };

  return (
    <div className="space-y-6 px-7 py-6">
      <h1 className="text-[22px] font-bold text-[#1a1a1a]">Hospital Admin Console</h1>

      {statusMsg && (
        <div className="rounded-lg border border-green-200 bg-green-50 px-4 py-2.5 text-sm text-green-800">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="border border-[#e8e8e8] bg-white shadow-sm">
          <CardHeader>
            <CardTitle className="text-base">Enrol Discharged Patient (UC-01)</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleEnroll} className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-3">
                <input
                  required
                  placeholder="Patient full name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                />
                <input
                  required
                  placeholder="Phone (+91...)"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <input
                  type="number"
                  placeholder="Age"
                  value={age}
                  onChange={(e) => setAge(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                />
                <select
                  value={gender}
                  onChange={(e) => setGender(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value="male">Male</option>
                  <option value="female">Female</option>
                  <option value="other">Other</option>
                </select>
                <input
                  type="time"
                  value={callTime}
                  onChange={(e) => setCallTime(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <select
                  value={conditionId}
                  onChange={(e) => setConditionId(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                >
                  {protocols.map((pr) => (
                    <option key={pr.condition_id} value={pr.condition_id}>
                      {pr.condition}
                    </option>
                  ))}
                </select>
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value="en">English (en)</option>
                  <option value="hi">Hindi (hi)</option>
                </select>
                <select
                  value={channel}
                  onChange={(e) => setChannel(e.target.value)}
                  className="rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value="voice">Voice Call</option>
                  <option value="whatsapp">WhatsApp</option>
                  <option value="sms">SMS</option>
                </select>
              </div>
              <label className="flex items-center gap-2 rounded-lg border border-[#eee] bg-[#fafafa] px-3 py-2 text-xs">
                <input
                  type="checkbox"
                  checked={consentGiven}
                  onChange={(e) => setConsentGiven(e.target.checked)}
                />
                <span>Explicit patient consent obtained for daily automated follow-up</span>
              </label>
              <Button type="submit" className="w-full bg-[#2d6a2e] text-white hover:bg-[#245625]">
                Enrol &amp; Activate Schedule
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card className="border border-[#e8e8e8] bg-white shadow-sm">
          <CardHeader>
            <CardTitle className="text-base">Staff Users &amp; RBAC</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleCreateUser} className="grid grid-cols-2 gap-2 text-xs">
              <input
                required
                placeholder="Staff email"
                value={uEmail}
                onChange={(e) => setUEmail(e.target.value)}
                className="rounded-lg border border-[#ddd] px-2.5 py-2"
              />
              <input
                required
                placeholder="Full name"
                value={uName}
                onChange={(e) => setUName(e.target.value)}
                className="rounded-lg border border-[#ddd] px-2.5 py-2"
              />
              <input
                required
                type="password"
                placeholder="Password"
                value={uPass}
                onChange={(e) => setUPass(e.target.value)}
                className="rounded-lg border border-[#ddd] px-2.5 py-2"
              />
              <div className="flex gap-2">
                <select
                  value={uRole}
                  onChange={(e) => setURole(e.target.value as "nurse" | "admin")}
                  className="flex-1 rounded-lg border border-[#ddd] px-2 py-2"
                >
                  <option value="nurse">nurse</option>
                  <option value="admin">admin</option>
                </select>
                <Button type="submit" size="sm" className="bg-[#2d6a2e] text-white">
                  Add
                </Button>
              </div>
            </form>
            <div className="max-h-44 space-y-1.5 overflow-auto text-xs">
              {users.map((u) => (
                <div key={u.id} className="flex items-center justify-between rounded-lg border border-[#eee] px-3 py-1.5">
                  <span>
                    <strong>{u.name}</strong> ({u.email})
                  </span>
                  <Badge variant="outline" className="capitalize">
                    {u.role}
                  </Badge>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card className="border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Schedule Control</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {patients.map((p) => (
            <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#eee] px-3 py-2">
              <div className="flex items-center gap-2">
                <Link href={`/patients/${p.id}`} className="font-semibold text-[#2563eb] hover:underline">
                  {p.name}
                </Link>
                <Badge variant="outline">{p.condition_id || "proto-chf"}</Badge>
                <Badge variant="outline">{p.language || "en"}</Badge>
                <Badge variant="outline">{p.channel || "voice"}</Badge>
                {p.opted_out && <Badge className="bg-red-100 text-red-700">Opted Out</Badge>}
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[#666]">Time: {p.preferred_call_time || "09:00"}</span>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void handleTogglePause(p)}
                >
                  {p.schedule_paused ? "Resume Schedule" : "Pause Schedule"}
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="border border-[#e8e8e8] bg-white shadow-sm">
          <CardHeader>
            <CardTitle className="text-base">Doctors &amp; Clinic Availability Slots</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-xs">
            <form onSubmit={handleCreateDoctor} className="grid grid-cols-2 gap-2">
              <input
                required
                placeholder="Dr. Full Name"
                value={docName}
                onChange={(e) => setDocName(e.target.value)}
                className="rounded-lg border border-[#ddd] px-2.5 py-2"
              />
              <div className="flex gap-2">
                <input
                  required
                  placeholder="Specialty"
                  value={docSpec}
                  onChange={(e) => setDocSpec(e.target.value)}
                  className="flex-1 rounded-lg border border-[#ddd] px-2.5 py-2"
                />
                <Button type="submit" size="sm" className="bg-[#2d6a2e] text-white">
                  Add Doctor
                </Button>
              </div>
            </form>

            <form onSubmit={handleCreateSlot} className="flex flex-wrap items-center gap-2 rounded-lg border border-[#eee] bg-[#fafafa] p-2.5">
              <select
                value={slotDoctorId}
                onChange={(e) => setSlotDoctorId(e.target.value)}
                className="flex-1 rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
              >
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.specialty})
                  </option>
                ))}
              </select>
              <input
                required
                type="datetime-local"
                value={slotStartDt}
                onChange={(e) => setSlotStartDt(e.target.value)}
                className="rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
              />
              <Button type="submit" size="sm" variant="outline">
                + Add Slot
              </Button>
            </form>

            <div className="max-h-40 space-y-1.5 overflow-auto">
              {doctors.map((d) => (
                <div key={d.id} className="flex items-center justify-between rounded-lg border border-[#eee] px-3 py-1.5">
                  <span className="font-semibold text-[#1a1a1a]">{d.name}</span>
                  <span className="text-[#666]">{d.specialty}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        <Card className="border border-[#e8e8e8] bg-white shadow-sm">
          <CardHeader>
            <CardTitle className="text-base">Support Tickets Queue ({tickets.length})</CardTitle>
          </CardHeader>
          <CardContent className="max-h-72 space-y-2.5 overflow-auto text-xs">
            {tickets.length === 0 ? (
              <p className="py-4 text-center text-[#888]">No support tickets submitted yet.</p>
            ) : (
              tickets.map((t) => (
                <div key={t.id} className="space-y-2 rounded-lg border border-[#eee] bg-[#fafafa] p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[#1a1a1a]">
                      <span className="font-mono text-[#2d6a2e]">{t.ticket_code}</span> · {t.subject}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <Badge variant="outline" className="uppercase">{t.priority}</Badge>
                      <Badge variant="outline" className="capitalize">{t.status.replace(/_/g, " ")}</Badge>
                    </div>
                  </div>
                  <p className="text-[#555]">
                    {t.description} — <span className="text-[#888]">{t.reporter_name} ({t.reporter_role})</span>
                  </p>
                  {t.status !== "resolved" && (
                    <div className="flex flex-wrap gap-2">
                      <input
                        placeholder="Resolution note..."
                        value={ticketNotes[t.id] || ""}
                        onChange={(e) => setTicketNotes((prev) => ({ ...prev, [t.id]: e.target.value }))}
                        className="flex-1 rounded border border-[#ddd] bg-white px-2 py-1"
                      />
                      <Button size="sm" variant="outline" onClick={() => void handleResolveTicket(t.id, "in_progress")}>
                        In Progress
                      </Button>
                      <Button size="sm" className="bg-[#2d6a2e] text-white" onClick={() => void handleResolveTicket(t.id, "resolved")}>
                        Resolve
                      </Button>
                    </div>
                  )}
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Recent Audit Log</CardTitle>
        </CardHeader>
        <CardContent className="max-h-60 space-y-1.5 overflow-auto text-xs">
          {audits.map((a) => (
            <div key={a.id} className="flex items-center justify-between border-b border-[#f2f2f2] py-1.5">
              <span>
                <strong>{a.action}</strong> on {a.entity_type} ({a.entity_id.slice(0, 8)})
                {a.actor_email ? ` by ${a.actor_email}` : ""}
              </span>
              <span className="text-[#888]">{a.created_at}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
