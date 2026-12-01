"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { api, PatientSummary } from "@/lib/api";
import { useDoctor } from "@/lib/doctor-context";
import { NotificationBell } from "./notification-bell";
import {
  NavIconAppointments,
  NavIconMessages,
  NavIconOverview,
  NavIconPatients,
  NavIconReports,
  NavIconStaff,
} from "./nav-icons";

const topNav: {
  id: string;
  label: string;
  href: string;
  Icon: typeof NavIconOverview;
  match: (path: string) => boolean;
  adminOnly?: boolean;
}[] = [
  { id: "alerts", label: "Triage Alerts", href: "/alerts", Icon: NavIconOverview, match: (p) => p.startsWith("/alerts") },
  { id: "patients", label: "Patients", href: "/", Icon: NavIconPatients, match: (p) => p === "/" || p.startsWith("/patients") },
  { id: "admin", label: "Admin Console", href: "/admin", Icon: NavIconStaff, match: (p) => p.startsWith("/admin"), adminOnly: true },
  { id: "simulator", label: "Check-in Lab", href: "/simulator", Icon: NavIconMessages, match: (p) => p.startsWith("/simulator") },
  {
    id: "appointments",
    label: "Appointments",
    href: "/appointments",
    Icon: NavIconAppointments,
    match: (p) => p.startsWith("/appointments"),
  },
  { id: "reports", label: "Timeline", href: "/timeline", Icon: NavIconReports, match: (p) => p.startsWith("/timeline") },
];

const AVATAR_COLORS: Record<string, string> = {
  "doc-001": "from-[#7c3aed] to-[#a78bfa]",
  "doc-002": "from-[#0369a1] to-[#38bdf8]",
  "doc-003": "from-[#15803d] to-[#4ade80]",
};

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { doctor, logout } = useDoctor();
  const [searchQuery, setSearchQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [patients, setPatients] = useState<PatientSummary[]>([]);
  const [waConnected, setWaConnected] = useState(false);
  const searchRef = useRef<HTMLDivElement>(null);

  // Redirect to login if no user is selected, and keep patient portal accounts inside /portal or /help
  useEffect(() => {
    if (!doctor && pathname !== "/login") {
      router.replace("/login");
      return;
    }
    if (doctor?.role === "patient" && !pathname.startsWith("/portal") && !pathname.startsWith("/help")) {
      router.replace("/portal");
    }
  }, [doctor, pathname, router]);

  useEffect(() => {
    if (!doctor || pathname === "/login" || doctor.role === "patient") return;
    api.getPatients().then(setPatients).catch(() => {});
    api.getWhatsAppQrStatus().then((q) => setWaConnected(Boolean(q.connected))).catch(() => {});
  }, [doctor, pathname]);

  useEffect(() => {
    if (!searchOpen) return;
    const onPointerDown = (e: PointerEvent) => {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [searchOpen]);

  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    return patients
      .filter(
        (p) =>
          p.name.toLowerCase().includes(q) ||
          (p.phone || "").toLowerCase().includes(q) ||
          (p.reason || "").toLowerCase().includes(q) ||
          (p.condition_id || "").toLowerCase().includes(q) ||
          (p.ward || "").toLowerCase().includes(q)
      )
      .slice(0, 6);
  }, [patients, searchQuery]);

  const handleLogout = () => {
    logout();
    router.replace("/login");
  };

  // Don't render the shell on the login page
  if (pathname === "/login") {
    return <>{children}</>;
  }

  // While redirecting (no doctor yet), render nothing
  if (!doctor) return null;

  const avatarGradient = AVATAR_COLORS[doctor.id] || "from-[#8B7355] to-[#A0926B]";

  return (
    <div className="flex min-h-screen bg-[#f8f9fa] text-[#1a1a1a] antialiased">
      <aside className="flex w-[185px] shrink-0 flex-col justify-between border-r border-[#e8e8e8] bg-white">
        <div>
          <Link href="/" className="flex items-center gap-2.5 px-5 py-[18px]">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#2d6a2e]">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2">
                <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
              </svg>
            </div>
            <span className="text-base font-bold text-[#1a1a1a]">CareBridge</span>
          </Link>

          <nav className="mt-2 px-2.5">
            {doctor.role === "patient" ? (
              <Link
                href="/portal"
                className={cn(
                  "mb-0.5 flex cursor-pointer items-center gap-3 rounded-[10px] px-4 py-[11px] text-[13.5px] transition-colors duration-150",
                  pathname.startsWith("/portal")
                    ? "bg-[#2d6a2e] font-semibold text-white"
                    : "font-normal text-[#555] hover:bg-[#f5f5f5]"
                )}
              >
                <NavIconPatients active={pathname.startsWith("/portal")} />
                <span>My Health Portal</span>
              </Link>
            ) : (
              topNav
                .filter((item) => !item.adminOnly || doctor.role === "admin")
                .map((item) => {
                  const active = item.match(pathname);
                  return (
                    <Link
                      key={item.id}
                      href={item.href}
                      className={cn(
                        "mb-0.5 flex cursor-pointer items-center gap-3 rounded-[10px] px-4 py-[11px] text-[13.5px] transition-colors duration-150",
                        active
                          ? "bg-[#2d6a2e] font-semibold text-white"
                          : "font-normal text-[#555] hover:bg-[#f5f5f5]"
                      )}
                    >
                      <item.Icon active={active} />
                      <span>{item.label}</span>
                    </Link>
                  );
                })
            )}
          </nav>
        </div>

        <div className="px-2.5 pb-5 pt-0">
          {(doctor.role === "patient"
            ? [{ label: "Help / Support", href: "/help" }]
            : [
                { label: "Settings", href: "/settings" },
                { label: "Help / Support", href: "/help" },
              ]
          ).map((item) => {
            const active = pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "mb-px flex w-full cursor-pointer items-center gap-3 rounded-[10px] px-4 py-2.5 text-left text-[13.5px] transition-colors",
                  active
                    ? "bg-[#2d6a2e] font-semibold text-white"
                    : "text-[#555] hover:bg-[#f5f5f5]"
                )}
              >
                <svg
                  width="18"
                  height="18"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke={active ? "#ffffff" : "#6b7280"}
                  strokeWidth="1.8"
                >
                  {item.href === "/settings" && (
                    <>
                      <circle cx="12" cy="12" r="3" />
                      <path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 01-2.83 2.83l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06A1.65 1.65 0 004.68 15a1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06A1.65 1.65 0 009 4.68a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z" />
                    </>
                  )}
                  {item.href === "/help" && (
                    <>
                      <circle cx="12" cy="12" r="10" />
                      <path d="M9.09 9a3 3 0 015.83 1c0 2-3 3-3 3" />
                      <line x1="12" y1="17" x2="12.01" y2="17" />
                    </>
                  )}
                </svg>
                <span>{item.label}</span>
              </Link>
            );
          })}

          {/* Logout */}
          <button
            type="button"
            onClick={handleLogout}
            className="mb-px flex w-full cursor-pointer items-center gap-3 rounded-[10px] px-4 py-2.5 text-left text-[13.5px] text-[#555] transition-colors hover:bg-[#fee2e2] hover:text-red-700"
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
              <path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4" />
              <polyline points="16 17 21 12 16 7" />
              <line x1="21" y1="12" x2="9" y2="12" />
            </svg>
            <span>Logout</span>
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[52px] shrink-0 items-center justify-between border-b border-[#e8e8e8] bg-white px-7">
          {doctor.role === "patient" ? (
            <div className="flex items-center gap-2 text-sm font-semibold text-[#2d6a2e]">
              <span className="rounded-full bg-green-50 px-3 py-1 text-xs border border-green-200">
                Patient Recovery Portal
              </span>
            </div>
          ) : (
            <div ref={searchRef} className="relative w-[360px] max-w-full">
              <svg
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#999]"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <circle cx="11" cy="11" r="8" />
                <line x1="21" y1="21" x2="16.65" y2="16.65" />
              </svg>
              <input
                type="search"
                placeholder="Search patients by name, condition, or phone..."
                value={searchQuery}
                onFocus={() => setSearchOpen(true)}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setSearchOpen(true);
                }}
                className="w-full rounded-[10px] border border-[#e0e0e0] bg-[#fafafa] py-[9px] pl-[38px] pr-3 text-[13.5px] text-[#1a1a1a] outline-none transition-shadow placeholder:text-[#888] focus:border-[#2d6a2e] focus:ring-2 focus:ring-[#2d6a2e]/20"
              />
              {searchOpen && searchQuery.trim().length > 0 && (
                <div className="absolute left-0 top-11 z-50 w-full overflow-hidden rounded-xl border border-[#e5e7eb] bg-white shadow-lg">
                  {searchResults.length === 0 ? (
                    <div className="px-4 py-3 text-xs text-[#888]">
                      No patients matching &ldquo;{searchQuery.trim()}&rdquo;
                    </div>
                  ) : (
                    <div className="divide-y divide-[#f3f4f6]">
                      {searchResults.map((p) => (
                        <Link
                          key={p.id}
                          href={`/patients/${p.id}`}
                          onClick={() => {
                            setSearchOpen(false);
                            setSearchQuery("");
                          }}
                          className="flex items-center justify-between px-4 py-2.5 text-xs hover:bg-[#f7faf7]"
                        >
                          <div>
                            <div className="font-semibold text-[#1a1a1a]">{p.name}</div>
                            <div className="text-[11px] text-[#777]">
                              {p.reason || p.condition_id || "Post-discharge"} · {p.phone}
                            </div>
                          </div>
                          <span className="rounded bg-[#f0f7f0] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#2d6a2e]">
                            {p.risk_level || "low"}
                          </span>
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
          <div className="flex items-center gap-[14px]">
            {doctor.role !== "patient" && (
              <>
                <NotificationBell />
                <Link
                  href="/simulator"
                  title={waConnected ? "Check-in Lab · Normal WhatsApp Connected" : "Check-in Lab & WhatsApp Messaging"}
                  className="relative flex h-9 w-9 items-center justify-center rounded-lg text-[#555] transition-colors hover:bg-[#f3f4f6] hover:text-[#1a1a1a]"
                  aria-label="Messages and Check-in Lab"
                >
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                    <path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z" />
                  </svg>
                  {waConnected && (
                    <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full border border-white bg-[#22c55e]" />
                  )}
                </Link>
              </>
            )}

            {/* Doctor avatar + name */}
            <div className="ml-1 flex items-center gap-2">
              <div
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br ${avatarGradient} text-xs font-bold text-white border-2 border-white shadow-sm`}
                aria-hidden
              >
                {doctor.initials}
              </div>
              <div className="flex flex-col leading-tight">
                <span className="text-sm font-medium text-[#333]">{doctor.name}</span>
                <span className="text-[11px] text-[#999]">{doctor.specialty}</span>
              </div>
            </div>
          </div>
        </header>

        <div className="flex min-h-0 flex-1 flex-col overflow-auto">{children}</div>
      </div>
    </div>
  );
}
