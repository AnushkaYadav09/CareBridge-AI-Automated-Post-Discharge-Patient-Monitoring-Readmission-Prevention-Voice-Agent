const DB_AGENT_URL = process.env.NEXT_PUBLIC_DB_AGENT_URL || "http://localhost:8003";
const BRAIN_AGENT_URL = process.env.NEXT_PUBLIC_BRAIN_AGENT_URL || "http://localhost:8001";
const COMM_AGENT_URL = process.env.NEXT_PUBLIC_COMM_AGENT_URL || "http://localhost:8002";
const SCHEDULER_URL = process.env.NEXT_PUBLIC_SCHEDULER_URL || "http://localhost:8004";

function getAuthHeaders(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const token = localStorage.getItem("carebridge_token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const maxAttempts = 3;
  let lastErr: unknown;

  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    try {
      const res = await fetch(url, {
        ...options,
        headers: {
          "Content-Type": "application/json",
          ...getAuthHeaders(),
          ...options?.headers,
        },
      });
      if (!res.ok) {
        if ((res.status === 502 || res.status === 503 || res.status === 504) && attempt < maxAttempts) {
          await new Promise((r) => setTimeout(r, 2500));
          continue;
        }
        let msg = `${res.status} ${res.statusText}`;
        try {
          const errBody = await res.json();
          if (errBody?.detail) msg = String(errBody.detail);
        } catch {}
        throw new Error(msg);
      }
      return res.json();
    } catch (err) {
      lastErr = err;
      const isNetworkErr = err instanceof TypeError;
      if (isNetworkErr && attempt < maxAttempts) {
        await new Promise((r) => setTimeout(r, 2500));
        continue;
      }
      if (isNetworkErr) {
        throw new Error(
          `Cannot reach backend (${url}). If hosted on Render free tier, wait ~30s for wake-up and try again.`
        );
      }
      throw err;
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error("Request failed");
}

export function warmupBackend(): void {
  fetch(`${DB_AGENT_URL}/health`, { cache: "no-store" }).catch(() => {});
}

export function getAlertsWsUrl(): string {
  return DB_AGENT_URL.replace(/^http/, "ws") + "/ws/alerts";
}

export interface PatientSummary {
  id: string;
  name: string;
  phone: string;
  status: string;
  risk_level: string | null;
  risk_score?: number;
  language?: string;
  channel?: string;
  consent_given?: boolean;
  opted_out?: boolean;
  condition_id?: string | null;
  preferred_call_time?: string;
  schedule_paused?: boolean;
  created_at: string | null;
  dob?: string | null;
  gender?: string | null;
  reason?: string | null;
  ward?: string | null;
  age?: number | null;
}

export interface SymptomRecordItem {
  id: string;
  interaction_id: string | null;
  pain_score: number | null;
  temperature_c: number | null;
  weight_kg: number | null;
  spo2: number | null;
  breathlessness: number | null;
  swelling: boolean | null;
  calf_pain: boolean | null;
  wound_status: string | null;
  med_adherence: boolean | null;
  source: string;
  created_at: string;
}

export interface TriggeredRuleItem {
  rule_id: string;
  description: string;
  points: number;
  hard?: boolean;
  emergency?: boolean;
}

export interface RiskAssessmentItem {
  id: string;
  interaction_id: string | null;
  risk_score: number;
  level: string;
  rule_points: number;
  ml_probability: number;
  triggered_rules: TriggeredRuleItem[];
  summary: string;
  created_at: string;
}

export interface FhirRecordItem {
  id: string;
  resource_type: string;
  fhir_id: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface PatientDetail {
  id: string;
  name: string;
  phone: string;
  dob: string | null;
  age?: number | null;
  gender?: string | null;
  email: string | null;
  language?: string;
  channel?: string;
  consent_given?: boolean;
  opted_out?: boolean;
  condition_id?: string | null;
  preferred_call_time?: string;
  schedule_paused?: boolean;
  status: string;
  risk_level: string | null;
  risk_score?: number;
  created_at: string | null;
  discharge_summary: {
    id: string;
    diagnosis: string;
    procedures: string | null;
    discharge_date: string | null;
    instructions: string | null;
    raw_text: string;
    created_at: string;
  } | null;
  medications: { id: string; name: string; dosage: string; frequency: string }[];
  questionnaire: {
    id: string;
    questions: { id: string; text: string; question_type: string; relevance: string }[];
    diagnosis_context: string;
    generated_at: string;
  } | null;
  interactions: {
    id: string;
    interaction_type: string;
    channel: string;
    status?: string;
    raw_transcript?: string | null;
    responses: { question_id?: string; question_text?: string; question?: string; answer: string }[] | null;
    created_at: string;
  }[];
  symptom_records?: SymptomRecordItem[];
  risk_assessments?: RiskAssessmentItem[];
  fhir_records?: FhirRecordItem[];
  alerts: {
    id: string;
    alert_type: string;
    severity: string;
    risk_score?: number;
    status?: string;
    message: string;
    triggered_rules?: TriggeredRuleItem[];
    resolution_note?: string | null;
    resolved_at?: string | null;
    acknowledged: boolean;
    created_at: string;
  }[];
  appointments: {
    id: string;
    appointment_type: string;
    scheduled_at: string | null;
    status: string;
    notes: string | null;
    created_at: string;
  }[];
  followup_jobs: {
    id: string;
    job_type: string;
    scheduled_at: string | null;
    status: string;
    executed_at: string | null;
    completed_at: string | null;
    correlation_id: string | null;
    created_at: string;
  }[];
}

export interface AlertItem {
  id: string;
  patient_id: string;
  patient_name: string | null;
  condition_id?: string | null;
  alert_type: string;
  severity: string;
  risk_score?: number;
  status?: string;
  message: string;
  triggered_rules?: TriggeredRuleItem[];
  resolution_note?: string | null;
  resolved_at?: string | null;
  acknowledged: boolean;
  created_at: string | null;
}

export interface AppointmentItem {
  id: string;
  patient_id: string;
  patient_name: string | null;
  appointment_type: string;
  scheduled_at: string | null;
  status: string;
  notes: string | null;
  doctor_name: string | null;
  created_at: string | null;
}

export interface FollowupJobItem {
  id: string;
  patient_id: string;
  patient_name: string | null;
  job_type: string;
  scheduled_at: string | null;
  status: string;
  executed_at: string | null;
  completed_at: string | null;
  correlation_id: string | null;
  created_at: string | null;
}

export interface TimelineEntry {
  id: string;
  event_type: string;
  patient_id: string;
  patient_name: string | null;
  summary: string;
  created_at: string | null;
  details: Record<string, unknown>;
}

export interface DischargeIntakeRequest {
  patient_name: string;
  patient_phone: string;
  patient_dob: string | null;
  patient_email: string | null;
  discharge_summary_text: string;
  existing_patient_id?: string | null;
}

export interface DischargeIntakeResponse {
  patient_id: string;
  risk_level: string;
  risk_score?: number;
  decision: string;
  generated_questions: unknown[];
  correlation_id: string;
}

export interface KpiMetrics {
  enrolled_patients: number;
  total_patients: number;
  open_alerts: number;
  total_alerts: number;
  completed_checkins: number;
  checkin_completion_rate: number;
  avg_alert_resolve_minutes: number;
}

export interface ProtocolItem {
  condition_id: string;
  name: string;
  condition: string;
  questions: { id: string; field: string; type: string; text: Record<string, string> }[];
  red_flag_rules: { id: string; description: string; points: number; hard?: boolean }[];
}

export interface StaffUserItem {
  id: string;
  email: string;
  name: string;
  role: "admin" | "nurse";
  is_active: boolean;
  created_at: string;
}

export interface AuditLogItem {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  changes: Record<string, unknown> | null;
  actor_email: string | null;
  actor_role: string | null;
  created_at: string;
}

export interface SupportTicketItem {
  id: string;
  ticket_code: string;
  reporter_id: string;
  reporter_name: string;
  reporter_email: string | null;
  reporter_role: string;
  category: string;
  priority: "low" | "medium" | "high";
  subject: string;
  description: string;
  status: "open" | "in_progress" | "resolved";
  resolution_note: string | null;
  created_at: string;
  updated_at?: string;
}

export const api = {
  login: (email: string, password: string) =>
    fetchJson<{
      access_token: string;
      token_type: string;
      user: { id: string; email: string; name: string; role: "admin" | "nurse" };
    }>(`${DB_AGENT_URL}/api/auth/login`, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  customerLogin: (identifier: string, password: string) =>
    fetchJson<{
      access_token: string;
      token_type: string;
      user: {
        id: string;
        patient_id: string;
        email: string;
        phone: string;
        name: string;
        role: "patient";
      };
    }>(`${DB_AGENT_URL}/api/customer/login`, {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),
  customerRegister: (body: {
    name: string;
    phone: string;
    email?: string;
    password: string;
    age?: number;
    gender?: string;
    language: string;
    channel: string;
    consent_given: boolean;
    condition_id: string;
    preferred_call_time: string;
    diagnosis?: string;
  }) =>
    fetchJson<{
      access_token: string;
      token_type: string;
      user: {
        id: string;
        patient_id: string;
        email: string;
        phone: string;
        name: string;
        role: "patient";
      };
    }>(`${DB_AGENT_URL}/api/customer/register`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getCustomerProfile: () => fetchJson<PatientDetail>(`${DB_AGENT_URL}/api/customer/me`),
  updateCustomerSchedule: (body: {
    preferred_call_time?: string;
    schedule_paused?: boolean;
    opted_out?: boolean;
    language?: string;
    channel?: string;
  }) =>
    fetchJson<Record<string, unknown>>(`${DB_AGENT_URL}/api/customer/schedule`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  bookCustomerAppointment: (body: {
    appointment_type: string;
    slot_id?: string;
    scheduled_at?: string;
    notes?: string;
    doctor_id?: string;
    doctor_name?: string;
  }) =>
    fetchJson<{
      id: string;
      status: string;
      appointment_type: string;
      scheduled_at: string | null;
      doctor_name: string | null;
    }>(`${DB_AGENT_URL}/api/customer/appointments`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  cancelCustomerAppointment: (appointmentId: string) =>
    fetchJson<{ id: string; status: string }>(
      `${DB_AGENT_URL}/api/customer/appointments/${appointmentId}`,
      {
        method: "PATCH",
        body: JSON.stringify({ status: "cancelled" }),
      }
    ),
  requestCustomerOtp: (identifier: string) =>
    fetchJson<{
      sent: boolean;
      delivery: "whatsapp" | "demo";
      masked_phone: string;
      expires_in_seconds: number;
      demo_otp?: string;
    }>(`${DB_AGENT_URL}/api/customer/otp/request`, {
      method: "POST",
      body: JSON.stringify({ identifier }),
    }),
  loginCustomerOtp: (identifier: string, otp: string) =>
    fetchJson<{
      access_token: string;
      token_type: string;
      user: {
        id: string;
        patient_id: string;
        email: string;
        phone: string;
        name: string;
        role: "patient";
      };
    }>(`${DB_AGENT_URL}/api/customer/otp/login`, {
      method: "POST",
      body: JSON.stringify({ identifier, otp }),
    }),
  resetCustomerPassword: (identifier: string, otp: string, new_password: string) =>
    fetchJson<{ ok: boolean; message: string }>(`${DB_AGENT_URL}/api/customer/reset-password`, {
      method: "POST",
      body: JSON.stringify({ identifier, otp, new_password }),
    }),
  createDoctor: (body: { name: string; specialty: string; generate_default_slots?: boolean }) =>
    fetchJson<{ id: string; name: string; specialty: string; slots_created: number }>(
      `${DB_AGENT_URL}/api/doctors`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  createDoctorSlot: (doctorId: string, body: { slot_start: string; slot_end?: string }) =>
    fetchJson<{ id: string; doctor_id: string; doctor_name: string; slot_start: string; slot_end: string }>(
      `${DB_AGENT_URL}/api/doctors/${doctorId}/slots`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  getSupportTickets: () => fetchJson<SupportTicketItem[]>(`${DB_AGENT_URL}/api/support-tickets`),
  createSupportTicket: (body: {
    category: string;
    priority: "low" | "medium" | "high";
    subject: string;
    description: string;
  }) =>
    fetchJson<SupportTicketItem>(`${DB_AGENT_URL}/api/support-tickets`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateSupportTicket: (
    ticketId: string,
    body: { status: "open" | "in_progress" | "resolved"; resolution_note?: string }
  ) =>
    fetchJson<{ id: string; ticket_code: string; status: string; resolution_note: string | null }>(
      `${DB_AGENT_URL}/api/support-tickets/${ticketId}`,
      { method: "PATCH", body: JSON.stringify(body) }
    ),
  getPatients: () => fetchJson<PatientSummary[]>(`${DB_AGENT_URL}/patients`),
  getPatient: (id: string) => fetchJson<PatientDetail>(`${DB_AGENT_URL}/patients/${id}`),
  getAlerts: (status?: string) =>
    fetchJson<AlertItem[]>(
      `${DB_AGENT_URL}/alerts${status ? `?status=${encodeURIComponent(status)}` : ""}`
    ),
  acknowledgeAlert: (id: string, note?: string) =>
    fetchJson<{ id: string; acknowledged: boolean; status?: string }>(
      `${DB_AGENT_URL}/alerts/${id}/acknowledge`,
      {
        method: "PATCH",
        body: JSON.stringify({ status: "acknowledged", resolution_note: note }),
      }
    ),
  updateAlertStatus: (id: string, status: "acknowledged" | "resolved", resolution_note?: string) =>
    fetchJson<{ id: string; status: string; acknowledged: boolean; resolution_note: string }>(
      `${DB_AGENT_URL}/api/alerts/${id}`,
      {
        method: "PATCH",
        body: JSON.stringify({ status, resolution_note }),
      }
    ),
  getKpis: () => fetchJson<KpiMetrics>(`${DB_AGENT_URL}/api/metrics/kpis`),
  getProtocols: () => fetchJson<ProtocolItem[]>(`${DB_AGENT_URL}/api/protocols`),
  enrollPatient: (body: {
    name: string;
    phone: string;
    age?: number;
    gender?: string;
    language: string;
    channel: string;
    consent_given: boolean;
    condition_id: string;
    preferred_call_time: string;
    diagnosis?: string;
    instructions?: string;
  }) =>
    fetchJson<{ id: string; name: string; condition_id: string }>(
      `${DB_AGENT_URL}/api/patients`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  updatePatientSchedule: (
    patientId: string,
    body: {
      preferred_call_time?: string;
      schedule_paused?: boolean;
      language?: string;
      channel?: string;
      condition_id?: string;
    }
  ) =>
    fetchJson<Record<string, unknown>>(
      `${DB_AGENT_URL}/api/patients/${patientId}/schedule`,
      { method: "PATCH", body: JSON.stringify(body) }
    ),
  getUsers: () => fetchJson<StaffUserItem[]>(`${DB_AGENT_URL}/api/users`),
  createUser: (body: { email: string; name: string; password: string; role: "admin" | "nurse" }) =>
    fetchJson<StaffUserItem>(`${DB_AGENT_URL}/api/users`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getAuditLogs: (limit = 50) =>
    fetchJson<AuditLogItem[]>(`${DB_AGENT_URL}/api/audit-logs?limit=${limit}`),
  getFhirObservations: (patientId: string) =>
    fetchJson<{ resourceType: string; total: number; entry: { resource: Record<string, unknown> }[] }>(
      `${DB_AGENT_URL}/api/fhir/Observation?patient_id=${encodeURIComponent(patientId)}`
    ),
  getAppointments: (doctorId?: string) =>
    fetchJson<AppointmentItem[]>(
      `${DB_AGENT_URL}/appointments${doctorId ? `?doctor_id=${encodeURIComponent(doctorId)}` : ""}`
    ),
  getDoctors: () =>
    fetchJson<{ id: string; name: string; specialty: string }[]>(`${DB_AGENT_URL}/doctors`),
  getAvailableSlots: (urgency = "medium", doctorId?: string, limit = 10) =>
    fetchJson<
      {
        id: string;
        doctor_id: string;
        doctor_name: string;
        slot_start: string;
        slot_end: string;
        status: string;
      }[]
    >(
      `${DB_AGENT_URL}/doctors/availability?urgency=${encodeURIComponent(urgency)}&limit=${limit}${
        doctorId ? `&doctor_id=${encodeURIComponent(doctorId)}` : ""
      }`
    ),
  createAppointment: (body: {
    patient_id: string;
    appointment_type: string;
    status?: string;
    scheduled_at?: string;
    notes?: string;
    doctor_id?: string;
    doctor_name?: string;
  }) =>
    fetchJson<{ id: string; patient_id: string; status: string; appointment_type: string }>(
      `${DB_AGENT_URL}/appointments`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  confirmAppointmentSlot: (body: { slot_id: string; appointment_id: string; patient_id: string }) =>
    fetchJson<{ appointment_id: string; status: string; scheduled_at: string; doctor_name: string }>(
      `${DB_AGENT_URL}/appointments/confirm`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  updateAppointment: (
    appointmentId: string,
    body: { status?: string; notes?: string; scheduled_at?: string; doctor_id?: string; doctor_name?: string }
  ) =>
    fetchJson<{ id: string; status: string }>(`${DB_AGENT_URL}/appointments/${appointmentId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  getFollowupJobs: (status?: string) =>
    fetchJson<FollowupJobItem[]>(
      `${DB_AGENT_URL}/followup-jobs${status ? `?status=${encodeURIComponent(status)}` : ""}`
    ),
  getTimeline: (patientId: string) =>
    fetchJson<TimelineEntry[]>(`${DB_AGENT_URL}/patients/${patientId}/timeline`),
  triggerFollowup: (patientId: string) =>
    fetchJson<{ status: string }>(`${SCHEDULER_URL}/trigger/${patientId}`, { method: "POST" }),
  scheduleDoctorFollowup: (
    patientId: string,
    body: { eastern_date: string; eastern_time: string }
  ) =>
    fetchJson<{ correlation_id: string; scheduled_at: string }>(
      `${DB_AGENT_URL}/patients/${patientId}/schedule-followup`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  ingestDischarge: (body: DischargeIntakeRequest) =>
    fetchJson<DischargeIntakeResponse>(`${BRAIN_AGENT_URL}/intake`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  startSandboxSession: (patient_id: string, channel: string, phone_override?: string) =>
    fetchJson<{
      voice_session_id: string;
      greeting: string;
      first_question: string;
      channel: string;
      language: string;
      delivery_mode?: string;
      call_sid?: string;
      wa_me_url?: string;
    }>(`${COMM_AGENT_URL}/sandbox/session/start`, {
      method: "POST",
      body: JSON.stringify({
        patient_id,
        channel,
        phone_override: phone_override?.trim() || undefined,
      }),
    }),
  getWhatsAppQrStatus: () =>
    fetchJson<{
      connected: boolean;
      phone: string | null;
      has_qr: boolean;
      qr_data_url: string | null;
      last_error: string | null;
    }>(`${COMM_AGENT_URL}/whatsapp/qr/status`),
  connectWhatsAppQr: () =>
    fetchJson<{
      connected: boolean;
      phone: string | null;
      has_qr: boolean;
      qr_data_url: string | null;
      last_error: string | null;
    }>(`${COMM_AGENT_URL}/whatsapp/qr/connect`, { method: "POST" }),
  logoutWhatsAppQr: () =>
    fetchJson<{ ok: boolean }>(`${COMM_AGENT_URL}/whatsapp/qr/logout`, { method: "POST" }),
  sendTestNormalWhatsApp: (to_phone: string, message?: string) =>
    fetchJson<{ status: string; message_id: string; to: string; from: string }>(
      `${COMM_AGENT_URL}/whatsapp/qr/send-test`,
      { method: "POST", body: JSON.stringify({ to_phone, message }) }
    ),
  getSandboxSessions: () =>
    fetchJson<
      {
        session_id: string;
        patient_id: string;
        patient_name: string;
        channel: string;
        language: string;
        delivery_mode: string;
        call_sid: string;
        completed: boolean;
        transcript: string[];
      }[]
    >(`${COMM_AGENT_URL}/sandbox/sessions`),
  replySandboxSession: (sessionId: string, message: string) =>
    fetchJson<{
      session_id: string;
      reply: string;
      completed: boolean;
      awaiting_confirmation: boolean;
      needs_clarification: boolean;
      opted_out: boolean;
      emergency_escalation: boolean;
      prompt_injection_blocked: boolean;
      transcript: string[];
    }>(`${COMM_AGENT_URL}/sandbox/session/${sessionId}/reply`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  simulateCheckin: (patient_id: string, channel: string, answers: string[]) =>
    fetchJson<{
      patient_id: string;
      completed: boolean;
      emergency_escalation: boolean;
      transcript: string[];
    }>(`${COMM_AGENT_URL}/sandbox/simulate-checkin`, {
      method: "POST",
      body: JSON.stringify({ patient_id, channel, answers }),
    }),
  ingestIotReading: (
    deviceKey: string,
    body: { patient_id: string; weight_kg?: number; temperature_c?: number; spo2?: number; pulse_bpm?: number }
  ) =>
    fetchJson<{ status: string; risk_score: number; risk_level: string }>(
      `${DB_AGENT_URL}/api/iot/readings`,
      {
        method: "POST",
        headers: { "X-Device-Key": deviceKey },
        body: JSON.stringify(body),
      }
    ),
  getServicesHealth: async (): Promise<
    { id: string; name: string; url: string; ok: boolean; detail: string }[]
  > => {
    const targets = [
      { id: "db_agent", name: "DB Agent", url: DB_AGENT_URL },
      { id: "brain_agent", name: "Brain Agent", url: BRAIN_AGENT_URL },
      { id: "comm_agent", name: "Communication Agent", url: COMM_AGENT_URL },
      { id: "scheduler", name: "Scheduler", url: SCHEDULER_URL },
    ];
    return Promise.all(
      targets.map(async (t) => {
        try {
          const res = await fetch(`${t.url}/health`, { cache: "no-store" });
          if (!res.ok) return { ...t, ok: false, detail: `HTTP ${res.status}` };
          const data = (await res.json()) as { status?: string };
          return { ...t, ok: true, detail: data?.status || "ok" };
        } catch (err) {
          return {
            ...t,
            ok: false,
            detail: err instanceof Error ? err.message : "Unreachable",
          };
        }
      })
    );
  },
};
