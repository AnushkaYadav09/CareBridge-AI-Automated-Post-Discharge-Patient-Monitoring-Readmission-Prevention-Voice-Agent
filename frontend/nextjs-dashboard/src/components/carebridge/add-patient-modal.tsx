"use client";

import { useEffect, useState } from "react";
import { api, type ProtocolItem } from "@/lib/api";
import { useDoctor } from "@/lib/doctor-context";

interface AddPatientModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}

export function AddPatientModal({ open, onClose, onCreated }: AddPatientModalProps) {
  const { doctor } = useDoctor();
  const [protocols, setProtocols] = useState<ProtocolItem[]>([]);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("+91");
  const [age, setAge] = useState("65");
  const [gender, setGender] = useState("male");
  const [conditionId, setConditionId] = useState("proto-chf");
  const [language, setLanguage] = useState("en");
  const [channel, setChannel] = useState("voice");
  const [callTime, setCallTime] = useState("09:00");
  const [diagnosis, setDiagnosis] = useState("");
  const [consentGiven, setConsentGiven] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    api
      .getProtocols()
      .then((list) => {
        if (list.length > 0) setProtocols(list);
      })
      .catch(() => {});
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (doctor?.role !== "admin") {
      setError("Patient enrolment requires Hospital Admin role. Please sign in as Hospital Admin.");
      return;
    }
    if (!consentGiven) {
      setError("Explicit patient consent must be ticked before enrolling.");
      return;
    }

    setBusy(true);
    try {
      await api.enrollPatient({
        name: name.trim(),
        phone: phone.trim(),
        age: age ? Number(age) : undefined,
        gender,
        language,
        channel,
        consent_given: consentGiven,
        condition_id: conditionId,
        preferred_call_time: callTime,
        diagnosis: diagnosis.trim() || undefined,
      });
      setName("");
      setPhone("+91");
      setDiagnosis("");
      setConsentGiven(false);
      onCreated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add patient");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="w-full max-w-lg rounded-2xl border border-[#e8e8e8] bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-bold text-[#1a1a1a]">Add / Enrol Patient</h2>
            <p className="text-xs text-[#666]">Enrol a discharged patient into daily AI monitoring</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-2 py-1 text-sm text-[#666] hover:bg-[#f2f2f2]"
            aria-label="Close"
          >
            &times;
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 text-sm">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Full Name *</label>
              <input
                required
                placeholder="e.g. Mr. Rajesh Sharma"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Phone (E.164) *</label>
              <input
                required
                placeholder="+919876543210"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Age</label>
              <input
                type="number"
                min={0}
                max={120}
                value={age}
                onChange={(e) => setAge(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Gender</label>
              <select
                value={gender}
                onChange={(e) => setGender(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              >
                <option value="male">Male</option>
                <option value="female">Female</option>
                <option value="other">Other</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Call Time</label>
              <input
                type="time"
                value={callTime}
                onChange={(e) => setCallTime(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Condition Protocol</label>
              <select
                value={conditionId}
                onChange={(e) => setConditionId(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              >
                {protocols.length > 0 ? (
                  protocols.map((pr) => (
                    <option key={pr.condition_id} value={pr.condition_id}>
                      {pr.condition}
                    </option>
                  ))
                ) : (
                  <>
                    <option value="proto-chf">CHF (Heart Failure)</option>
                    <option value="proto-hip">Hip Replacement</option>
                    <option value="proto-copd">COPD</option>
                    <option value="proto-pneumonia">Post-Pneumonia</option>
                    <option value="proto-abdominal">Abdominal Surgery</option>
                    <option value="proto-cardiac-surgery">Cardiac Surgery</option>
                  </>
                )}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Language</label>
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              >
                <option value="en">English (en)</option>
                <option value="hi">Hindi (hi)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-[#444]">Channel</label>
              <select
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
              >
                <option value="voice">Voice Call</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="sms">SMS</option>
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-[#444]">Diagnosis / Discharge Note (optional)</label>
            <input
              placeholder="e.g. Congestive Heart Failure — Post-Diuresis"
              value={diagnosis}
              onChange={(e) => setDiagnosis(e.target.value)}
              className="w-full rounded-lg border border-[#ddd] px-3 py-2 outline-none focus:border-[#2d6a2e]"
            />
          </div>

          <p className="rounded-lg border border-[#eef2ef] bg-[#f8fbf8] px-3 py-2 text-[11px] text-[#4a634b]">
            <strong>Channel behavior:</strong> <em>Voice Call</em> conducts a spoken check-in (Twilio Voice + TTS/STT or Check-in Lab browser voice); <em>WhatsApp</em> &amp; <em>SMS</em> run text check-ins (Twilio Messaging when live, or interactive chat in <strong>Check-in Lab</strong> in sandbox mode).
          </p>

          <label className="flex items-center gap-2 rounded-lg border border-[#eee] bg-[#fafafa] px-3 py-2 text-xs">
            <input
              type="checkbox"
              checked={consentGiven}
              onChange={(e) => setConsentGiven(e.target.checked)}
            />
            <span>Explicit patient consent obtained for daily automated follow-up</span>
          </label>

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-[#ddd] px-4 py-2 text-xs font-medium text-[#555] hover:bg-[#f5f5f5]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-[#2d6a2e] px-4 py-2 text-xs font-semibold text-white hover:bg-[#245625] disabled:opacity-60"
            >
              {busy ? "Enrolling..." : "Enrol Patient"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
