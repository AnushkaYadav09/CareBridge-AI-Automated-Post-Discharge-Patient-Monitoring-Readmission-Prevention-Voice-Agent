"use client";

import { useCallback, useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RiskBadge } from "@/components/risk-badge";
import { api, PatientDetail } from "@/lib/api";
import { formatEasternDateTime } from "@/lib/datetime";
import { useDoctor } from "@/lib/doctor-context";

const cardClass = "border border-[#e8e8e8] bg-white shadow-sm";

interface SlotInfo {
  id: string;
  doctor_id: string;
  doctor_name: string;
  slot_start: string;
  slot_end: string;
}

export default function CustomerPortalPage() {
  const { doctor } = useDoctor();
  const [profile, setProfile] = useState<PatientDetail | null>(null);
  const [slots, setSlots] = useState<SlotInfo[]>([]);
  const [doctors, setDoctors] = useState<{ id: string; name: string; specialty: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // Interactive check-in state
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<string[]>([]);
  const [replyInput, setReplyInput] = useState("");
  const [checkinCompleted, setCheckinCompleted] = useState(false);
  const [checkinBusy, setCheckinBusy] = useState(false);

  // Appointment booking state
  const [showBook, setShowBook] = useState(false);
  const [bookType, setBookType] = useState("Cardiology Follow-up");
  const [bookSlotId, setBookSlotId] = useState("custom");
  const [bookCustomDt, setBookCustomDt] = useState("");
  const [bookNotes, setBookNotes] = useState("");
  const [bookBusy, setBookBusy] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [p, sList, dList] = await Promise.all([
        api.getCustomerProfile(),
        api.getAvailableSlots("low", undefined, 10).catch(() => []),
        api.getDoctors().catch(() => []),
      ]);
      setProfile(p);
      setSlots(sList);
      setDoctors(dList);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load patient profile");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (doctor?.role === "patient") {
      void loadData();
    }
  }, [doctor?.role, loadData]);

  const handleStartCheckin = async (channel: string) => {
    if (!profile) return;
    setCheckinBusy(true);
    setErr(null);
    setMsg(null);
    setCheckinCompleted(false);
    try {
      const res = await api.startSandboxSession(profile.id, channel);
      setSessionId(res.voice_session_id);
      setTranscript([`CareBridge: ${res.greeting}`, `CareBridge: ${res.first_question}`]);
      if (res.delivery_mode === "whatsapp_qr") {
        setMsg("Check-in started and sent to your WhatsApp! You can reply on WhatsApp or below.");
      } else {
        setMsg("Check-in session started. Answer each question below.");
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not start check-in");
    } finally {
      setCheckinBusy(false);
    }
  };

  const handleSendReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sessionId || !replyInput.trim()) return;
    const text = replyInput.trim();
    setReplyInput("");
    setCheckinBusy(true);
    setErr(null);
    try {
      setTranscript((prev) => [...prev, `You: ${text}`]);
      const res = await api.replySandboxSession(sessionId, text);
      setTranscript(res.transcript);
      if (res.completed) {
        setCheckinCompleted(true);
        setMsg("Check-in completed! Your care team has received your update.");
        await loadData();
      }
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to submit reply");
    } finally {
      setCheckinBusy(false);
    }
  };

  const handleBookAppointment = async (e: React.FormEvent) => {
    e.preventDefault();
    setBookBusy(true);
    setErr(null);
    setMsg(null);
    try {
      const chosenSlot = slots.find((s) => s.id === bookSlotId);
      await api.bookCustomerAppointment({
        appointment_type: bookType,
        slot_id: bookSlotId !== "custom" ? bookSlotId : undefined,
        scheduled_at:
          bookSlotId === "custom"
            ? bookCustomDt
              ? new Date(bookCustomDt).toISOString()
              : new Date(Date.now() + 86400000).toISOString()
            : undefined,
        notes: bookNotes.trim() || "Requested via Patient Portal",
        doctor_id: chosenSlot?.doctor_id || doctors[0]?.id,
        doctor_name: chosenSlot?.doctor_name || doctors[0]?.name,
      });
      setMsg("Follow-up appointment booked!");
      setBookNotes("");
      setShowBook(false);
      await loadData();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Booking failed");
    } finally {
      setBookBusy(false);
    }
  };

  const handleCancelAppt = async (id: string) => {
    setErr(null);
    setMsg(null);
    try {
      await api.cancelCustomerAppointment(id);
      setMsg("Appointment cancelled.");
      await loadData();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not cancel appointment");
    }
  };

  const handlePrefChange = async (patch: {
    channel?: string;
    language?: string;
    preferred_call_time?: string;
    schedule_paused?: boolean;
  }) => {
    setErr(null);
    setMsg(null);
    try {
      await api.updateCustomerSchedule(patch);
      setMsg("Your follow-up preferences were updated.");
      await loadData();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not update preferences");
    }
  };

  if (loading) {
    return <div className="p-8 text-center text-sm text-[#888]">Loading your health portal...</div>;
  }

  if (!profile) {
    return (
      <div className="p-8 text-center text-sm text-red-700">
        {err || "Unable to load your patient profile."}
      </div>
    );
  }

  return (
    <div className="space-y-6 px-7 py-6">
      {/* Header Banner */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-bold text-[#1a1a1a]">Welcome, {profile.name}</h1>
          <p className="text-sm text-[#666]">
            {profile.discharge_summary?.diagnosis || "Post-Discharge Care Plan"} · Phone: {profile.phone}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <RiskBadge level={profile.risk_level} />
          <Badge variant="outline" className="border-[#ddd] bg-[#fafafa] text-[#333]">
            Risk Score: {profile.risk_score ?? 0}/100
          </Badge>
          <Badge variant="outline" className="border-green-200 bg-green-50 text-green-800 uppercase">
            {profile.channel || "whatsapp"} · {profile.language || "en"}
          </Badge>
        </div>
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

      {/* Self Check-in & Discharge Plan */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className={cardClass}>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle className="text-base">Daily Symptom Check-in</CardTitle>
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={checkinBusy}
                onClick={() => void handleStartCheckin("whatsapp")}
                className="bg-[#2d6a2e] text-white hover:bg-[#245625]"
              >
                Check-in via WhatsApp
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={checkinBusy}
                onClick={() => void handleStartCheckin("voice")}
              >
                Web Chat Check-in
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {!sessionId ? (
              <p className="rounded-lg border border-[#eee] bg-[#fafafa] p-4 text-[#666]">
                Click <strong>Check-in via WhatsApp</strong> to receive your check-in on WhatsApp, or{" "}
                <strong>Web Chat Check-in</strong> to answer today&apos;s health questions directly here.
              </p>
            ) : (
              <>
                <div className="max-h-60 space-y-2 overflow-y-auto rounded-lg border border-[#eee] bg-[#fafafa] p-3">
                  {transcript.map((line, i) => {
                    const isPatient = line.startsWith("Patient:") || line.startsWith("You:");
                    return (
                      <div
                        key={i}
                        className={`rounded-lg px-3 py-2 ${
                          isPatient
                            ? "ml-6 bg-[#2d6a2e] text-white"
                            : "mr-6 border border-[#e5e7eb] bg-white text-[#1a1a1a]"
                        }`}
                      >
                        {line}
                      </div>
                    );
                  })}
                </div>
                {!checkinCompleted && (
                  <form onSubmit={handleSendReply} className="flex gap-2">
                    <input
                      value={replyInput}
                      onChange={(e) => setReplyInput(e.target.value)}
                      placeholder="Type your answer (e.g. yes, 3, 98, no fever)..."
                      className="flex-1 rounded-lg border border-[#ddd] px-3 py-2"
                    />
                    <Button type="submit" disabled={checkinBusy} className="bg-[#2d6a2e] text-white">
                      Send
                    </Button>
                  </form>
                )}
              </>
            )}
          </CardContent>
        </Card>

        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">My Discharge Plan &amp; Medications</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="rounded-lg border border-[#eee] bg-[#fafafa] p-3">
              <div className="font-semibold text-[#1a1a1a]">Care Instructions</div>
              <p className="mt-1 leading-relaxed text-[#555]">
                {profile.discharge_summary?.instructions ||
                  "Complete daily symptom check-ins and attend scheduled follow-up clinic appointments."}
              </p>
            </div>
            <div>
              <div className="mb-1.5 font-semibold text-[#1a1a1a]">
                Active Medications ({profile.medications.length})
              </div>
              {profile.medications.length === 0 ? (
                <p className="text-[#888]">No medications recorded yet.</p>
              ) : (
                <div className="grid gap-2 sm:grid-cols-2">
                  {profile.medications.map((m) => (
                    <div key={m.id} className="rounded-lg border border-[#eee] px-3 py-2">
                      <div className="font-semibold text-[#1a1a1a]">{m.name}</div>
                      <div className="text-[#666]">
                        {m.dosage} · {m.frequency}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Appointments & Preferences */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className={cardClass}>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle className="text-base">My Clinic Appointments ({profile.appointments.length})</CardTitle>
            <Button
              size="sm"
              onClick={() => setShowBook((v) => !v)}
              className="bg-[#2d6a2e] text-white hover:bg-[#245625]"
            >
              {showBook ? "Close" : "+ Book Follow-up"}
            </Button>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            {showBook && (
              <form onSubmit={handleBookAppointment} className="space-y-2.5 rounded-lg border border-[#e5e7eb] bg-[#fafafa] p-3">
                <div className="grid gap-2 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block font-semibold text-[#444]">Visit Type</label>
                    <select
                      value={bookType}
                      onChange={(e) => setBookType(e.target.value)}
                      className="w-full rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
                    >
                      <option value="Cardiology Follow-up">Cardiology Follow-up</option>
                      <option value="Orthopedic Wound Check">Orthopedic Wound Check</option>
                      <option value="Pulmonary Review">Pulmonary Review</option>
                      <option value="General Recovery Visit">General Recovery Visit</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block font-semibold text-[#444]">Doctor Slot</label>
                    <select
                      value={bookSlotId}
                      onChange={(e) => setBookSlotId(e.target.value)}
                      className="w-full rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
                    >
                      <option value="custom">Custom Date / Time</option>
                      {slots.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.doctor_name} — {formatEasternDateTime(s.slot_start)}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                {bookSlotId === "custom" && (
                  <input
                    type="datetime-local"
                    value={bookCustomDt}
                    onChange={(e) => setBookCustomDt(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
                  />
                )}
                <input
                  placeholder="Reason or symptoms for visit (optional)"
                  value={bookNotes}
                  onChange={(e) => setBookNotes(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] bg-white px-2.5 py-1.5"
                />
                <Button type="submit" disabled={bookBusy} className="bg-[#2d6a2e] text-white">
                  {bookBusy ? "Booking..." : "Confirm Booking"}
                </Button>
              </form>
            )}

            <div className="divide-y divide-[#f0f0f0]">
              {profile.appointments.length === 0 ? (
                <p className="py-4 text-center text-[#888]">No clinic appointments booked yet.</p>
              ) : (
                profile.appointments.map((ap) => (
                  <div key={ap.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <div className="font-semibold text-[#1a1a1a]">{ap.appointment_type}</div>
                      <div className="text-[#777]">
                        {ap.scheduled_at ? formatEasternDateTime(ap.scheduled_at) : "Time to be confirmed"}
                        {ap.notes ? ` · ${ap.notes}` : ""}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant="outline" className="capitalize">
                        {ap.status.replace(/_/g, " ")}
                      </Badge>
                      {ap.status !== "cancelled" && ap.status !== "completed" && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => void handleCancelAppt(ap.id)}
                          className="h-7 text-[11px] text-red-700"
                        >
                          Cancel
                        </Button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </CardContent>
        </Card>

        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">My Check-in Preferences</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Preferred Channel</label>
                <select
                  value={profile.channel || "whatsapp"}
                  onChange={(e) => void handlePrefChange({ channel: e.target.value })}
                  className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2"
                >
                  <option value="whatsapp">WhatsApp</option>
                  <option value="voice">Voice Call</option>
                  <option value="sms">SMS</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Language</label>
                <select
                  value={profile.language || "en"}
                  onChange={(e) => void handlePrefChange({ language: e.target.value })}
                  className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2"
                >
                  <option value="en">English (en)</option>
                  <option value="hi">Hindi (hi)</option>
                  <option value="ta">Tamil (ta)</option>
                  <option value="te">Telugu (te)</option>
                  <option value="bn">Bengali (bn)</option>
                  <option value="mr">Marathi (mr)</option>
                  <option value="es">Spanish (es)</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Daily Check-in Time</label>
                <input
                  type="time"
                  value={profile.preferred_call_time || "09:00"}
                  onChange={(e) => void handlePrefChange({ preferred_call_time: e.target.value })}
                  className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2"
                />
              </div>
              <div className="flex items-end">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void handlePrefChange({ schedule_paused: !profile.schedule_paused })}
                  className="w-full"
                >
                  {profile.schedule_paused ? "Resume Daily Check-ins" : "Pause Daily Check-ins"}
                </Button>
              </div>
            </div>

            {profile.alerts.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                <div className="font-semibold text-amber-900">
                  Active Care Team Alerts ({profile.alerts.filter((a) => !a.acknowledged).length} open)
                </div>
                <p className="mt-1 text-amber-800">{profile.alerts[0].message}</p>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent Check-in History */}
      <Card className={cardClass}>
        <CardHeader>
          <CardTitle className="text-base">Recent Check-ins &amp; Vitals History</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {profile.interactions.length === 0 ? (
            <p className="py-3 text-center text-[#888]">
              No check-ins completed yet. Start your first check-in above!
            </p>
          ) : (
            profile.interactions.slice(0, 5).map((ix) => (
              <div key={ix.id} className="rounded-lg border border-[#eee] bg-[#fafafa] p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold uppercase text-[#2d6a2e]">{ix.channel} check-in</span>
                  <span className="text-[#888]">{formatEasternDateTime(ix.created_at)}</span>
                </div>
                {ix.responses && ix.responses.length > 0 && (
                  <div className="mt-2 grid gap-1.5 sm:grid-cols-2">
                    {ix.responses.map((r, idx) => (
                      <div key={idx} className="rounded bg-white px-2.5 py-1.5 border border-[#eee]">
                        <span className="text-[#777]">{r.question_text || r.question}: </span>
                        <span className="font-semibold text-[#1a1a1a]">{r.answer}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
