/**
 * AnalyticsPage.jsx
 *
 * What it does:
 *   HOD & Admin analytics dashboard displaying summary cards, queries per
 *   regulation, clarification rate, Gate 2 blocked counts, and a filterable
 *   staff query log table from /api/staff/analytics and /api/staff/query-log.
 */
import { useEffect, useState } from "react";
import { Activity, BarChart3, Filter } from "lucide-react";
import { api } from "../api/client";

export default function AnalyticsPage() {
  const [summary, setSummary] = useState(null);
  const [logs, setLogs] = useState([]);
  const [regFilter, setRegFilter] = useState("");
  const [limitFilter, setLimitFilter] = useState(50);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadAnalytics = async (reg, limit) => {
    setLoading(true);
    setError("");
    try {
      const [s, l] = await Promise.all([
        api.staffAnalytics(),
        api.staffQueryLog({ limit, regulation: reg || null }),
      ]);
      setSummary(s);
      setLogs(l);
    } catch (err) {
      setError(err.message || "Failed to load HOD analytics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAnalytics(regFilter, limitFilter);
  }, [regFilter, limitFilter]);

  if (error) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-8">
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      </main>
    );
  }

  if (loading && !summary) {
    return (
      <main className="mx-auto max-w-6xl px-4 py-8 text-sm text-ink-muted">
        Loading HOD analytics...
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-4 py-6">
      <div>
        <h1 className="text-2xl font-bold text-ink-primary">
          HOD Analytics & Audit Trail
        </h1>
        <p className="text-xs text-ink-secondary">
          System-wide cohort isolation, Clarification Gate rates, Gate 2
          pruning counts, and staff query audit log.
        </p>
      </div>

      {summary && (
        <>
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-surface-border bg-surface-card p-4">
              <p className="text-xs text-ink-muted">Total Queries (Staff + Student)</p>
              <p className="mt-1 text-2xl font-bold text-ink-primary">
                {(summary.total_staff_queries || 0) +
                  (summary.total_audited_responses || 0)}
              </p>
            </div>
            <div className="rounded-xl border border-surface-border bg-surface-card p-4">
              <p className="text-xs text-ink-muted">Clarification Rate</p>
              <p className="mt-1 text-2xl font-bold text-primary-700">
                {summary.clarification_rate ?? 0}%
              </p>
            </div>
            <div className="rounded-xl border border-surface-border bg-surface-card p-4">
              <p className="text-xs text-ink-muted">Clauses Blocked by Gate 2</p>
              <p className="mt-1 text-2xl font-bold text-amber-600">
                {summary.clauses_blocked_by_gate2 ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-surface-border bg-surface-card p-4">
              <p className="text-xs text-ink-muted">Mean Latency</p>
              <p className="mt-1 text-2xl font-bold text-accent-700">
                {summary.mean_latency_ms ?? 0} ms
              </p>
            </div>
          </section>

          <section className="grid gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-surface-border bg-surface-card p-5">
              <div className="flex items-center gap-2 text-primary-700">
                <BarChart3 className="h-4 w-4" />
                <h2 className="text-sm font-bold text-ink-primary">
                  Queries per Regulation
                </h2>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {Object.entries(summary.queries_per_regulation || {}).length === 0 ? (
                  <span className="text-xs text-ink-muted">No queries yet.</span>
                ) : (
                  Object.entries(summary.queries_per_regulation || {}).map(
                    ([reg, cnt]) => (
                      <span
                        key={reg}
                        className="rounded-lg bg-surface-subtle px-3 py-1.5 text-xs font-semibold text-ink-primary"
                      >
                        {reg}: {cnt}
                      </span>
                    )
                  )
                )}
              </div>
            </div>

            <div className="rounded-xl border border-surface-border bg-surface-card p-5">
              <h2 className="text-sm font-bold text-ink-primary">
                Staff Queries by Scope
              </h2>
              <div className="mt-3 flex flex-wrap gap-2">
                {Object.entries(summary.totals_by_scope || {}).length === 0 ? (
                  <span className="text-xs text-ink-muted">
                    No staff queries recorded yet.
                  </span>
                ) : (
                  Object.entries(summary.totals_by_scope || {}).map(
                    ([sc, cnt]) => (
                      <span
                        key={sc}
                        className="rounded-lg bg-primary-50 px-3 py-1.5 text-xs font-semibold text-primary-700"
                      >
                        {sc}: {cnt}
                      </span>
                    )
                  )
                )}
              </div>
            </div>
          </section>
        </>
      )}

      {/* Query Log Table with Filters */}
      <section className="rounded-xl border border-surface-border bg-surface-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-primary-700">
            <Activity className="h-4 w-4" />
            <h2 className="text-sm font-bold text-ink-primary">
              Staff Query Audit Log ({logs.length})
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Filter className="h-3.5 w-3.5 text-ink-muted" />
            <select
              value={regFilter}
              onChange={(e) => setRegFilter(e.target.value)}
              className="rounded-lg border border-surface-border bg-white px-2.5 py-1.5"
            >
              <option value="">All Regulations</option>
              <option value="R19">R19</option>
              <option value="R20">R20</option>
              <option value="R23">R23</option>
              <option value="R26">R26</option>
            </select>
            <select
              value={limitFilter}
              onChange={(e) => setLimitFilter(Number(e.target.value))}
              className="rounded-lg border border-surface-border bg-white px-2.5 py-1.5"
            >
              <option value={20}>Last 20</option>
              <option value={50}>Last 50</option>
              <option value={100}>Last 100</option>
            </select>
          </div>
        </div>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-surface-border text-ink-muted">
                <th className="py-2 pr-3">Staff</th>
                <th className="py-2 pr-3">Scope</th>
                <th className="py-2 pr-3">Regulations</th>
                <th className="py-2 pr-3">Question</th>
                <th className="py-2 pr-3">Blocked</th>
                <th className="py-2">Latency</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-border">
              {logs.map((row) => (
                <tr key={row.id}>
                  <td className="py-2 pr-3 font-mono font-semibold">
                    {row.actor}
                  </td>
                  <td className="py-2 pr-3 capitalize">{row.scope}</td>
                  <td className="py-2 pr-3 font-semibold text-primary-700">
                    {row.regulations?.join(", ") || "—"}
                  </td>
                  <td className="py-2 pr-3 text-ink-secondary">
                    {row.question}
                  </td>
                  <td className="py-2 pr-3">{row.blocked_count}</td>
                  <td className="py-2 text-ink-muted">{row.latency_ms} ms</td>
                </tr>
              ))}
              {logs.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-ink-muted">
                    No matching staff query logs found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  );
}
