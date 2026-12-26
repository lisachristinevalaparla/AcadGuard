import { useState } from "react";
import { FileText, BookmarkCheck, X } from "lucide-react";

export default function CitationBadge({ citation }) {
  const [open, setOpen] = useState(false);
  if (!citation) return null;

  const isCircular = citation.doc_type === "circular";

  return (
    <div className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold transition ${
          isCircular
            ? "border-accent-500/40 bg-accent-50 text-accent-700 hover:bg-accent-100"
            : "border-primary-500/30 bg-primary-50 text-primary-700 hover:bg-primary-100"
        }`}
      >
        {isCircular ? (
          <BookmarkCheck className="h-3.5 w-3.5" />
        ) : (
          <FileText className="h-3.5 w-3.5" />
        )}
        <span>{citation.display_label || `${citation.section} · p.${citation.page}`}</span>
      </button>

      {open && (
        <div className="absolute left-0 top-full z-20 mt-2 w-80 rounded-xl border border-surface-border bg-surface-card p-3.5 text-xs shadow-lg">
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="font-bold text-ink-primary">
                {citation.display_label || `${citation.section} (${citation.regulation})`}
              </p>
              <p className="text-[11px] text-ink-muted">
                {citation.doc} • Page {citation.page} • Match{" "}
                {((citation.score || 0) * 100).toFixed(0)}%
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded p-0.5 text-ink-muted hover:bg-surface-subtle"
              aria-label="Close citation details"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          {citation.title && (
            <p className="mt-1.5 font-medium text-ink-secondary">
              {citation.title}
            </p>
          )}
          <p className="mt-1.5 rounded-lg bg-surface-subtle p-2 leading-relaxed text-ink-secondary">
            {citation.snippet}
          </p>
        </div>
      )}
    </div>
  );
}
