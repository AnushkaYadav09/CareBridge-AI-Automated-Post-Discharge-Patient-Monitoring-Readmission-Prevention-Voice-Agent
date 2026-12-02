"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ProtocolItem, warmupBackend } from "@/lib/api";
import { useDoctor } from "@/lib/doctor-context";

type AuthMode = "staff" | "customer" | "register";

function initialsFor(name: string): string {
  const parts = name.trim().split(/\s+/);
  return (
    parts
      .slice(0, 2)
      .map((p) => p[0]?.toUpperCase() || "")
      .join("") || "CB"
  );
}

export default function LoginPage() {
  const { setDoctor } = useDoctor();
  const router = useRouter();
  const [mode, setMode] = useState<AuthMode>("staff");

  // Staff login state
  const [email, setEmail] = useState("nisha.nurse@carebridge.ai");
  const [password, setPassword] = useState("nurse123");

  // Customer login state
  const [custIdentifier, setCustIdentifier] = useState("kavita@carebridge.ai");
  const [custPassword, setCustPassword] = useState("patient123");
  const [custAuthMethod, setCustAuthMethod] = useState<"password" | "otp" | "reset">("password");
  const [custOtp, setCustOtp] = useState("");
  const [custNewPassword, setCustNewPassword] = useState("");
  const [otpSentInfo, setOtpSentInfo] = useState<string | null>(null);

  // New customer registration state
  const [regName, setRegName] = useState("");
  const [regPhone, setRegPhone] = useState("+91");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regAge, setRegAge] = useState("45");
  const [regGender, setRegGender] = useState("female");
  const [regCondition, setRegCondition] = useState("proto-chf");
  const [regLanguage, setRegLanguage] = useState("en");
  const [regChannel, setRegChannel] = useState("whatsapp");
  const [regCallTime, setRegCallTime] = useState("09:00");
  const [regDiagnosis, setRegDiagnosis] = useState("");
  const [regConsent, setRegConsent] = useState(true);
  const [protocols, setProtocols] = useState<ProtocolItem[]>([]);

  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    warmupBackend();
    api.getProtocols().then(setProtocols).catch(() => {});
  }, []);

  const doStaffLogin = async (loginEmail: string, loginPass: string) => {
    setError(null);
    setBusy(true);
    try {
      const res = await api.login(loginEmail, loginPass);
      setDoctor({
        id: res.user.id,
        name: res.user.name || res.user.email,
        email: res.user.email,
        role: res.user.role,
        specialty: res.user.role === "admin" ? "Hospital Admin" : "Triage Nurse",
        initials: initialsFor(res.user.name || res.user.email),
        token: res.access_token,
      });
      router.push(res.user.role === "admin" ? "/admin" : "/alerts");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  const doCustomerLogin = async (identifier: string, pw: string) => {
    setError(null);
    setBusy(true);
    try {
      const res = await api.customerLogin(identifier, pw);
      setDoctor({
        id: res.user.id,
        patient_id: res.user.patient_id,
        name: res.user.name,
        email: res.user.email || undefined,
        phone: res.user.phone,
        role: "patient",
        specialty: "Patient Portal",
        initials: initialsFor(res.user.name),
        token: res.access_token,
      });
      router.push("/portal");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Customer login failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRequestOtp = async () => {
    setError(null);
    setOtpSentInfo(null);
    setBusy(true);
    try {
      const res = await api.requestCustomerOtp(custIdentifier);
      if (res.delivery === "whatsapp") {
        setOtpSentInfo(`OTP sent via WhatsApp to ${res.masked_phone}.`);
      } else {
        setOtpSentInfo(
          `Demo OTP for ${res.masked_phone}: ${res.demo_otp || "sent"} (connect WhatsApp QR in Settings for live delivery).`
        );
        if (res.demo_otp) setCustOtp(res.demo_otp);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send OTP");
    } finally {
      setBusy(false);
    }
  };

  const handleOtpLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await api.loginCustomerOtp(custIdentifier, custOtp);
      setDoctor({
        id: res.user.id,
        patient_id: res.user.patient_id,
        name: res.user.name,
        email: res.user.email || undefined,
        phone: res.user.phone,
        role: "patient",
        specialty: "Patient Portal",
        initials: initialsFor(res.user.name),
        token: res.access_token,
      });
      router.push("/portal");
    } catch (err) {
      setError(err instanceof Error ? err.message : "OTP verification failed");
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = await api.resetCustomerPassword(custIdentifier, custOtp, custNewPassword);
      setOtpSentInfo(res.message);
      setCustPassword(custNewPassword);
      setCustAuthMethod("password");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Password reset failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!regConsent) {
      setError("Please tick consent so CareBridge can send your check-ins.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.customerRegister({
        name: regName.trim(),
        phone: regPhone.trim(),
        email: regEmail.trim() || undefined,
        password: regPassword,
        age: regAge ? Number(regAge) : undefined,
        gender: regGender,
        language: regLanguage,
        channel: regChannel,
        consent_given: regConsent,
        condition_id: regCondition,
        preferred_call_time: regCallTime,
        diagnosis: regDiagnosis.trim() || undefined,
      });
      setDoctor({
        id: res.user.id,
        patient_id: res.user.patient_id,
        name: res.user.name,
        email: res.user.email || undefined,
        phone: res.user.phone,
        role: "patient",
        specialty: "Patient Portal",
        initials: initialsFor(res.user.name),
        token: res.access_token,
      });
      router.push("/portal");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#f8f9fa] px-4 py-8">
      <div className="w-full max-w-lg rounded-2xl border border-[#e8e8e8] bg-white p-7 shadow-sm">
        <div className="mb-5 flex flex-col items-center gap-2 text-center">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#2d6a2e] shadow">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2">
              <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
            </svg>
          </div>
          <h1 className="text-2xl font-bold text-[#1a1a1a]">CareBridge AI</h1>
          <p className="text-xs text-[#666]">
            Hospital Staff Triage Console &amp; Patient Recovery Portal
          </p>
        </div>

        {/* Mode selector tabs */}
        <div className="mb-6 grid grid-cols-3 gap-1.5 rounded-xl border border-[#e5e7eb] bg-[#f8f9fa] p-1 text-xs font-semibold">
          <button
            type="button"
            onClick={() => {
              setMode("staff");
              setError(null);
            }}
            className={`cursor-pointer rounded-lg py-2 transition ${
              mode === "staff"
                ? "bg-[#2d6a2e] text-white shadow-sm"
                : "text-[#555] hover:bg-white"
            }`}
          >
            Hospital Staff
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("customer");
              setError(null);
            }}
            className={`cursor-pointer rounded-lg py-2 transition ${
              mode === "customer"
                ? "bg-[#2d6a2e] text-white shadow-sm"
                : "text-[#555] hover:bg-white"
            }`}
          >
            Customer Login
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`cursor-pointer rounded-lg py-2 transition ${
              mode === "register"
                ? "bg-[#2d6a2e] text-white shadow-sm"
                : "text-[#555] hover:bg-white"
            }`}
          >
            New Customer
          </button>
        </div>

        {mode === "staff" && (
          <>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void doStaffLogin(email, password);
              }}
              className="space-y-4"
            >
              <div>
                <label htmlFor="staff-email" className="mb-1 block text-xs font-semibold text-[#444]">
                  Staff Email (Nurse / Doctor / Admin)
                </label>
                <input
                  id="staff-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm outline-none focus:border-[#2d6a2e] focus:ring-2 focus:ring-[#2d6a2e]/20"
                />
              </div>
              <div>
                <label htmlFor="staff-pass" className="mb-1 block text-xs font-semibold text-[#444]">
                  Password
                </label>
                <input
                  id="staff-pass"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm outline-none focus:border-[#2d6a2e] focus:ring-2 focus:ring-[#2d6a2e]/20"
                />
              </div>

              {error && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="w-full cursor-pointer rounded-lg bg-[#2d6a2e] py-2.5 text-sm font-semibold text-white transition hover:bg-[#245625] disabled:opacity-60"
              >
                {busy ? "Signing in..." : "Sign In as Hospital Staff"}
              </button>
            </form>

            <div className="mt-5 border-t border-[#eee] pt-4">
              <p className="mb-2.5 text-center text-xs font-medium text-[#777]">
                Quick Demo Staff Sign-In
              </p>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void doStaffLogin("nisha.nurse@carebridge.ai", "nurse123")}
                  className="cursor-pointer rounded-lg border border-[#e0e0e0] bg-[#fafafa] px-3 py-2 text-xs font-medium text-[#222] hover:border-[#2d6a2e] hover:bg-white"
                >
                  Triage Nurse (Nisha)
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void doStaffLogin("admin@carebridge.ai", "admin123")}
                  className="cursor-pointer rounded-lg border border-[#e0e0e0] bg-[#fafafa] px-3 py-2 text-xs font-medium text-[#222] hover:border-[#2d6a2e] hover:bg-white"
                >
                  Hospital Admin
                </button>
              </div>
            </div>
          </>
        )}

        {mode === "customer" && (
          <>
            <div className="mb-4 flex gap-2 text-xs">
              {(
                [
                  { id: "password", label: "Password" },
                  { id: "otp", label: "WhatsApp OTP" },
                  { id: "reset", label: "Forgot Password" },
                ] as const
              ).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    setCustAuthMethod(t.id);
                    setError(null);
                    setOtpSentInfo(null);
                  }}
                  className={`flex-1 cursor-pointer rounded-lg border py-1.5 font-medium ${
                    custAuthMethod === t.id
                      ? "border-[#2d6a2e] bg-green-50 text-[#2d6a2e]"
                      : "border-[#e5e7eb] text-[#666]"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {custAuthMethod === "password" && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void doCustomerLogin(custIdentifier, custPassword);
                }}
                className="space-y-4"
              >
                <div>
                  <label htmlFor="cust-id" className="mb-1 block text-xs font-semibold text-[#444]">
                    Phone Number or Email
                  </label>
                  <input
                    id="cust-id"
                    required
                    placeholder="+919811122233 or kavita@carebridge.ai"
                    value={custIdentifier}
                    onChange={(e) => setCustIdentifier(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm outline-none focus:border-[#2d6a2e] focus:ring-2 focus:ring-[#2d6a2e]/20"
                  />
                </div>
                <div>
                  <label htmlFor="cust-pass" className="mb-1 block text-xs font-semibold text-[#444]">
                    Password
                  </label>
                  <input
                    id="cust-pass"
                    type="password"
                    required
                    value={custPassword}
                    onChange={(e) => setCustPassword(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm outline-none focus:border-[#2d6a2e] focus:ring-2 focus:ring-[#2d6a2e]/20"
                  />
                </div>

                {otpSentInfo && (
                  <div className="rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs text-green-800">
                    {otpSentInfo}
                  </div>
                )}
                {error && (
                  <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy}
                  className="w-full cursor-pointer rounded-lg bg-[#2d6a2e] py-2.5 text-sm font-semibold text-white transition hover:bg-[#245625] disabled:opacity-60"
                >
                  {busy ? "Signing in..." : "Sign In to My Health Portal"}
                </button>
              </form>
            )}

            {custAuthMethod !== "password" && (
              <form
                onSubmit={custAuthMethod === "otp" ? handleOtpLogin : handleResetPassword}
                className="space-y-3"
              >
                <div>
                  <label className="mb-1 block text-xs font-semibold text-[#444]">
                    Phone Number or Email
                  </label>
                  <div className="flex gap-2">
                    <input
                      required
                      placeholder="+919811122233 or kavita@carebridge.ai"
                      value={custIdentifier}
                      onChange={(e) => setCustIdentifier(e.target.value)}
                      className="flex-1 rounded-lg border border-[#ddd] px-3 py-2 text-sm"
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRequestOtp()}
                      className="cursor-pointer rounded-lg border border-[#2d6a2e] px-3 py-2 text-xs font-semibold text-[#2d6a2e] hover:bg-green-50"
                    >
                      Send OTP
                    </button>
                  </div>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-semibold text-[#444]">6-Digit OTP</label>
                  <input
                    required
                    placeholder="Enter 6-digit OTP"
                    value={custOtp}
                    onChange={(e) => setCustOtp(e.target.value)}
                    className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
                  />
                </div>
                {custAuthMethod === "reset" && (
                  <div>
                    <label className="mb-1 block text-xs font-semibold text-[#444]">New Password</label>
                    <input
                      required
                      type="password"
                      minLength={4}
                      placeholder="Min 4 characters"
                      value={custNewPassword}
                      onChange={(e) => setCustNewPassword(e.target.value)}
                      className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
                    />
                  </div>
                )}

                {otpSentInfo && (
                  <div className="rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs text-green-800">
                    {otpSentInfo}
                  </div>
                )}
                {error && (
                  <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                    {error}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy}
                  className="w-full cursor-pointer rounded-lg bg-[#2d6a2e] py-2.5 text-sm font-semibold text-white transition hover:bg-[#245625] disabled:opacity-60"
                >
                  {busy
                    ? "Verifying..."
                    : custAuthMethod === "otp"
                      ? "Verify OTP & Sign In"
                      : "Reset Password"}
                </button>
              </form>
            )}

            <div className="mt-5 border-t border-[#eee] pt-4">
              <p className="mb-2.5 text-center text-xs font-medium text-[#777]">
                Quick Demo Customer Sign-In
              </p>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void doCustomerLogin("kavita@carebridge.ai", "patient123")}
                  className="cursor-pointer rounded-lg border border-[#e0e0e0] bg-[#fafafa] px-3 py-2 text-xs font-medium text-[#222] hover:border-[#2d6a2e] hover:bg-white"
                >
                  Mrs. Kavita Verma (EN)
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void doCustomerLogin("rajesh@carebridge.ai", "patient123")}
                  className="cursor-pointer rounded-lg border border-[#e0e0e0] bg-[#fafafa] px-3 py-2 text-xs font-medium text-[#222] hover:border-[#2d6a2e] hover:bg-white"
                >
                  Mr. Rajesh Sharma (HI)
                </button>
              </div>
              <p className="mt-3 text-center text-[11px] text-[#777]">
                New to CareBridge?{" "}
                <button
                  type="button"
                  onClick={() => {
                    setMode("register");
                    setError(null);
                  }}
                  className="cursor-pointer font-semibold text-[#2d6a2e] hover:underline"
                >
                  Create a New Customer Account
                </button>
              </p>
            </div>
          </>
        )}

        {mode === "register" && (
          <form onSubmit={handleRegister} className="grid gap-3 text-xs sm:grid-cols-2">
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Full Name *</label>
              <input
                required
                placeholder="e.g. Ananya Verma"
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Phone (WhatsApp / SMS) *</label>
              <input
                required
                placeholder="+9198XXXXXXXX"
                value={regPhone}
                onChange={(e) => setRegPhone(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Email (optional)</label>
              <input
                type="email"
                placeholder="you@example.com"
                value={regEmail}
                onChange={(e) => setRegEmail(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Create Password *</label>
              <input
                required
                type="password"
                minLength={4}
                placeholder="Min 4 characters"
                value={regPassword}
                onChange={(e) => setRegPassword(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Age</label>
              <input
                type="number"
                value={regAge}
                onChange={(e) => setRegAge(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Gender</label>
              <select
                value={regGender}
                onChange={(e) => setRegGender(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2 text-sm"
              >
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Care Condition Protocol</label>
              <select
                value={regCondition}
                onChange={(e) => setRegCondition(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2 text-sm"
              >
                {protocols.length > 0 ? (
                  protocols.map((p) => (
                    <option key={p.condition_id} value={p.condition_id}>
                      {p.name}
                    </option>
                  ))
                ) : (
                  <>
                    <option value="proto-chf">Heart Failure (CHF)</option>
                    <option value="proto-copd">COPD / Respiratory</option>
                    <option value="proto-hip">Orthopedic / Post-Surgery</option>
                    <option value="proto-diabetes">Diabetes Glycemic Care</option>
                  </>
                )}
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Preferred Channel</label>
              <select
                value={regChannel}
                onChange={(e) => setRegChannel(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2 text-sm"
              >
                <option value="whatsapp">WhatsApp</option>
                <option value="voice">Voice Call</option>
                <option value="sms">SMS</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-semibold text-[#444]">Language</label>
              <select
                value={regLanguage}
                onChange={(e) => setRegLanguage(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2 text-sm"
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
                value={regCallTime}
                onChange={(e) => setRegCallTime(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="mb-1 block font-semibold text-[#444]">Diagnosis / Care Reason (optional)</label>
              <input
                placeholder="e.g. Post-discharge Knee Surgery recovery"
                value={regDiagnosis}
                onChange={(e) => setRegDiagnosis(e.target.value)}
                className="w-full rounded-lg border border-[#ddd] px-3 py-2 text-sm"
              />
            </div>

            <label className="sm:col-span-2 flex cursor-pointer items-center gap-2 rounded-lg border border-[#e5e7eb] bg-[#fafafa] px-3 py-2 text-xs text-[#333]">
              <input
                type="checkbox"
                checked={regConsent}
                onChange={(e) => setRegConsent(e.target.checked)}
                className="h-4 w-4 accent-[#2d6a2e]"
              />
              I consent to automated CareBridge follow-up check-ins &amp; clinician triage alerts.
            </label>

            {error && (
              <div className="sm:col-span-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="sm:col-span-2 w-full cursor-pointer rounded-lg bg-[#2d6a2e] py-2.5 text-sm font-semibold text-white transition hover:bg-[#245625] disabled:opacity-60"
            >
              {busy ? "Creating account..." : "Create Account & Open My Dashboard"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
