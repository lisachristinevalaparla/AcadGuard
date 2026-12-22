/**
 * StaffDashboard.jsx
 *
 * What it does:
 *   Multi-regulation Two-Gate RAG workspace for `faculty`, `hod`, and `admin`
 *   roles. Combines ScopeSelector, StudentLookup, chat history, single/compare
 *   rendering, Clarification Gate handling, and a right-hand panel displaying
 *   active circulars and currently-pruned clauses for the selected regulation.
 */
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  GitBranch,
  MessageSquare,
  MessageSquarePlus,
  RotateCcw,
  Send,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import ScopeSelector from "../components/ScopeSelector";
import CompareView from "../components/CompareView";
import StudentLookup from "../components/StudentLookup";
import CitationBadge from "../components/CitationBadge";
import AuditDrawer from "../components/AuditDrawer";
import MarkdownMessage from "../components/MarkdownMessage";
import { SupersessionGraphPanel } from "../components/three/ThreePanels";

export default function StaffDashboard() {
  const { user } = useAuth();
  const [availableRegs, setAvailableRegs] = useState(["R19", "R20", "R23", "R26"]);
  const [scopeMode, setScopeMode] = useState("single");
  const [singleReg, setSingleReg] = useState("R23");
  const [compareRegs, setCompareRegs] = useState(["R23", "R26"]);
  const [regdNo, setRegdNo] = useState("");
  const [resolvedStudent, setResolvedStudent] = useState(null);

  const [sessions, setSessions] = useState([]);
  const [currentSessionId, setCurrentSessionId] = useState(null);
  const [turns, setTurns] = useState([]);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copiedTurnIdx, setCopiedTurnIdx] = useState(null);
  const [feedbackMap, setFeedbackMap] = useState({});

  const [supersessions, setSupersessions] = useState([]);
  const [supLoading, setSupLoading] = useState(false);
  const [show3DGraph, setShow3DGraph] = useState(false);
  const [staffGraphData, setStaffGraphData] = useState({ nodes: {}, edges: [] });

  const activeInspectReg =
    scopeMode === "single"
      ? singleReg
      : scopeMode === "as_student" && resolvedStudent?.valid
      ? resolvedStudent.regulation
      : compareRegs[0] || "R23";

  useEffect(() => {
    api
      .staffRegulations()
      .then((list) => {
        if (list?.length) {
          setAvailableRegs(list.map((r) => r.regulation));
        }
      })
      .catch(() => {});
    api
      .listSessions()
      .then((list) => setSessions(list))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!activeInspectReg) return;
    setSupLoading(true);
    api
      .staffSupersessions(activeInspectReg)
      .then((res) => setSupersessions(res.edges || []))
      .catch(() => setSupersessions([]))
      .finally(() => setSupLoading(false));
  }, [activeInspectReg]);

  const handleNewChat = () => {
    setCurrentSessionId(null);
    setTurns([]);
    setError("");
  };

  const handleLoadSession = async (sessionId) => {
    setError("");
    try {
      const detail = await api.getSession(sessionId);
      setCurrentSessionId(detail.id);
      const msgs = detail.messages || [];
      const loadedTurns = [];
      for (let i = 0; i < msgs.length; i += 2) {
        const u = msgs[i];
        const a = msgs[i + 1];
        if (!u) continue;
        loadedTurns.push({
          id: u.id,
          question: u.content,
          response: a
            ? {
                scope: "single",
                results: [
                  {
                    regulation: a.audit_log?.gate1?.regulation || detail.regulation,
                    answer: a.content,
                    citations: a.citations || [],
                    audit_log: a.audit_log,
                    clarification: false,
                  },
                ],
                comparison_note: null,
              }
            : null,
        });
      }
      setTurns(loadedTurns);
    } catch (err) {
      setError(err.message || "Failed to load session.");
    }
  };

  const handleDeleteSession = async (e, id) => {
    e.stopPropagation();
    try {
      await api.deleteSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      if (currentSessionId === id) handleNewChat();
    } catch (err) {
      setError(err.message || "Failed to delete session.");
    }
  };

  const submitQuery = async (textToAsk, overridePayload = null) => {
    const trimmed = textToAsk.trim();
    if (!trimmed || loading) return;

    setError("");
    setLoading(true);
    let sessionId = currentSessionId;

    try {
      if (!sessionId) {
        const created = await api.createSession({
          title: `[${scopeMode.toUpperCase()}] ${trimmed.slice(0, 48)}`,
          regulation: activeInspectReg,
        });
        sessionId = created.id;
        setCurrentSessionId(sessionId);
        setSessions((prev) => [created, ...prev]);
      }

      const payload = overridePayload || {
        question: trimmed,
        scope: scopeMode,
        regulations:
          scopeMode === "single"
            ? [singleReg]
            : scopeMode === "compare"
            ? compareRegs
            : [],
        regd_no: scopeMode === "as_student" ? regdNo.trim() : null,
        session_id: sessionId,
      };

      const resp = await api.staffChat(payload);
      setTurns((prev) => [
        ...prev,
        { id: Date.now(), question: trimmed, response: resp },
      ]);
      setQuestion("");
    } catch (err) {
      setError(err.message || "Staff query failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="mx-auto max-w-7xl space-y-4 px-4 py-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold text-ink-primary">
            Staff Multi-Regulation Portal
          </h1>
          <p className="text-xs text-ink-secondary">
            {user?.full_name} ({user?.role}) • Explicit Gate 1 Scope Lock
          </p>
        </div>
      </div>

      <ScopeSelector
        availableRegs={availableRegs}
        scopeMode={scopeMode}
        setScopeMode={setScopeMode}
        singleReg={singleReg}
        setSingleReg={setSingleReg}
        compareRegs={compareRegs}
        setCompareRegs={setCompareRegs}
        regdNo={regdNo}
        setRegdNo={setRegdNo}
        resolvedStudent={resolvedStudent}
        setResolvedStudent={setResolvedStudent}
      />

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-12">
        {/* Left Sidebar: Chat History */}
        <aside className="rounded-2xl border border-surface-border bg-surface-card p-3 shadow-sm lg:col-span-3">
          <button
            type="button"
            onClick={handleNewChat}
            className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-primary-600 px-3 py-2 text-xs font-semibold text-white hover:bg-primary-700"
          >
            <MessageSquarePlus className="h-4 w-4" />
            New Staff Chat
          </button>

          <div className="mt-4 space-y-1.5">
            <p className="px-2 text-[11px] font-bold uppercase tracking-wider text-ink-muted">
              Staff Sessions
            </p>
            {sessions.length === 0 ? (
              <p className="px-2 py-3 text-xs text-ink-muted">
                No sessions yet.
              </p>
            ) : (
              sessions.map((s) => (
                <div
                  key={s.id}
                  onClick={() => handleLoadSession(s.id)}
                  className={`group flex cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-xs ${
                    currentSessionId === s.id
                      ? "bg-primary-50 font-semibold text-primary-700"
                      : "text-ink-secondary hover:bg-surface-subtle"
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-1.5">
                    <MessageSquare className="h-3.5 w-3.5 shrink-0" />
                    <span className="truncate">{s.title}</span>
                  </span>
                  <button
                    type="button"
                    onClick={(e) => handleDeleteSession(e, s.id)}
                    className="rounded p-1 text-ink-muted opacity-70 hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </aside>

        {/* Center Chat Area */}
        <section className="flex min-h-[500px] flex-col justify-between rounded-2xl border border-surface-border bg-surface-card p-5 shadow-sm lg:col-span-6">
          <div className="flex-1 space-y-4 overflow-y-auto pr-1">
            {turns.length === 0 && (
              <div className="py-16 text-center">
                <p className="text-sm font-semibold text-ink-primary">
                  Ask a question under your selected Gate 1 scope
                </p>
                <p className="mt-1 text-xs text-ink-muted">
                  Compare mode runs separate isolated pipelines per regulation
                  and synthesizes key differences.
                </p>
              </div>
            )}

            {turns.map((turn) => {
              const resp = turn.response;
              return (
                <div key={turn.id} className="space-y-3">
                  <div className="flex justify-end">
                    <div className="max-w-lg rounded-2xl rounded-br-sm bg-primary-600 px-4 py-2 text-sm text-white">
                      {turn.question}
                    </div>
                  </div>

                  {resp && resp.scope === "compare" && (
                    <CompareView
                      items={resp.results}
                      comparisonNote={resp.comparison_note}
                    />
                  )}

                  {resp && resp.scope !== "compare" && resp.results?.[0] && (
                    <div className="rounded-2xl border border-surface-border bg-surface-canvas p-4">
                      {resp.results[0].clarification && (
                        <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                          <div className="flex items-center gap-1.5 font-bold">
                            <AlertTriangle className="h-4 w-4 text-amber-600" />
                            <span>Clarification Gate: Choose a regulation</span>
                          </div>
                          <div className="mt-2 flex flex-wrap gap-2">
                            {availableRegs.map((reg) => (
                              <button
                                key={reg}
                                type="button"
                                onClick={() => {
                                  setScopeMode("single");
                                  setSingleReg(reg);
                                  submitQuery(turn.question, {
                                    question: turn.question,
                                    scope: "single",
                                    regulations: [reg],
                                    session_id: currentSessionId,
                                  });
                                }}
                                className="rounded bg-white px-2.5 py-1 text-xs font-bold text-primary-700 ring-1 ring-amber-300 hover:bg-primary-50"
                              >
                                {reg}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}

                      <MarkdownMessage
                        content={resp.results[0].answer}
                        citations={resp.results[0].citations}
                      />

                      {resp.results[0].citations?.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-2">
                          {resp.results[0].citations.map((c, idx) => (
                            <CitationBadge
                              key={`${c.section}_${idx}`}
                              citation={c}
                            />
                          ))}
                        </div>
                      )}

                      <AuditDrawer auditLog={resp.results[0].audit_log} />
                    </div>
                  )}

                  {!loading && (
                    <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-surface-border/60 pt-2">
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={async () => {
                            const txt = resp.results
                              .map((r) => `[${r.regulation}] ${r.answer}`)
                              .join("\n\n");
                            try {
                              await navigator.clipboard.writeText(txt);
                              setCopiedTurnIdx(tIdx);
                              setTimeout(() => setCopiedTurnIdx(null), 1500);
                            } catch {
                              setError("Could not copy to clipboard.");
                            }
                          }}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                        >
                          {copiedTurnIdx === tIdx ? (
                            <Check className="h-3.5 w-3.5 text-emerald-600" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                          {copiedTurnIdx === tIdx ? "Copied" : "Copy"}
                        </button>
                        <button
                          type="button"
                          onClick={() => submitQuery(turn.question)}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Regenerate
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            setFeedbackMap((prev) => ({ ...prev, [tIdx]: "up" }));
                            try {
                              await api.submitFeedback({
                                session_id: currentSessionId,
                                question: turn.question,
                                answer_excerpt: (resp.results?.[0]?.answer || "").slice(0, 400),
                                rating: "up",
                                mode: `staff:${scopeMode}`,
                              });
                            } catch {
                              // optimistic
                            }
                          }}
                          aria-label="Thumbs up"
                          className={`rounded-md p-1 transition ${
                            feedbackMap[tIdx] === "up"
                              ? "bg-emerald-50 text-emerald-700"
                              : "text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                          }`}
                        >
                          <ThumbsUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            setFeedbackMap((prev) => ({ ...prev, [tIdx]: "down" }));
                            try {
                              await api.submitFeedback({
                                session_id: currentSessionId,
                                question: turn.question,
                                answer_excerpt: (resp.results?.[0]?.answer || "").slice(0, 400),
                                rating: "down",
                                mode: `staff:${scopeMode}`,
                              });
                            } catch {
                              // optimistic
                            }
                          }}
                          aria-label="Thumbs down"
                          className={`rounded-md p-1 transition ${
                            feedbackMap[tIdx] === "down"
                              ? "bg-red-50 text-red-700"
                              : "text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                          }`}
                        >
                          <ThumbsDown className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      {tIdx === turns.length - 1 && (
                        <div className="flex flex-wrap gap-1.5">
                          {[
                            "Which circulars override this?",
                            "Compare R23 and R26 on this rule",
                          ].map((fu) => (
                            <button
                              key={fu}
                              type="button"
                              onClick={() => submitQuery(fu)}
                              className="rounded-full border border-surface-border bg-surface-subtle px-2.5 py-0.5 text-[11px] font-medium text-ink-secondary hover:border-primary-400 hover:text-primary-700"
                            >
                              {fu}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}

            {loading && (
              <div className="text-xs font-medium text-ink-muted">
                Running isolated Two-Gate RAG pipeline...
              </div>
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitQuery(question);
            }}
            className="mt-4 flex items-end gap-2 border-t border-surface-border pt-3"
          >
            <textarea
              rows={1}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submitQuery(question);
                }
              }}
              placeholder="Ask about attendance, condonation, credits, or grading... (Enter to send, Shift+Enter for new line)"
              className="min-h-[42px] max-h-32 flex-1 resize-y rounded-xl border border-surface-border px-4 py-2 text-sm focus:border-primary-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={loading || !question.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-primary-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-primary-700 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              Ask
            </button>
          </form>
        </section>

        {/* Right Panel: Active Circulars & Pruned Clauses + Student Lookup */}
        <aside className="space-y-4 lg:col-span-3">
          <StudentLookup
            onAskAsStudent={(res) => {
              setScopeMode("as_student");
              setRegdNo(res.regd_no);
              setResolvedStudent(res);
            }}
          />

          <div className="rounded-xl border border-surface-border bg-surface-card p-4 shadow-sm">
            <div className="flex items-center justify-between gap-2 text-accent-700">
              <div className="flex items-center gap-1.5">
                <GitBranch className="h-4 w-4" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                  {activeInspectReg} Active Overrides
                </h2>
              </div>
              <button
                type="button"
                onClick={() => {
                  const next = !show3DGraph;
                  setShow3DGraph(next);
                  if (next) {
                    const nodes = {};
                    supersessions.forEach((e) => {
                      nodes[e.source] = { id: e.source, title: e.source, regulation: e.regulation || activeInspectReg, type: "circular", status: "active" };
                      nodes[e.target] = { id: e.target, title: e.target, regulation: e.regulation || activeInspectReg, type: "regulation", status: e.currently_pruned ? "superseded" : "active" };
                    });
                    setStaffGraphData({ nodes, edges: supersessions });
                  }
                }}
                className="rounded-md bg-surface-subtle px-2 py-0.5 text-[10px] font-semibold text-primary-700 hover:bg-primary-50"
              >
                {show3DGraph ? "Hide 3D" : "3D Graph"}
              </button>
            </div>

            {show3DGraph && (
              <div className="mt-3">
                <SupersessionGraphPanel
                  nodes={staffGraphData.nodes}
                  edges={staffGraphData.edges}
                />
              </div>
            )}

            {supLoading ? (
              <p className="mt-2 text-xs text-ink-muted">Loading overrides...</p>
            ) : supersessions.length === 0 ? (
              <p className="mt-2 text-xs text-ink-muted">
                No supersession overrides for {activeInspectReg}.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5 text-xs">
                {supersessions.map((edge, idx) => (
                  <div
                    key={`${edge.source}_${edge.target}_${idx}`}
                    className="rounded-lg border border-surface-border bg-surface-subtle/60 p-2.5"
                  >
                    <div className="flex flex-wrap items-center gap-1 font-mono text-[11px] font-bold">
                      <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-emerald-800">
                        {edge.source}
                      </span>
                      <span className="text-ink-muted">→</span>
                      <span className="rounded bg-red-100 px-1.5 py-0.5 text-red-800 line-through">
                        {edge.target}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-ink-secondary">
                      {edge.reason}
                    </p>
                    <p className="mt-0.5 text-[10px] font-semibold text-accent-700">
                      {edge.currently_pruned
                        ? "Actively pruned by Gate 2"
                        : "Inactive"}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>
    </main>
  );
}
