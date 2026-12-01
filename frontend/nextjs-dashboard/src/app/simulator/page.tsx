"use client";

import { useCallback, useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { api, PatientSummary } from "@/lib/api";

interface SessionSummary {
  session_id: string;
  patient_id: string;
  patient_name: string;
  channel: string;
  language: string;
  delivery_mode: string;
  call_sid: string;
  completed: boolean;
  transcript: string[];
}

export default function SimulatorPage() {
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [patientId, setPatientId] = useState("");
  const [channel, setChannel] = useState("voice");
  const [phoneOverride, setPhoneOverride] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [activeChannel, setActiveChannel] = useState("voice");
  const [activeLang, setActiveLang] = useState("en");
  const [deliveryInfo, setDeliveryInfo] = useState<string | null>(null);
  const [transcript, setTranscript] = useState<string[]>([]);
  const [inputMsg, setInputMsg] = useState("");
  const [completed, setCompleted] = useState(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [voiceAudio, setVoiceAudio] = useState(true);
  const [listening, setListening] = useState(false);

  // IoT Simulator
  const [iotWeight, setIotWeight] = useState("74.5");
  const [iotTemp, setIotTemp] = useState("38.3");
  const [iotSpo2, setIotSpo2] = useState("91");
  const [iotPulse, setIotPulse] = useState("96");
  const [deviceKey, setDeviceKey] = useState("carebridge-esp32-dev-key");
  const [iotStatus, setIotStatus] = useState<string | null>(null);
  const [waMeUrl, setWaMeUrl] = useState<string | null>(null);

  // Normal WhatsApp QR Gateway
  const [qrConnected, setQrConnected] = useState(false);
  const [qrPhone, setQrPhone] = useState<string | null>(null);
  const [qrDataUrl, setQrDataUrl] = useState<string | null>(null);
  const [qrError, setQrError] = useState<string | null>(null);
  const [normalWaPhone, setNormalWaPhone] = useState("+91");
  const [normalWaMsg, setNormalWaMsg] = useState<string | null>(null);

  const speakText = useCallback(
    (text: string, lang: string, ch: string) => {
      if (!voiceAudio || ch !== "voice" || typeof window === "undefined" || !("speechSynthesis" in window)) {
        return;
      }
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text.replace(/^Agent:\s*/i, ""));
      utter.lang = lang.startsWith("hi") ? "hi-IN" : "en-US";
      utter.rate = 0.95;
      window.speechSynthesis.speak(utter);
    },
    [voiceAudio]
  );

  const refreshSessions = useCallback(async () => {
    try {
      setSessions(await api.getSandboxSessions());
    } catch {}
  }, []);

  const refreshQrStatus = useCallback(async () => {
    try {
      const qr = await api.getWhatsAppQrStatus();
      setQrConnected(qr.connected);
      setQrPhone(qr.phone);
      setQrDataUrl(qr.qr_data_url);
      setQrError(qr.last_error);
    } catch {}
  }, []);

  useEffect(() => {
    api.getPatients().then((list) => {
      setPatients(list);
      if (list.length > 0 && !patientId) {
        setPatientId(list[0].id);
        setChannel(list[0].channel || "voice");
      }
    });
    void refreshSessions();
    void refreshQrStatus();
  }, [patientId, refreshSessions, refreshQrStatus]);

  useEffect(() => {
    if (qrConnected) return;
    const timer = setInterval(() => {
      void refreshQrStatus();
    }, 3000);
    return () => clearInterval(timer);
  }, [qrConnected, refreshQrStatus]);

  const handlePatientChange = (id: string) => {
    setPatientId(id);
    const p = patients.find((x) => x.id === id);
    if (p?.channel) setChannel(p.channel);
  };

  const handleStart = async () => {
    if (!patientId) return;
    const res = await api.startSandboxSession(patientId, channel, phoneOverride);
    setSessionId(res.voice_session_id);
    setActiveChannel(res.channel);
    setActiveLang(res.language || "en");
    setDeliveryInfo(`${res.channel.toUpperCase()} (${res.delivery_mode || "sandbox"}) • SID: ${res.call_sid || "—"}`);
    setWaMeUrl(res.wa_me_url || null);
    setCompleted(false);
    const lines = [`Agent: ${res.greeting}`, `Agent: ${res.first_question}`];
    setTranscript(lines);
    speakText(`${res.greeting} ${res.first_question}`, res.language || "en", res.channel);
    await refreshSessions();
  };

  const sendTurn = async (msg: string) => {
    if (!sessionId || !msg.trim()) return;
    const res = await api.replySandboxSession(sessionId, msg.trim());
    setTranscript(res.transcript);
    setCompleted(res.completed);
    speakText(res.reply, activeLang, activeChannel);
    await refreshSessions();
  };

  const handleReply = async (e: React.FormEvent) => {
    e.preventDefault();
    const msg = inputMsg.trim();
    if (!msg) return;
    setInputMsg("");
    await sendTurn(msg);
  };

  const handleMicSpeak = () => {
    if (typeof window === "undefined") return;
    const w = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onerror: () => void;
        onend: () => void;
        start: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        onresult: (ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        onerror: () => void;
        onend: () => void;
        start: () => void;
      };
    };
    const Rec = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Rec) {
      alert("Browser SpeechRecognition is not supported here; type your answer in the box.");
      return;
    }
    const rec = new Rec();
    rec.lang = activeLang.startsWith("hi") ? "hi-IN" : "en-US";
    rec.interimResults = false;
    setListening(true);
    rec.onresult = (ev) => {
      const spoken = ev.results?.[0]?.[0]?.transcript || "";
      if (spoken) void sendTurn(spoken);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    rec.start();
  };

  const handleSelectExisting = (s: SessionSummary) => {
    setSessionId(s.session_id);
    setActiveChannel(s.channel);
    setActiveLang(s.language);
    setDeliveryInfo(`${s.channel.toUpperCase()} (${s.delivery_mode}) • SID: ${s.call_sid}`);
    setCompleted(s.completed);
    setTranscript(s.transcript);
  };

  const handleSendNormalWa = async () => {
    setNormalWaMsg(null);
    try {
      const res = await api.sendTestNormalWhatsApp(normalWaPhone);
      setNormalWaMsg(`Sent from ${res.from} to ${res.to} (ID: ${res.message_id})`);
    } catch (err) {
      setNormalWaMsg(`Error: ${err instanceof Error ? err.message : "Failed to send"}`);
    }
  };

  const handleLogoutQr = async () => {
    setNormalWaMsg(null);
    await api.logoutWhatsAppQr();
    setQrConnected(false);
    setQrPhone(null);
    setTimeout(() => void refreshQrStatus(), 1200);
  };

  const handleSendIot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!patientId) return;
    setIotStatus(null);
    try {
      const res = await api.ingestIotReading(deviceKey, {
        patient_id: patientId,
        weight_kg: Number(iotWeight),
        temperature_c: Number(iotTemp),
        spo2: Number(iotSpo2),
        pulse_bpm: Number(iotPulse),
      });
      setIotStatus(
        `Accepted (202): Risk Score ${res.risk_score}/100 (${res.risk_level.toUpperCase()})`
      );
    } catch (err) {
      setIotStatus(`Error: ${err instanceof Error ? err.message : "Failed"}`);
    }
  };

  return (
    <div className="space-y-6 px-7 py-6">
      <h1 className="text-[22px] font-bold text-[#1a1a1a]">
        Check-in Lab (Voice / WhatsApp / SMS) &amp; IoT Gateway
      </h1>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="border border-[#e8e8e8] bg-white shadow-sm">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">Voice / WhatsApp / SMS Check-in Runner</CardTitle>
            <label className="flex items-center gap-1.5 text-xs text-[#555]">
              <input
                type="checkbox"
                checked={voiceAudio}
                onChange={(e) => setVoiceAudio(e.target.checked)}
              />
              Voice TTS Audio
            </label>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-2">
              <select
                value={patientId}
                onChange={(e) => handlePatientChange(e.target.value)}
                className="min-w-[200px] flex-1 rounded-lg border border-[#ddd] px-3 py-2 text-xs"
              >
                {patients.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} — {p.phone} ({p.language || "en"})
                  </option>
                ))}
              </select>
              <select
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                className="rounded-lg border border-[#ddd] px-3 py-2 text-xs"
              >
                <option value="voice">Voice Call</option>
                <option value="whatsapp">WhatsApp</option>
                <option value="sms">SMS</option>
              </select>
              <input
                placeholder="Send to other phone (+91...)"
                value={phoneOverride}
                onChange={(e) => setPhoneOverride(e.target.value)}
                className="w-44 rounded-lg border border-[#ddd] px-3 py-2 text-xs"
              />
              <Button onClick={() => void handleStart()} className="bg-[#2d6a2e] text-white">
                Start Check-in
              </Button>
            </div>

            {deliveryInfo && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-[#f5f7f5] px-3 py-1.5 text-[11px] font-medium text-[#335]">
                <span>Session: {deliveryInfo}</span>
                {waMeUrl && activeChannel === "whatsapp" && (
                  <a
                    href={waMeUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded bg-[#25D366] px-2 py-0.5 text-[11px] font-semibold text-white hover:opacity-90"
                  >
                    Open in Normal WhatsApp (wa.me)
                  </a>
                )}
              </div>
            )}

            <div
              className={`h-72 space-y-2 overflow-auto rounded-lg border p-3 text-xs ${
                activeChannel === "whatsapp"
                  ? "border-[#cde5d0] bg-[#ece5dd]"
                  : activeChannel === "sms"
                    ? "border-[#d8e2ef] bg-[#f4f7fb]"
                    : "border-[#eee] bg-[#fafafa]"
              }`}
            >
              {transcript.length === 0 ? (
                <p className="text-[#666]">
                  Choose a patient and channel (Voice Call, WhatsApp, or SMS) and click{" "}
                  <strong>Start Check-in</strong>. With <code>SANDBOX_MODE=true</code>, check-ins run
                  interactively here without Twilio charges; set <code>SANDBOX_MODE=false</code> and
                  Twilio keys in <code>.env</code> to send real calls/messages.
                </p>
              ) : (
                transcript.map((line, idx) => {
                  const isAgent = line.startsWith("Agent:");
                  return (
                    <div
                      key={idx}
                      className={`max-w-[88%] rounded-lg px-3 py-2 shadow-xs ${
                        isAgent
                          ? "bg-white border border-[#e5e5e5] text-[#1a1a1a]"
                          : "ml-auto bg-[#dcf8c6] text-[#113d14]"
                      }`}
                    >
                      {line}
                    </div>
                  );
                })
              )}
            </div>

            <form onSubmit={handleReply} className="flex gap-2">
              <input
                value={inputMsg}
                disabled={!sessionId || completed}
                onChange={(e) => setInputMsg(e.target.value)}
                placeholder={
                  completed
                    ? "Check-in completed"
                    : "Type patient reply (e.g. 74, yes, chest pain, repeat, skip, stop)..."
                }
                className="flex-1 rounded-lg border border-[#ddd] px-3 py-2 text-xs"
              />
              {activeChannel === "voice" && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={!sessionId || completed || listening}
                  onClick={handleMicSpeak}
                >
                  {listening ? "Listening..." : "Mic"}
                </Button>
              )}
              <Button type="submit" disabled={!sessionId || completed} variant="outline">
                Send
              </Button>
            </form>
            {completed && (
              <Badge className="bg-[#2d6a2e] text-white">
                Check-in Complete &amp; Scored via Hybrid Rule + ML Engine
              </Badge>
            )}

            {sessions.length > 0 && (
              <div className="border-t border-[#eee] pt-3">
                <p className="mb-1.5 text-[11px] font-semibold text-[#666]">
                  Recent Active Sessions ({sessions.length})
                </p>
                <div className="max-h-28 space-y-1 overflow-auto text-[11px]">
                  {sessions.map((s) => (
                    <button
                      key={s.session_id}
                      type="button"
                      onClick={() => handleSelectExisting(s)}
                      className="flex w-full items-center justify-between rounded border border-[#eee] px-2.5 py-1 text-left hover:bg-[#f7f7f7]"
                    >
                      <span>
                        <strong>{s.patient_name}</strong> &bull; {s.channel.toUpperCase()} ({s.language})
                      </span>
                      <span className={s.completed ? "text-[#2d6a2e]" : "text-amber-700"}>
                        {s.completed ? "Completed" : "In Progress"}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="border border-[#e8e8e8] bg-white shadow-sm">
          <CardHeader>
            <CardTitle className="text-base">ESP32 IoT Vitals Gateway Simulator</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSendIot} className="space-y-3 text-xs">
              <div>
                <label className="mb-1 block font-semibold text-[#444]">Device Key (X-Device-Key)</label>
                <input
                  value={deviceKey}
                  onChange={(e) => setDeviceKey(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">Weight (kg)</label>
                  <input
                    value={iotWeight}
                    onChange={(e) => setIotWeight(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">Temperature (&deg;C)</label>
                  <input
                    value={iotTemp}
                    onChange={(e) => setIotTemp(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">SpO2 (%)</label>
                  <input
                    value={iotSpo2}
                    onChange={(e) => setIotSpo2(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-[#444]">Pulse (bpm)</label>
                  <input
                    value={iotPulse}
                    onChange={(e) => setIotPulse(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2"
                  />
                </div>
              </div>
              <Button type="submit" className="w-full bg-[#2d6a2e] text-white">
                Post Reading to /api/iot/readings
              </Button>
              {iotStatus && (
                <div className="rounded-lg border border-[#ddd] bg-[#fafafa] px-3 py-2 font-medium text-[#222]">
                  {iotStatus}
                </div>
              )}
            </form>
          </CardContent>
        </Card>
      </div>

      <Card className="border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-base">Normal WhatsApp (QR Scan — No Twilio Needed)</CardTitle>
            <p className="mt-0.5 text-xs text-[#666]">
              Link your normal WhatsApp via <strong>Linked Devices &rarr; Link a Device</strong>. Once linked, WhatsApp check-ins send &amp; receive real messages automatically.
            </p>
          </div>
          <Badge className={qrConnected ? "bg-[#2d6a2e] text-white" : "bg-amber-100 text-amber-900"}>
            {qrConnected ? `Connected (${qrPhone || "WhatsApp"})` : "Waiting for QR Scan"}
          </Badge>
        </CardHeader>
        <CardContent className="grid gap-6 md:grid-cols-[220px_1fr]">
          <div className="flex flex-col items-center justify-center rounded-xl border border-[#eee] bg-[#fafafa] p-3">
            {qrConnected ? (
              <div className="space-y-2 text-center text-xs">
                <p className="font-semibold text-[#2d6a2e]">WhatsApp Linked!</p>
                <p className="text-[#555]">{qrPhone}</p>
                <Button type="button" size="sm" variant="outline" onClick={() => void handleLogoutQr()}>
                  Unlink / Switch Account
                </Button>
              </div>
            ) : qrDataUrl ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={qrDataUrl} alt="WhatsApp Link QR Code" className="h-44 w-44 rounded-lg" />
            ) : (
              <div className="space-y-2 text-center text-xs text-[#777]">
                <p>Generating QR code...</p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void api.connectWhatsAppQr().then(() => refreshQrStatus())}
                >
                  Refresh QR
                </Button>
              </div>
            )}
          </div>

          <div className="space-y-3 text-xs">
            <p className="font-semibold text-[#333]">Send Real Normal WhatsApp Message</p>
            <div className="flex flex-wrap gap-2">
              <input
                placeholder="+917905638356"
                value={normalWaPhone}
                onChange={(e) => setNormalWaPhone(e.target.value)}
                className="w-56 rounded-lg border border-[#ddd] px-3 py-2"
              />
              <Button
                type="button"
                disabled={!qrConnected}
                onClick={() => void handleSendNormalWa()}
                className="bg-[#25D366] text-white hover:bg-[#1ebe5d] disabled:opacity-50"
              >
                Send Real WhatsApp Test
              </Button>
              <a
                href={`https://wa.me/${normalWaPhone.replace(/[^0-9]/g, "")}?text=${encodeURIComponent(
                  "Hello from CareBridge AI! Please reply to complete your post-discharge check-in."
                )}`}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center rounded-lg border border-[#ddd] px-3 py-2 font-medium text-[#222] hover:bg-[#f5f5f5]"
              >
                Open wa.me Chat
              </a>
            </div>
            {normalWaMsg && (
              <div className="rounded-lg border border-[#ddd] bg-[#fafafa] px-3 py-2 font-medium text-[#222]">
                {normalWaMsg}
              </div>
            )}
            {qrError && !qrConnected && (
              <p className="text-[11px] text-[#777]">Gateway note: {qrError}</p>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
