/**
 * StudentLookup.jsx
 *
 * What it does:
 *   Staff-only Regd. No. lookup widget calling GET /api/staff/student-lookup,
 *   displaying regulation, entry type, admission year, explanation, and an
 *   "Ask as this student" button.
 */
import { useState } from "react";
import { Search } from "lucide-react";
import { api } from "../api/client";

export default function StudentLookup({ onAskAsStudent }) {
  const [regdNo, setRegdNo] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleLookup = async (e) => {
    e.preventDefault();
    if (!regdNo.trim()) return;
    setError("");
    setLoading(true);
    try {
      const res = await api.staffStudentLookup(regdNo.trim());
      setResult(res);
    } catch (err) {
      setError(err.message || "Lookup failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="rounded-xl border border-surface-border bg-surface-card p-4 shadow-sm">
      <h2 className="text-xs font-bold uppercase tracking-wider text-ink-muted">
        Student Cohort Lookup
      </h2>
      <form onSubmit={handleLookup} className="mt-2 flex gap-2">
        <input
          type="text"
          value={regdNo}
          onChange={(e) => setRegdNo(e.target.value.toUpperCase())}
          placeholder="e.g. 24FE5A4210"
          className="flex-1 rounded-lg border border-surface-border px-3 py-1.5 font-mono text-xs uppercase focus:border-primary-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center gap-1 rounded-lg bg-primary-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-primary-700"
        >
          <Search className="h-3.5 w-3.5" />
          Lookup
        </button>
      </form>

      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}

      {result && (
        <div className="mt-3 space-y-1.5 rounded-lg bg-surface-subtle p-3 text-xs">
          {result.valid ? (
            <>
              <div className="flex flex-wrap gap-1.5">
                <span className="rounded bg-primary-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                  {result.regulation}
                </span>
                <span className="rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase text-ink-primary">
                  {result.entry_type}
                </span>
                <span className="rounded bg-white px-1.5 py-0.5 text-[10px] text-ink-secondary">
                  Admitted {result.admission_year}
                </span>
              </div>
              <p className="text-ink-secondary">{result.explanation}</p>
              {onAskAsStudent && (
                <button
                  type="button"
                  onClick={() => onAskAsStudent(result)}
                  className="mt-1 rounded-md bg-accent-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-accent-700"
                >
                  Ask as this student
                </button>
              )}
            </>
          ) : (
            <p className="text-amber-800">{result.explanation}</p>
          )}
        </div>
      )}
    </div>
  );
}
