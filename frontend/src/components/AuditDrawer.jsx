import { useState } from "react";
import { ChevronDown, ChevronUp, GitBranch, Lock, Cpu, AlertCircle } from "lucide-react";

export default function AuditDrawer({ auditLog }) {
  const [open, setOpen] = useState(false);
  if (!auditLog) return null;

  const gate1 = auditLog.gate1 || {};
  if (gate1.status === "NOT_UPLOADED" || gate1.status === "SMALL_TALK") {
    return null;
  }
  if (gate1.status === "GENERAL_MENTOR") {
    return (
      <p className="mt-2.5 text-[11px] font-medium text-ink-muted">
        General guidance, not from your regulations
      </p>
    );
  }

  const gate2 = auditLog.gate2 || {};
  const blocked = gate2.blocked_clauses || [];
  const injected = gate2.injected_circulars || [];
  const reasons = gate2.reason || [];

  return (
    <div className="mt-3 rounded-lg border border-surface-border bg-surface-card">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="flex w-full items-center justify-between px-3 py-2 text-left text-xs font-semibold text-ink-secondary hover:bg-surface-subtle"
      >
        <span className="flex flex-wrap items-center gap-2">
          <GitBranch className="h-3.5 w-3.5 text-primary-600" />
          <span>Two-Gate Audit Log</span>
          <span className="rounded bg-primary-50 px-1.5 py-0.5 text-[10px] text-primary-700">
            Gate 1: {gate1.status || "LOCKED"}
          </span>
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] ${
              blocked.length > 0
                ? "bg-amber-100 text-amber-800"
                : "bg-slate-100 text-slate-700"
            }`}
          >
            Gate 2: {gate2.status || "NO_SUPERSESSIONS"}
          </span>
        </span>
        <span className="flex items-center gap-2 text-[11px] text-ink-muted">
          <span>{auditLog.latency_ms ?? 0} ms</span>
          {open ? (
            <ChevronUp className="h-4 w-4" />
          ) : (
            <ChevronDown className="h-4 w-4" />
          )}
        </span>
      </button>

      {open && (
        <div className="space-y-2.5 border-t border-surface-border px-3 py-3 text-xs text-ink-secondary">
          <div className="flex items-start gap-2">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary-600" />
            <div>
              <p>
                <strong>Gate 1 Lock:</strong>{" "}
                {gate1.regulation || "None"} • Chunks Retrieved:{" "}
                <strong>{gate1.chunks_retrieved ?? 0}</strong>
              </p>
              {gate1.filter && (
                <p className="mt-0.5 font-mono text-[11px] text-ink-muted">
                  Filter: {JSON.stringify(gate1.filter)}
                </p>
              )}
            </div>
          </div>

          <div className="flex items-start gap-2">
            <GitBranch className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent-600" />
            <div className="space-y-1">
              <p>
                <strong>Gate 2 Supersession Pruning:</strong>{" "}
                {blocked.length > 0 ? (
                  <>
                    Blocked{" "}
                    <span className="font-mono text-red-700">
                      [{blocked.join(", ")}]
                    </span>
                    {injected.length > 0 && (
                      <>
                        {" "}
                        • Injected{" "}
                        <span className="font-mono text-accent-700">
                          [{injected.join(", ")}]
                        </span>
                      </>
                    )}
                  </>
                ) : (
                  "No superseded clauses in retrieved context."
                )}
              </p>
              {reasons.map((r, idx) => (
                <p key={idx} className="text-[11px] text-ink-muted">
                  • {r}
                </p>
              ))}
            </div>
          </div>

          {auditLog.reranker_model && auditLog.reranker_model !== "none" && (
            <div className="rounded bg-surface-subtle px-2 py-1.5 text-[11px]">
              <p>
                <strong>Reranker:</strong> {auditLog.reranker_model} (
                {auditLog.latency_breakdown_ms?.rerank ?? 0} ms)
              </p>
              {Array.isArray(auditLog.reranked_order) &&
                auditLog.reranked_order.length > 0 && (
                  <p className="mt-0.5 font-mono text-[10px] text-ink-muted">
                    Order:{" "}
                    {auditLog.reranked_order
                      .map((r) => `${r.section_id}(${r.rerank_score})`)
                      .join(" -> ")}
                  </p>
                )}
            </div>
          )}

          <div className="flex items-center gap-2">
            <Cpu className="h-3.5 w-3.5 text-ink-muted" />
            <span>
              <strong>Generator:</strong> {auditLog.llm_backend}
            </span>
          </div>

          {auditLog.ollama_error && (
            <div className="flex items-start gap-1.5 rounded bg-amber-50 p-2 text-[11px] text-amber-800">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{auditLog.ollama_error}</span>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
