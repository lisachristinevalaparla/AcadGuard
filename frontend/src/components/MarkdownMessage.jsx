import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Check, Copy } from "lucide-react";
import CitationBadge from "./CitationBadge";

const CITATION_TOKEN_RE = /(\[[A-Za-z0-9_]+\])/g;

function CodeBlock({ className, children }) {
  const [copied, setCopied] = useState(false);
  const match = /language-(\w+)/.exec(className || "");
  const lang = match ? match[1] : "text";
  const codeText = String(children).replace(/\n$/, "");

  const handleCopy = () => {
    navigator.clipboard?.writeText(codeText).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="my-2 overflow-hidden rounded-lg border border-slate-700 bg-slate-900">
      <div className="flex items-center justify-between border-b border-slate-700 bg-slate-800 px-3 py-1 text-[11px] text-slate-300">
        <span className="font-mono uppercase">{lang}</span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-slate-200 hover:bg-slate-700"
        >
          {copied ? (
            <>
              <Check className="h-3 w-3 text-emerald-400" />
              Copied
            </>
          ) : (
            <>
              <Copy className="h-3 w-3" />
              Copy
            </>
          )}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-xs text-slate-100">
        <code>{codeText}</code>
      </pre>
    </div>
  );
}

function renderWithCitations(children, citationMap) {
  return React.Children.map(children, (child) => {
    if (typeof child !== "string") return child;
    const parts = child.split(CITATION_TOKEN_RE);
    if (parts.length === 1) return child;
    return parts.map((part, idx) => {
      if (part.startsWith("[") && part.endsWith("]")) {
        const key = part.slice(1, -1);
        const match = citationMap.get(key);
        if (match) {
          return (
            <span key={`${key}_${idx}`} className="mx-0.5 inline-block align-middle">
              <CitationBadge citation={match} />
            </span>
          );
        }
      }
      return part;
    });
  });
}

export default function MarkdownMessage({ content, citations = [] }) {
  if (!content) return null;

  const citationMap = new Map();
  for (const c of citations || []) {
    if (c?.section) citationMap.set(c.section, c);
  }

  return (
    <div className="space-y-2.5 text-sm leading-relaxed text-ink-primary">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="mt-3 text-base font-bold text-ink-primary">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="mt-2.5 text-sm font-bold text-ink-primary">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="mt-2 text-sm font-semibold text-primary-700">
              {children}
            </h3>
          ),
          p: ({ children }) => (
            <p className="leading-relaxed">
              {renderWithCitations(children, citationMap)}
            </p>
          ),
          ul: ({ children }) => (
            <ul className="list-disc space-y-1.5 pl-5">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal space-y-1.5 pl-5">{children}</ol>
          ),
          li: ({ children }) => (
            <li className="leading-relaxed">
              {renderWithCitations(children, citationMap)}
            </li>
          ),
          strong: ({ children }) => (
            <strong className="font-semibold text-ink-primary">{children}</strong>
          ),
          table: ({ children }) => (
            <div className="my-2 overflow-x-auto rounded-lg border border-surface-border">
              <table className="w-full text-left text-xs">{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="bg-surface-subtle text-ink-secondary">
              {children}
            </thead>
          ),
          th: ({ children }) => (
            <th className="border-b border-surface-border px-3 py-2 font-semibold">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border-b border-surface-border px-3 py-2">
              {children}
            </td>
          ),
          code: ({ inline, className, children }) =>
            inline ? (
              <code className="rounded bg-surface-subtle px-1.5 py-0.5 font-mono text-xs text-primary-700">
                {children}
              </code>
            ) : (
              <CodeBlock className={className}>{children}</CodeBlock>
            ),
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-primary-500 pl-3 italic text-ink-secondary">
              {children}
            </blockquote>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
