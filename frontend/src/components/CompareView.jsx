/**
 * CompareView.jsx
 *
 * What it does:
 *   Displays a "Key Differences" panel (`comparison_note`) above side-by-side
 *   isolated regulation columns (stacking vertically on mobile), each with its
 *   color-coded header, answer, CitationBadge pills, and AuditDrawer.
 */
import { Sparkles } from "lucide-react";
import CitationBadge from "./CitationBadge";
import AuditDrawer from "./AuditDrawer";
import MarkdownMessage from "./MarkdownMessage";

const REG_HEADER_COLORS = {
  R19: "bg-reg-r19 text-white",
  R20: "bg-reg-r20 text-white",
  R23: "bg-reg-r23 text-white",
  R26: "bg-reg-r26 text-white",
};

export default function CompareView({ items, comparisonNote }) {
  if (!items || items.length === 0) return null;

  return (
    <div className="space-y-4">
      {comparisonNote && (
        <div className="rounded-xl border border-accent-500/30 bg-accent-50 p-4 text-xs text-ink-primary">
          <div className="mb-1.5 flex items-center gap-1.5 font-bold text-accent-700">
            <Sparkles className="h-4 w-4" />
            <span>Key Differences</span>
          </div>
          <MarkdownMessage content={comparisonNote} />
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        {items.map((item, idx) => {
          const headerClass =
            REG_HEADER_COLORS[item.regulation] || "bg-primary-600 text-white";
          return (
            <div
              key={`${item.regulation}_${idx}`}
              className="overflow-hidden rounded-2xl border border-surface-border bg-surface-card shadow-sm"
            >
              <div
                className={`flex items-center justify-between px-4 py-2.5 ${headerClass}`}
              >
                <span className="text-xs font-bold">
                  {item.regulation} — Isolated Pipeline
                </span>
                <span className="text-[11px] opacity-90">
                  {item.audit_log?.llm_backend}
                </span>
              </div>

              <div className="p-4">
                <MarkdownMessage
                  content={item.answer}
                  citations={item.citations}
                />

                {item.citations?.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {item.citations.map((c, cIdx) => (
                      <CitationBadge key={`${c.section}_${cIdx}`} citation={c} />
                    ))}
                  </div>
                )}

                <AuditDrawer auditLog={item.audit_log} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
