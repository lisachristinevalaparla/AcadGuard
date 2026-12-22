/**
 * ScopeSelector.jsx
 *
 * What it does:
 *   Segmented control for staff Gate 1 scopes (Single | Compare | As student)
 *   with live Regd. No. resolution via /api/staff/student-lookup and an
 *   always-visible active scope indicator.
 */
import { useEffect, useState } from "react";
import { CheckCircle2, GitCompare, Lock, UserSearch } from "lucide-react";
import { api } from "../api/client";

export default function ScopeSelector({
  availableRegs = ["R19", "R20", "R23", "R26"],
  scopeMode,
  setScopeMode,
  singleReg,
  setSingleReg,
  compareRegs,
  setCompareRegs,
  regdNo,
  setRegdNo,
  resolvedStudent,
  setResolvedStudent,
}) {
  const [lookupErr, setLookupErr] = useState("");

  useEffect(() => {
    if (scopeMode !== "as_student") return;
    const trimmed = regdNo.trim();
    if (trimmed.length < 6) {
      setResolvedStudent(null);
      setLookupErr("");
      return;
    }

    const timer = setTimeout(() => {
      api
        .staffStudentLookup(trimmed)
        .then((res) => {
          setResolvedStudent(res);
          setLookupErr(res.valid ? "" : res.explanation);
        })
        .catch((err) => {
          setResolvedStudent(null);
          setLookupErr(err.message || "Lookup failed.");
        });
    }, 250);
    return () => clearTimeout(timer);
  }, [regdNo, scopeMode, setResolvedStudent]);

  const toggleCompareReg = (reg) => {
    setCompareRegs((prev) => {
      if (prev.includes(reg)) {
        return prev.length > 2 ? prev.filter((r) => r !== reg) : prev;
      }
      return prev.length < 4 ? [...prev, reg] : prev;
    });
  };

  const activeScopeSummary =
    scopeMode === "single"
      ? `Single Regulation: ${singleReg}`
      : scopeMode === "compare"
      ? `Compare (Isolated): ${compareRegs.join(" vs ")}`
      : resolvedStudent?.valid
      ? `As Student ${resolvedStudent.regd_no} → ${resolvedStudent.regulation} (${resolvedStudent.entry_type})`
      : "As Student: enter a valid Regd. No.";

  return (
    <div className="rounded-xl border border-surface-border bg-surface-card p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-lg bg-surface-subtle p-1">
          <button
            type="button"
            onClick={() => setScopeMode("single")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
              scopeMode === "single"
                ? "bg-primary-600 text-white shadow-sm"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <Lock className="h-3.5 w-3.5" />
            Single
          </button>

          <button
            type="button"
            onClick={() => setScopeMode("compare")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
              scopeMode === "compare"
                ? "bg-primary-600 text-white shadow-sm"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <GitCompare className="h-3.5 w-3.5" />
            Compare
          </button>

          <button
            type="button"
            onClick={() => setScopeMode("as_student")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
              scopeMode === "as_student"
                ? "bg-primary-600 text-white shadow-sm"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <UserSearch className="h-3.5 w-3.5" />
            As student
          </button>
        </div>

        <span className="rounded-full bg-primary-50 px-3 py-1 text-xs font-bold text-primary-700">
          Active Scope: {activeScopeSummary}
        </span>
      </div>

      <div className="mt-3 text-xs">
        {scopeMode === "single" && (
          <div className="flex flex-wrap items-center gap-2">
            <label className="font-semibold text-ink-secondary">
              Regulation:
            </label>
            <select
              value={singleReg}
              onChange={(e) => setSingleReg(e.target.value)}
              className="rounded-lg border border-surface-border bg-white px-3 py-1.5 font-bold text-primary-700"
            >
              {availableRegs.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
        )}

        {scopeMode === "compare" && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-ink-secondary">
              Select 2–4 regulations:
            </span>
            {availableRegs.map((r) => {
              const selected = compareRegs.includes(r);
              return (
                <button
                  key={r}
                  type="button"
                  onClick={() => toggleCompareReg(r)}
                  className={`rounded-full border px-3 py-1 font-bold transition ${
                    selected
                      ? "border-primary-600 bg-primary-600 text-white"
                      : "border-surface-border bg-white text-ink-secondary hover:border-primary-500"
                  }`}
                >
                  {r}
                </button>
              );
            })}
          </div>
        )}

        {scopeMode === "as_student" && (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <label className="font-semibold text-ink-secondary">
                Student Regd. No.:
              </label>
              <input
                type="text"
                value={regdNo}
                onChange={(e) => setRegdNo(e.target.value.toUpperCase())}
                placeholder="e.g. 24FE5A4210"
                className="rounded-lg border border-surface-border px-3 py-1.5 font-mono uppercase focus:border-primary-500 focus:outline-none"
              />
            </div>

            {resolvedStudent?.valid && (
              <div className="flex items-center gap-2 rounded-lg bg-emerald-50 px-3 py-1.5 text-emerald-900">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                <span>{resolvedStudent.explanation}</span>
              </div>
            )}
            {lookupErr && <p className="text-amber-700">{lookupErr}</p>}
          </div>
        )}
      </div>
    </div>
  );
}
