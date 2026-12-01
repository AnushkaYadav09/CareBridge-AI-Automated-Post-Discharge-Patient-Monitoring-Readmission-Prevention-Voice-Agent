"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api, AppointmentItem, PatientSummary } from "@/lib/api";
import { formatEasternDateTime } from "@/lib/datetime";
import { useDoctor } from "@/lib/doctor-context";

const statusColors: Record<string, string> = {
  scheduled: "bg-blue-50 text-blue-900 border-blue-200",
  confirmed: "bg-green-50 text-green-900 border-green-200",
  completed: "bg-emerald-50 text-emerald-900 border-emerald-200",
  cancelled: "bg-red-50 text-red-800 border-red-200",
  pending: "bg-amber-50 text-amber-900 border-amber-200",
  pending_confirmation: "bg-gray-50 text-gray-600 border-gray-200",
  pending_manual: "bg-orange-50 text-orange-900 border-orange-300",
};

const statusLabel: Record<string, string> = {
  pending_manual: "Needs Manual Scheduling",
  pending_confirmation: "Awaiting Confirmation",
  confirmed: "Confirmed",
  scheduled: "Scheduled",
  completed: "Completed",
  cancelled: "Cancelled",
};

const cardClass = "border border-[#e8e8e8] bg-white shadow-sm";

interface DoctorInfo {
  id: string;
  name: string;
  specialty: string;
}

interface SlotInfo {
  id: string;
  doctor_id: string;
  doctor_name: string;
  slot_start: string;
  slot_end: string;
  status: string;
}

export default function AppointmentsPage() {
  const { doctor } = useDoctor();
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [doctors, setDoctors] = useState<DoctorInfo[]>([]);
  const [slots, setSlots] = useState<SlotInfo[]>([]);
  const [doctorFilter, setDoctorFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // Booking form state
  const [formPatientId, setFormPatientId] = useState("");
  const [formDoctorId, setFormDoctorId] = useState("");
  const [formType, setFormType] = useState("Cardiology Follow-up");
  const [formSlotId, setFormSlotId] = useState("custom");
  const [formCustomDt, setFormCustomDt] = useState("");
  const [formNotes, setFormNotes] = useState("");
  const [busy, setBusy] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [apptData, pList, dList, slotList] = await Promise.all([
        api.getAppointments(doctorFilter === "all" ? undefined : doctorFilter),
        api.getPatients(),
        api.getDoctors(),
        api.getAvailableSlots("low", undefined, 10),
      ]);
      apptData.sort((a, b) => {
        if (a.status === "pending_manual" && b.status !== "pending_manual") return -1;
        if (b.status === "pending_manual" && a.status !== "pending_manual") return 1;
        return new Date(b.created_at ?? 0).getTime() - new Date(a.created_at ?? 0).getTime();
      });
      setAppointments(apptData);
      setPatients(pList);
      setDoctors(dList);
      setSlots(slotList);
      if (pList.length > 0 && !formPatientId) setFormPatientId(pList[0].id);
      if (dList.length > 0 && !formDoctorId) setFormDoctorId(dList[0].id);
    } catch {
      /* ignore */
    } finally {
      setLoading(false);
    }
  }, [doctorFilter, formPatientId, formDoctorId]);

  useEffect(() => {
    void loadData();
    const interval = setInterval(() => void loadData(), 8000);
    return () => clearInterval(interval);
  }, [loadData]);

  const handleBook = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    if (!formPatientId) return;
    setBusy(true);
    try {
      const chosenDoc = doctors.find((d) => d.id === formDoctorId);
      const created = await api.createAppointment({
        patient_id: formPatientId,
        appointment_type: formType,
        status: formSlotId !== "custom" ? "pending_confirmation" : "scheduled",
        scheduled_at:
          formSlotId === "custom" && formCustomDt
            ? new Date(formCustomDt).toISOString()
            : formSlotId === "custom"
              ? new Date(Date.now() + 86400000).toISOString()
              : undefined,
        notes: formNotes.trim() || undefined,
        doctor_id: chosenDoc?.id,
        doctor_name: chosenDoc?.name,
      });

      if (formSlotId !== "custom") {
        await api.confirmAppointmentSlot({
          slot_id: formSlotId,
          appointment_id: created.id,
          patient_id: formPatientId,
        });
      }
      setMsg("Appointment booked successfully.");
      setFormNotes("");
      setShowForm(false);
      await loadData();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Booking failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAssignFirstSlot = async (ap: AppointmentItem) => {
    setErr(null);
    setMsg(null);
    const openSlot = slots[0];
    if (!openSlot) {
      await api.updateAppointment(ap.id, {
        status: "scheduled",
        scheduled_at: new Date(Date.now() + 86400000).toISOString(),
        doctor_name: doctors[0]?.name || "Dr. Priya Patel",
      });
    } else {
      await api.confirmAppointmentSlot({
        slot_id: openSlot.id,
        appointment_id: ap.id,
        patient_id: ap.patient_id,
      });
    }
    setMsg("Appointment confirmed with an available doctor slot.");
    await loadData();
  };

  const handleStatusChange = async (id: string, status: "completed" | "cancelled") => {
    setErr(null);
    setMsg(null);
    await api.updateAppointment(id, { status });
    setMsg(`Appointment marked ${status}.`);
    await loadData();
  };

  const filtered = appointments.filter((ap) => {
    if (statusFilter === "all") return true;
    return ap.status === statusFilter;
  });
  const pendingManualCount = appointments.filter((a) => a.status === "pending_manual").length;

  return (
    <div className="space-y-6 px-7 py-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-bold text-[#1a1a1a]">Clinic Appointments</h1>
          <p className="text-sm text-[#888]">
            Post-discharge clinic follow-ups, escalations &amp; doctor slot bookings
            {doctor ? ` · Signed in as ${doctor.name}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {pendingManualCount > 0 && (
            <Badge variant="outline" className="border-orange-300 bg-orange-50 text-orange-800">
              {pendingManualCount} need manual scheduling
            </Badge>
          )}
          <Badge variant="outline" className="border-[#ddd] bg-[#fafafa] text-[#555]">
            {filtered.length} shown
          </Badge>
          <Button
            onClick={() => setShowForm((v) => !v)}
            className="bg-[#2d6a2e] text-white hover:bg-[#245625]"
          >
            {showForm ? "Close Form" : "+ Book Appointment"}
          </Button>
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

      {showForm && (
        <Card className={cardClass}>
          <CardHeader>
            <CardTitle className="text-base">Book Follow-up Clinic Appointment</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleBook} className="grid gap-3 text-xs md:grid-cols-2">
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Patient</label>
                <select
                  value={formPatientId}
                  onChange={(e) => setFormPatientId(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                >
                  {patients.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.reason || "Post-discharge"})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Doctor</label>
                <select
                  value={formDoctorId}
                  onChange={(e) => setFormDoctorId(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                >
                  {doctors.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name} ({d.specialty})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Visit Type</label>
                <select
                  value={formType}
                  onChange={(e) => setFormType(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value="Cardiology Follow-up">Cardiology Follow-up</option>
                  <option value="Orthopedic Wound Check">Orthopedic Wound Check</option>
                  <option value="Pulmonary Review">Pulmonary Review</option>
                  <option value="Surgical Follow-up">Surgical Follow-up</option>
                  <option value="Urgent Triage Visit">Urgent Triage Visit</option>
                </select>
              </div>
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Available Doctor Slot</label>
                <select
                  value={formSlotId}
                  onChange={(e) => setFormSlotId(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                >
                  <option value="custom">Custom Date / Time</option>
                  {slots.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.doctor_name} — {formatEasternDateTime(s.slot_start)}
                    </option>
                  ))}
                </select>
              </div>
              {formSlotId === "custom" && (
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">Custom Date &amp; Time</label>
                  <input
                    type="datetime-local"
                    value={formCustomDt}
                    onChange={(e) => setFormCustomDt(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  />
                </div>
              )}
              <div className={formSlotId === "custom" ? "" : "md:col-span-2"}>
                <label className="mb-1 block font-semibold text-[#444]">Clinical Notes</label>
                <input
                  placeholder="e.g. Post-discharge wound & medication review"
                  value={formNotes}
                  onChange={(e) => setFormNotes(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                />
              </div>
              <div className="md:col-span-2 flex justify-end gap-2">
                <Button type="button" variant="outline" onClick={() => setShowForm(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={busy} className="bg-[#2d6a2e] text-white">
                  {busy ? "Booking..." : "Confirm Appointment"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="Filter by doctor"
          value={doctorFilter}
          onChange={(e) => setDoctorFilter(e.target.value)}
          className="rounded-lg border border-[#ddd] bg-white px-3 py-1.5 text-xs text-[#333]"
        >
          <option value="all">All Doctors</option>
          {doctors.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name} ({d.specialty})
            </option>
          ))}
        </select>
        {(["all", "scheduled", "confirmed", "pending_manual", "completed", "cancelled"] as const).map((st) => (
          <button
            key={st}
            type="button"
            onClick={() => setStatusFilter(st)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium capitalize ${
              statusFilter === st
                ? "border-[#2d6a2e] bg-[#2d6a2e] text-white"
                : "border-[#ddd] bg-white text-[#444]"
            }`}
          >
            {st.replace(/_/g, " ")}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="p-8 text-center text-[#888]">Loading...</div>
      ) : filtered.length === 0 ? (
        <Card className={cardClass}>
          <CardContent className="p-8 text-center text-[#888]">No appointments matching filter.</CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {filtered.map((ap) => (
            <Card
              key={ap.id}
              className={`${cardClass} ${ap.status === "pending_manual" ? "border-orange-200" : ""}`}
            >
              <CardContent className="flex flex-col gap-3 p-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold capitalize text-[#1a1a1a]">
                        {ap.appointment_type.replace(/_/g, " ")}
                      </span>
                      {ap.patient_name && (
                        <Link
                          href={`/patients/${ap.patient_id}`}
                          className="text-sm font-medium text-[#2563eb] hover:underline"
                        >
                          {ap.patient_name} &rarr;
                        </Link>
                      )}
                      <Badge
                        variant="outline"
                        className={statusColors[ap.status] || "border-[#ddd] bg-[#fafafa] text-[#555]"}
                      >
                        {statusLabel[ap.status] || ap.status}
                      </Badge>
                    </div>
                    {ap.doctor_name && (
                      <p className="text-xs text-[#555]">
                        <strong>Doctor:</strong> {ap.doctor_name}
                      </p>
                    )}
                    {ap.notes && <p className="text-xs text-[#777]">{ap.notes}</p>}
                  </div>

                  <div className="flex flex-col items-start gap-2 sm:items-end">
                    <p className="text-xs font-medium text-[#333]">
                      {ap.scheduled_at ? formatEasternDateTime(ap.scheduled_at) : "Time TBD"}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {(ap.status === "pending_manual" || ap.status === "pending_confirmation") && (
                        <Button
                          size="sm"
                          onClick={() => void handleAssignFirstSlot(ap)}
                          className="h-7 bg-[#2d6a2e] px-2.5 text-xs text-white"
                        >
                          Confirm Slot
                        </Button>
                      )}
                      {ap.status !== "completed" && ap.status !== "cancelled" && (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void handleStatusChange(ap.id, "completed")}
                            className="h-7 px-2.5 text-xs"
                          >
                            Complete
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void handleStatusChange(ap.id, "cancelled")}
                            className="h-7 border-red-200 px-2.5 text-xs text-red-700 hover:bg-red-50"
                          >
                            Cancel
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
