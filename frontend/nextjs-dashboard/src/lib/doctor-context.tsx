"use client";

import { createContext, useContext, useEffect, useState } from "react";

export interface DoctorProfile {
  id: string;
  patient_id?: string;
  name: string;
  email?: string;
  phone?: string;
  role: "admin" | "nurse" | "patient";
  specialty: string;
  initials: string;
  token?: string;
}

interface DoctorContextValue {
  doctor: DoctorProfile | null;
  setDoctor: (doctor: DoctorProfile | null) => void;
  logout: () => void;
}

const DoctorContext = createContext<DoctorContextValue>({
  doctor: null,
  setDoctor: () => {},
  logout: () => {},
});

const STORAGE_KEY = "carebridge_doctor";
const TOKEN_KEY = "carebridge_token";

export function DoctorProvider({ children }: { children: React.ReactNode }) {
  const [doctor, setDoctorState] = useState<DoctorProfile | null>(null);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored) setDoctorState(JSON.parse(stored));
    } catch {}
    setHydrated(true);
  }, []);

  const setDoctor = (d: DoctorProfile | null) => {
    setDoctorState(d);
    if (d) {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(d));
      if (d.token) localStorage.setItem(TOKEN_KEY, d.token);
    } else {
      localStorage.removeItem(STORAGE_KEY);
      localStorage.removeItem(TOKEN_KEY);
    }
  };

  const logout = () => setDoctor(null);

  if (!hydrated) return null;

  return (
    <DoctorContext.Provider value={{ doctor, setDoctor, logout }}>
      {children}
    </DoctorContext.Provider>
  );
}

export function useDoctor() {
  return useContext(DoctorContext);
}
