"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { PatientDetail, SymptomRecordItem } from "@/lib/api";

function MiniTrendChart({
  title,
  unit,
  points,
  color,
}: {
  title: string;
  unit: string;
  points: { value: number; source: string; label: string }[];
  color: string;
}) {
  if (points.length === 0) {
    return (
      <Card className="rounded-xl border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-semibold">{title}</CardTitle>
        </CardHeader>
        <CardContent className="text-xs text-[#888]">No measurements yet.</CardContent>
      </Card>
    );
  }

  const values = points.map((p) => p.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const w = 260;
  const h = 80;
  const pad = 12;

  const coords = points.map((p, idx) => {
    const x = points.length === 1 ? w / 2 : pad + (idx / (points.length - 1)) * (w - pad * 2);
    const y = h - pad - ((p.value - min) / span) * (h - pad * 2);
    return { x, y, ...p };
  });

  const polyline = coords.map((c) => `${c.x},${c.y}`).join(" ");
  const latest = points[points.length - 1];

  return (
    <Card className="rounded-xl border border-[#e8e8e8] bg-white shadow-sm">
      <CardHeader className="flex flex-row items-center justify-between pb-1">
        <CardTitle className="text-sm font-semibold">{title}</CardTitle>
        <span className="text-sm font-bold" style={{ color }}>
          {latest.value} {unit}
        </span>
      </CardHeader>
      <CardContent>
        <svg viewBox={`0 0 ${w} ${h}`} className="w-full overflow-visible">
          <polyline fill="none" stroke={color} strokeWidth="2.5" points={polyline} />
          {coords.map((c, i) => (
            <circle
              key={i}
              cx={c.x}
              cy={c.y}
              r={c.source === "iot" ? 5 : 3.5}
              fill={c.source === "iot" ? "#2563eb" : color}
              stroke="#fff"
              strokeWidth="1.5"
            >
              <title>{`${c.label}: ${c.value} ${unit} (${c.source})`}</title>
            </circle>
          ))}
        </svg>
        <div className="mt-1 flex justify-between text-[10px] text-[#888]">
          <span>Min: {min} {unit}</span>
          <span>Blue dot = ESP32 IoT</span>
          <span>Max: {max} {unit}</span>
        </div>
      </CardContent>
    </Card>
  );
}

export function PatientTrendsPanel({ patient }: { patient: PatientDetail }) {
  const records: SymptomRecordItem[] = patient.symptom_records || [];
  const assessments = patient.risk_assessments || [];
  const fhirRecords = patient.fhir_records || [];

  const weightPts = records
    .filter((r) => r.weight_kg != null)
    .map((r, i) => ({ value: Number(r.weight_kg), source: r.source, label: `Day ${i + 1}` }));
  const tempPts = records
    .filter((r) => r.temperature_c != null)
    .map((r, i) => ({ value: Number(r.temperature_c), source: r.source, label: `Day ${i + 1}` }));
  const painPts = records
    .filter((r) => r.pain_score != null)
    .map((r, i) => ({ value: Number(r.pain_score), source: r.source, label: `Day ${i + 1}` }));
  const riskPts = [...assessments]
    .reverse()
    .map((a, i) => ({ value: a.risk_score, source: "risk", label: `Check-in ${i + 1}` }));

  return (
    <div className="space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <MiniTrendChart title="Weight Trend" unit="kg" points={weightPts} color="#2d6a2e" />
        <MiniTrendChart title="Temperature Trend" unit="°C" points={tempPts} color="#d97706" />
        <MiniTrendChart title="Pain Score Trend" unit="/10" points={painPts} color="#7c3aed" />
        <MiniTrendChart title="Hybrid Risk Score Trend" unit="/100" points={riskPts} color="#dc2626" />
      </div>

      <Card className="rounded-xl border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Explainable Risk Assessments (Rules + ML Trend)</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {assessments.length === 0 ? (
            <p className="text-[#888]">No risk assessments recorded yet.</p>
          ) : (
            assessments.map((ra) => (
              <div key={ra.id} className="rounded-lg border border-[#eee] bg-[#fafafa] p-3 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline" className="font-bold">
                    Score: {ra.risk_score}/100 ({ra.level.toUpperCase()})
                  </Badge>
                  <span className="text-[#666]">
                    Rule pts: {ra.rule_points} &bull; ML trend prob: {(ra.ml_probability * 100).toFixed(1)}%
                  </span>
                </div>
                <p className="text-[#222]">{ra.summary}</p>
                {ra.triggered_rules.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {ra.triggered_rules.map((tr, i) => (
                      <span
                        key={`${tr.rule_id}-${i}`}
                        className="rounded border border-red-200 bg-red-50 px-2 py-0.5 text-[11px] text-red-800"
                      >
                        {tr.description} (+{tr.points}{tr.hard ? ", HARD" : ""})
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card className="rounded-xl border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Check-in Transcripts</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {patient.interactions.length === 0 ? (
            <p className="text-[#888]">No transcripts recorded.</p>
          ) : (
            patient.interactions.map((ix) => (
              <div key={ix.id} className="rounded-lg border border-[#eee] p-3">
                <div className="mb-1 flex items-center justify-between text-[#666]">
                  <span className="font-semibold uppercase">{ix.channel}</span>
                  <span>{ix.created_at}</span>
                </div>
                <pre className="whitespace-pre-wrap font-sans text-[#222]">
                  {ix.raw_transcript || JSON.stringify(ix.responses, null, 2)}
                </pre>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card className="rounded-xl border border-[#e8e8e8] bg-white shadow-sm">
        <CardHeader>
          <CardTitle className="text-base">Mock FHIR Chart Write-back ({fhirRecords.length})</CardTitle>
        </CardHeader>
        <CardContent className="max-h-56 space-y-2 overflow-auto text-xs">
          {fhirRecords.length === 0 ? (
            <p className="text-[#888]">No FHIR resources synced yet.</p>
          ) : (
            fhirRecords.map((f) => (
              <div key={f.id} className="rounded-lg border border-[#eee] bg-[#fafafa] p-2.5">
                <p className="font-semibold text-[#2d6a2e]">
                  {f.resource_type} / {f.fhir_id}
                </p>
                <pre className="mt-1 overflow-auto text-[11px] text-[#333]">
                  {JSON.stringify(f.payload, null, 2)}
                </pre>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
