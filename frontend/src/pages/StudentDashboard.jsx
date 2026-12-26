import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  FileDown,
  FileUp,
  Image as ImageIcon,
  MessageSquarePlus,
  Paperclip,
  Reply,
  RotateCcw,
  Send,
  Shield,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  MessageSquare,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import CitationBadge from "../components/CitationBadge";
import AuditDrawer from "../components/AuditDrawer";
import MarkdownMessage from "../components/MarkdownMessage";
import PlacementCoachPanel from "../components/PlacementCoachPanel";

const REGULATIONS = ["R16", "R19", "R20", "R23", "R26"];

const CHAT_MODES = [
  { id: "auto", label: "Auto" },
  { id: "regulation", label: "Regulations" },
  { id: "document", label: "My document" },
  { id: "code", label: "Code" },
  { id: "placement", label: "Placements" },
];

const REG_BADGE_COLORS = {
  R16: "bg-reg-r16 text-white",
  R19: "bg-reg-r19 text-white",
  R20: "bg-reg-r20 text-white",
  R23: "bg-reg-r23 text-white",
  R26: "bg-reg-r26 text-white",
};

const STARTER_QUESTIONS = {
  R20: [
    "What is the minimum aggregate attendance and condonation fee for R20?",
    "How many credits are needed for 2nd to 3rd year promotion under R20?",
    "Give me a 3-month placement & DSA roadmap",
  ],
  R23: [
    "What is the minimum attendance required for medical condonation?",
    "What is the maximum on-duty attendance credit for NSS or hackathons?",
    "Give me a 3-month placement & DSA roadmap",
  ],
  R26: [
    "What is the minimum attendance required for lab and AI Capstone courses?",
    "How are internal evaluation and semester end marks split under R26?",
    "How should I prepare for campus placements and interviews?",
  ],
  DEFAULT: [
    "What is the minimum attendance required for medical condonation?",
    "Give me a 3-month placement & DSA roadmap",
    "How should I prepare for technical interviews and projects?",
  ],
};

export default function StudentDashboard() {
  const { user } = useAuth();
  const [sessions, setSessions] = useState([]);
  const [currentSessionId, setCurrentSessionId] = useState(null);
  const [sessionFiles, setSessionFiles] = useState([]);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [chatMode, setChatMode] = useState("auto");
  const [codeSolutionMode, setCodeSolutionMode] = useState("full");
  const [replyTo, setReplyTo] = useState(null);
  const [detailLevel, setDetailLevel] = useState("short");
  const [statusText, setStatusText] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [copiedId, setCopiedId] = useState(null);
  const [feedbackMap, setFeedbackMap] = useState({});

  const chatEndRef = useRef(null);
  const abortRef = useRef(null);

  const loadSessions = async () => {
    try {
      const list = await api.listSessions();
      setSessions(list);
    } catch {
      // Handled by interceptor if 401
    }
  };

  useEffect(() => {
    loadSessions();
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  const handleNewChat = () => {
    setCurrentSessionId(null);
    setSessionFiles([]);
    setMessages([]);
    setError("");
  };

  const uploadFileObj = async (file) => {
    if (!file) return;
    setError("");
    setUploadingFile(true);
    try {
      let sid = currentSessionId;
      if (!sid) {
        const created = await api.createSession({
          title: `Doc: ${file.name.slice(0, 45)}`,
          regulation: user?.regulation || null,
        });
        sid = created.id;
        setCurrentSessionId(sid);
        setSessions((prev) => [created, ...prev]);
      }
      const uploaded = await api.uploadUserFile(file, sid);
      setSessionFiles((prev) => [uploaded, ...prev]);
      setChatMode("document");
    } catch (err) {
      setError(err.message || "Failed to upload file.");
    } finally {
      setUploadingFile(false);
    }
  };

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    await uploadFileObj(file);
  };

  const handleDrop = async (e) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer?.files?.[0];
    if (file) {
      await uploadFileObj(file);
    }
  };

  const handleRemoveFile = async (fileId) => {
    try {
      await api.deleteUserFile(fileId);
      setSessionFiles((prev) => prev.filter((f) => f.id !== fileId));
    } catch (err) {
      setError(err.message || "Failed to remove file.");
    }
  };

  const handleSelectSession = async (sessionId) => {
    setError("");
    try {
      const [detail, files] = await Promise.all([
        api.getSession(sessionId),
        api.listUserFiles(sessionId),
      ]);
      setCurrentSessionId(detail.id);
      setSessionFiles(files || []);
      setMessages(
        (detail.messages || []).map((m) => ({
          id: m.id,
          role: m.role,
          content: m.content,
          citations: m.citations || [],
          audit_log: m.audit_log || null,
          clarification_required: false,
          available_regulations: [],
        }))
      );
    } catch (err) {
      setError(err.message || "Could not load chat session.");
    }
  };

  const handleDeleteSession = async (e, sessionId) => {
    e.stopPropagation();
    try {
      await api.deleteSession(sessionId);
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
      if (currentSessionId === sessionId) {
        handleNewChat();
      }
    } catch (err) {
      setError(err.message || "Failed to delete session.");
    }
  };

  const sendQuestion = async (text, regOverride = null) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    setError("");
    setStreaming(true);

    let sessionId = currentSessionId;
    const botMsgId = `a_${Date.now() + 1}`;
    try {
      if (!sessionId) {
        const created = await api.createSession({
          title: trimmed.slice(0, 60),
          regulation: regOverride || user?.regulation || null,
        });
        sessionId = created.id;
        setCurrentSessionId(sessionId);
        setSessions((prev) => [created, ...prev]);
      }

      const userMsgId = `u_${Date.now()}`;
      const activeReply = replyTo;
      const effectiveQuestion = activeReply
        ? `[Replying to previous message: "${activeReply.snippet}"]\n\n${trimmed}`
        : trimmed;

      setMessages((prev) => [
        ...prev,
        {
          id: userMsgId,
          role: "user",
          content: trimmed,
          replySnippet: activeReply?.snippet || null,
        },
        {
          id: botMsgId,
          role: "assistant",
          content: "",
          originalQuestion: effectiveQuestion,
          citations: [],
          audit_log: null,
          clarification_required: false,
          available_regulations: [],
        },
      ]);
      setQuestion("");
      setReplyTo(null);

      const payload = {
        question: effectiveQuestion,
        session_id: sessionId,
        detail_level: detailLevel,
        mode: chatMode,
        code_solution_mode: codeSolutionMode,
      };
      if (regOverride) {
        payload.regulation_override = regOverride;
      }

      setStatusText("Checking your regulation...");
      const controller = new AbortController();
      abortRef.current = controller;
      let bufferedReply = "";
      await api.streamChat(payload, {
        signal: controller.signal,
        onStatus: (msg) => setStatusText(msg),
        onToken: (token) => {
          bufferedReply += token;
          setStatusText("Preparing full answer...");
        },
        onDone: (evt) => {
          setStatusText("");
          setMessages((prev) =>
            prev.map((m) =>
              m.id === botMsgId
                ? {
                    ...m,
                    content: bufferedReply || m.content,
                    citations: evt.citations || [],
                    actions: evt.actions || [],
                    follow_ups: evt.follow_ups || [],
                    faq_badge: evt.faq_badge || null,
                    faq_id: evt.faq_id || null,
                    audit_log: evt.audit_log || null,
                    clarification_required: Boolean(evt.clarification_required),
                    available_regulations: evt.available_regulations || [],
                  }
                : m
            )
          );
        },
      });
    } catch (err) {
      if (err?.name === "AbortError") {
        setStatusText("");
      } else {
        const msg = err.message || "Failed to stream response.";
        setError(msg);
        setMessages((prev) =>
          prev.map((m) =>
            m.id === botMsgId && !m.content
              ? { ...m, content: `Error: ${msg}` }
              : m
          )
        );
      }
    } finally {
      abortRef.current = null;
      setStreaming(false);
      setStatusText("");
    }
  };

  const handleStopStreaming = () => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
  };

  const handleCopyMessage = async (msg) => {
    try {
      await navigator.clipboard.writeText(msg.content || "");
      setCopiedId(msg.id);
      setTimeout(() => setCopiedId(null), 1500);
    } catch {
      setError("Could not copy to clipboard.");
    }
  };

  const handleFeedback = async (msg, rating) => {
    setFeedbackMap((prev) => ({ ...prev, [msg.id]: rating }));
    try {
      await api.submitFeedback({
        session_id: currentSessionId,
        question: msg.originalQuestion || "Follow-up query",
        answer_excerpt: (msg.content || "").slice(0, 400),
        rating,
        mode: chatMode,
      });
    } catch {
      // keep optimistic UI
    }
  };

  const getSuggestedFollowUps = (msg) => {
    if (msg.clarification_required) return [];
    if (Array.isArray(msg.follow_ups) && msg.follow_ups.length > 0) {
      return msg.follow_ups;
    }
    if (chatMode === "code") {
      return ["Explain time & space complexity", "Show edge cases to test"];
    }
    if (chatMode === "placement") {
      return ["Give me a 4-week prep plan", "Ask me a mock interview question"];
    }
    if (chatMode === "document") {
      return ["Extract 5 key takeaways", "Generate 3 quiz questions"];
    }
    return ["Explain with an example", "What should I do next?"];
  };

  const handleActionClick = async (msg, action) => {
    setError("");
    try {
      if (action.type === "download_pdf") {
        const meta = await api.generatePdf({
          template: action.template || "summary",
          title: action.title || "AcadGuard Summary",
          content: msg.content,
        });
        const blob = await api.fetchGeneratedBlob(meta.id);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = meta.filename;
        a.click();
        URL.revokeObjectURL(url);
      } else if (action.type === "make_timeline_image") {
        const steps = msg.content
          .split("\n")
          .map((l) => l.replace(/^[-*•\d.\s]+/, "").trim())
          .filter((l) => l.length > 8)
          .slice(0, 6);
        const meta = await api.generateImage({
          chart_type: action.chart_type || "study_timeline",
          title: action.title || "Study Timeline",
          steps,
        });
        const blob = await api.fetchGeneratedBlob(meta.id);
        const imgUrl = URL.createObjectURL(blob);
        setMessages((prev) =>
          prev.map((m) =>
            m.id === msg.id
              ? { ...m, generatedImageUrl: imgUrl, generatedImageName: meta.filename }
              : m
          )
        );
      }
    } catch (err) {
      setError(err.message || "Failed to generate artifact.");
    }
  };

  const currentReg = user?.regulation;
  const starterList =
    STARTER_QUESTIONS[currentReg] || STARTER_QUESTIONS.DEFAULT;
  const badgeClass =
    REG_BADGE_COLORS[currentReg] || "bg-primary-600 text-white";

  return (
    <main className="mx-auto max-w-6xl px-4 py-6">
      {/* Profile Bar */}
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-surface-border bg-surface-card p-4 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary-50 text-primary-700">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-sm font-bold text-ink-primary">
                {user?.full_name}
              </h1>
              {currentReg && (
                <span
                  className={`rounded px-2 py-0.5 text-[11px] font-bold ${badgeClass}`}
                >
                  {currentReg}
                </span>
              )}
              {user?.entry_type && (
                <span className="rounded bg-surface-subtle px-2 py-0.5 text-[11px] font-semibold uppercase text-ink-secondary">
                  {user.entry_type}
                </span>
              )}
            </div>
            <p className="text-xs text-ink-muted">
              Regd. No.:{" "}
              <span className="font-mono font-semibold text-ink-primary">
                {user?.regd_no || user?.email}
              </span>{" "}
              • Gate 1 Cohort Lock
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {currentReg && (
            <span
              className={`rounded-lg px-3 py-1.5 text-xs font-bold shadow-sm ${badgeClass}`}
            >
              {currentReg} · {user?.entry_type === "lateral" ? "Lateral entry" : "Regular entry"}
            </span>
          )}
          <span className="text-[11px] text-ink-muted">
            {currentReg === "R16"
              ? "Regulation inferred; confirm with the Exam Branch."
              : "Wrong? Ask the Exam Branch to correct your profile."}
          </span>
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="mt-4 grid gap-4 lg:grid-cols-4">
        {/* Left Sidebar: Chat History */}
        <aside className="rounded-2xl border border-surface-border bg-surface-card p-3 shadow-sm lg:col-span-1">
          <button
            type="button"
            onClick={handleNewChat}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-primary-600 px-3 py-2 text-xs font-semibold text-white hover:bg-primary-700"
          >
            <MessageSquarePlus className="h-4 w-4" />
            New Chat
          </button>

          <div className="mt-4 space-y-1.5">
            <p className="px-2 text-[11px] font-bold uppercase tracking-wider text-ink-muted">
              Chat History
            </p>
            {sessions.length === 0 ? (
              <p className="px-2 py-4 text-xs text-ink-muted">
                No previous sessions yet.
              </p>
            ) : (
              sessions.map((s) => (
                <div
                  key={s.id}
                  onClick={() => handleSelectSession(s.id)}
                  className={`group flex cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-xs transition ${
                    currentSessionId === s.id
                      ? "bg-primary-50 font-semibold text-primary-700"
                      : "text-ink-secondary hover:bg-surface-subtle"
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <MessageSquare className="h-3.5 w-3.5 shrink-0" />
                    <span className="truncate">{s.title}</span>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => handleDeleteSession(e, s.id)}
                    className="rounded p-1 text-ink-muted opacity-70 hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
                    aria-label="Delete session"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </aside>

        {/* Right Chat Area (supports drag-and-drop PDF/DOCX/TXT upload) */}
        <section
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`relative flex min-h-[520px] flex-col justify-between rounded-2xl border bg-surface-card p-5 shadow-sm lg:col-span-3 ${
            dragging ? "border-primary-500 ring-2 ring-primary-200" : "border-surface-border"
          }`}
        >
          {dragging && (
            <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center rounded-2xl bg-primary-50/90 text-sm font-bold text-primary-700">
              Drop PDF, DOCX, or TXT to attach to this private session
            </div>
          )}
          {/* Starter Questions */}
          <div className="mb-3 flex flex-wrap gap-2 border-b border-surface-border pb-3">
            {starterList.map((q) => (
              <button
                key={q}
                type="button"
                disabled={streaming}
                onClick={() => sendQuestion(q)}
                className="inline-flex items-center gap-1.5 rounded-full border border-surface-border bg-surface-subtle px-3 py-1 text-xs font-medium text-ink-secondary hover:border-primary-500 hover:text-primary-700 disabled:opacity-50"
              >
                <Sparkles className="h-3 w-3 text-accent-600" />
                {q}
              </button>
            ))}
          </div>

          {/* Messages */}
          <div className="flex-1 space-y-4 overflow-y-auto pr-1">
            {messages.length === 0 && (
              <div className="py-16 text-center">
                <p className="text-sm font-semibold text-ink-primary">
                  Chat with AcadGuard AI about{" "}
                  {currentReg ? `${currentReg} rules` : "academic regulations"},
                  placements, or study roadmaps
                </p>
                <p className="mt-1 text-xs text-ink-muted">
                  Regulation questions use strict Two-Gate RAG; placement &
                  roadmap chats run in friendly Mentor Mode.
                </p>
              </div>
            )}

            {messages.map((msg) => {
              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-xl rounded-2xl rounded-br-sm bg-gradient-to-br from-primary-600 to-indigo-600 px-4 py-2.5 text-sm text-white shadow-sm">
                      {msg.replySnippet && (
                        <div className="mb-1.5 rounded border-l-2 border-white/60 bg-black/15 px-2 py-1 text-[11px] opacity-90">
                          Replying to: {msg.replySnippet}
                        </div>
                      )}
                      {msg.content}
                    </div>
                  </div>
                );
              }

              return (
                <div
                  key={msg.id}
                  className="rounded-2xl border border-surface-border/80 bg-white p-5 shadow-sm transition"
                >
                  {msg.clarification_required && (
                    <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                      <div className="flex items-center gap-2 font-semibold">
                        <AlertTriangle className="h-4 w-4 text-amber-600" />
                        <span>
                          Clarification Gate: Select your regulation to continue
                        </span>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-2">
                        {(msg.available_regulations || REGULATIONS).map((reg) => (
                          <button
                            key={reg}
                            type="button"
                            onClick={() => sendQuestion(msg.originalQuestion, reg)}
                            className="rounded-md bg-white px-3 py-1 text-xs font-bold text-primary-700 shadow-sm ring-1 ring-amber-300 hover:bg-primary-50"
                          >
                            {reg}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {msg.faq_badge && (
                    <div className="mb-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                          msg.faq_badge === "Verified by Exam Branch"
                            ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                            : "border-teal-300 bg-teal-50 text-teal-800"
                        }`}
                      >
                        <Shield className="h-3 w-3" />
                        {msg.faq_badge}
                      </span>
                    </div>
                  )}

                  {msg.content ? (
                    <MarkdownMessage
                      content={msg.content}
                      citations={msg.citations}
                    />
                  ) : (
                    <div className="space-y-2 py-1">
                      <div className="flex items-center gap-2 text-xs font-medium text-primary-700">
                        <span className="inline-block h-2 w-2 animate-pulse rounded-full bg-primary-600" />
                        <span>{streaming ? statusText || "Thinking..." : ""}</span>
                      </div>
                      {streaming && (
                        <div className="space-y-1.5">
                          <div className="h-2.5 w-3/4 animate-pulse rounded-full bg-surface-subtle" />
                          <div className="h-2.5 w-1/2 animate-pulse rounded-full bg-surface-subtle" />
                        </div>
                      )}
                    </div>
                  )}

                  {msg.audit_log?.ollama_error && (
                    <div className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800">
                      Ollama offline — showing grounded extractive fallback.
                    </div>
                  )}

                  {msg.citations && msg.citations.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {msg.citations.map((cit, idx) => (
                        <CitationBadge
                          key={`${cit.section}_${idx}`}
                          citation={cit}
                        />
                      ))}
                    </div>
                  )}

                  {msg.actions && msg.actions.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {msg.actions.map((act, idx) => (
                        <button
                          key={`${act.type}_${idx}`}
                          type="button"
                          onClick={() => handleActionClick(msg, act)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-primary-500/30 bg-primary-50 px-3 py-1 text-xs font-semibold text-primary-700 hover:bg-primary-100"
                        >
                          {act.type === "download_pdf" ? (
                            <FileDown className="h-3.5 w-3.5" />
                          ) : (
                            <ImageIcon className="h-3.5 w-3.5" />
                          )}
                          {act.label}
                        </button>
                      ))}
                    </div>
                  )}

                  {msg.generatedImageUrl && (
                    <div className="mt-3 rounded-xl border border-surface-border bg-white p-2">
                      <img
                        src={msg.generatedImageUrl}
                        alt={msg.generatedImageName || "Generated diagram"}
                        className="max-h-96 w-auto rounded-lg"
                      />
                      <a
                        href={msg.generatedImageUrl}
                        download={msg.generatedImageName || "timeline.png"}
                        className="mt-1.5 inline-block text-xs font-semibold text-primary-600 hover:underline"
                      >
                        Save PNG ({msg.generatedImageName})
                      </a>
                    </div>
                  )}

                  <AuditDrawer auditLog={msg.audit_log} />

                  {msg.content && !streaming && (
                    <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-surface-border/60 pt-2">
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            setReplyTo({
                              id: msg.id,
                              snippet: (msg.content || "").replace(/\s+/g, " ").slice(0, 260),
                            })
                          }
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                        >
                          <Reply className="h-3.5 w-3.5" />
                          Reply
                        </button>
                        <button
                          type="button"
                          onClick={() => handleCopyMessage(msg)}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                        >
                          {copiedId === msg.id ? (
                            <Check className="h-3.5 w-3.5 text-emerald-600" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                          {copiedId === msg.id ? "Copied" : "Copy"}
                        </button>
                        {msg.originalQuestion && (
                          <button
                            type="button"
                            onClick={() => sendQuestion(msg.originalQuestion)}
                            className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                          >
                            <RotateCcw className="h-3.5 w-3.5" />
                            Regenerate
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleFeedback(msg, "up")}
                          aria-label="Thumbs up"
                          className={`rounded-md p-1 transition ${
                            feedbackMap[msg.id] === "up"
                              ? "bg-emerald-50 text-emerald-700"
                              : "text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                          }`}
                        >
                          <ThumbsUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleFeedback(msg, "down")}
                          aria-label="Thumbs down"
                          className={`rounded-md p-1 transition ${
                            feedbackMap[msg.id] === "down"
                              ? "bg-red-50 text-red-700"
                              : "text-ink-muted hover:bg-surface-subtle hover:text-ink-primary"
                          }`}
                        >
                          <ThumbsDown className="h-3.5 w-3.5" />
                        </button>
                      </div>

                      {messages[messages.length - 1]?.id === msg.id && (
                        <div className="flex flex-wrap gap-1.5">
                          {getSuggestedFollowUps(msg).map((fu) => (
                            <button
                              key={fu}
                              type="button"
                              onClick={() => sendQuestion(fu)}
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
            <div ref={chatEndRef} />
          </div>

          {/* Input Bar + Mode Chips + Private File Upload */}
          <div className="mt-4 space-y-2 border-t border-surface-border pt-3">
            {chatMode === "placement" && (
              <PlacementCoachPanel sessionFiles={sessionFiles} />
            )}

            {sessionFiles.length > 0 && (
              <div className="space-y-1.5 rounded-lg border border-surface-border bg-surface-subtle/60 p-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-ink-secondary">
                    Private Session Files (auto-deleted after 7 days or on session delete):
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      "Summarize my document",
                      "Extract key points",
                      "Generate 5 quiz questions",
                    ].map((docQ) => (
                      <button
                        key={docQ}
                        type="button"
                        disabled={streaming}
                        onClick={() => sendQuestion(docQ)}
                        className="rounded bg-white px-2 py-0.5 text-[10px] font-semibold text-primary-700 ring-1 ring-primary-500/30 hover:bg-primary-50"
                      >
                        {docQ}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {sessionFiles.map((f) => (
                    <span
                      key={f.id}
                      className="inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-ink-primary ring-1 ring-surface-border"
                    >
                      <span>{f.filename}</span>
                      <span className="text-[10px] text-ink-muted">
                        ({f.chunk_count} chunks)
                      </span>
                      <button
                        type="button"
                        onClick={() => handleRemoveFile(f.id)}
                        className="rounded-full p-0.5 text-ink-muted hover:bg-red-50 hover:text-red-600"
                        aria-label="Remove file"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {chatMode === "placement" && (
              <PlacementCoachPanel sessionFiles={sessionFiles} />
            )}

            <div className="flex items-center justify-end">
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-surface-border bg-white px-2.5 py-1 text-[11px] font-semibold text-ink-secondary shadow-xs transition hover:border-primary-500 hover:text-primary-700">
                <FileUp className="h-3.5 w-3.5" />
                <span>{uploadingFile ? "Uploading..." : "Attach PDF/DOCX/TXT"}</span>
                <input
                  type="file"
                  accept=".pdf,.docx,.txt"
                  disabled={uploadingFile || streaming}
                  onChange={handleFileUpload}
                  className="hidden"
                />
              </label>
            </div>

            {replyTo && (
              <div className="flex items-center justify-between gap-2 rounded-lg border border-primary-200 bg-primary-50/70 px-3 py-1.5 text-xs text-primary-900">
                <div className="flex min-w-0 items-center gap-2">
                  <Reply className="h-3.5 w-3.5 shrink-0 text-primary-600" />
                  <span className="truncate">
                    <span className="font-semibold">Replying to:</span> {replyTo.snippet}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setReplyTo(null)}
                  className="rounded p-0.5 text-primary-700 hover:bg-primary-100"
                  aria-label="Cancel reply"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendQuestion(question);
              }}
              className="flex flex-wrap items-end gap-2"
            >
              <div className="inline-flex rounded-lg bg-surface-subtle p-0.5 text-[11px] font-semibold">
                <button
                  type="button"
                  onClick={() => setDetailLevel("short")}
                  className={`rounded-md px-2.5 py-1 ${
                    detailLevel === "short"
                      ? "bg-white text-primary-700 shadow-sm"
                      : "text-ink-secondary"
                  }`}
                >
                  Short
                </button>
                <button
                  type="button"
                  onClick={() => setDetailLevel("detailed")}
                  className={`rounded-md px-2.5 py-1 ${
                    detailLevel === "detailed"
                      ? "bg-white text-primary-700 shadow-sm"
                      : "text-ink-secondary"
                  }`}
                >
                  Detailed
                </button>
              </div>
              <label
                title="Attach PDF, DOCX, or TXT"
                className="inline-flex cursor-pointer items-center justify-center rounded-xl border border-surface-border bg-white p-2.5 text-ink-secondary hover:border-primary-500 hover:text-primary-700"
              >
                <Paperclip className="h-4 w-4" />
                <input
                  type="file"
                  accept=".pdf,.docx,.txt"
                  disabled={uploadingFile || streaming}
                  onChange={handleFileUpload}
                  className="hidden"
                />
              </label>
              <textarea
                rows={2}
                value={question}
                onChange={(e) => {
                  setQuestion(e.target.value);
                  e.target.style.height = "auto";
                  const nextH = Math.min(e.target.scrollHeight, 192);
                  e.target.style.height = `${nextH}px`;
                  e.target.style.overflowY =
                    e.target.scrollHeight > 192 ? "auto" : "hidden";
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    e.currentTarget.style.height = "auto";
                    sendQuestion(question);
                  }
                }}
                placeholder={`Ask about ${
                  currentReg || "your"
                } rules, placements, or code... (Enter to send, Shift+Enter for new line)`}
                className="min-h-[58px] max-h-48 flex-1 resize-none overflow-hidden rounded-xl border border-surface-border bg-white px-4 py-2.5 text-sm leading-relaxed focus:border-primary-500 focus:outline-none focus:ring-2 focus:ring-primary-500/20"
              />
              {streaming ? (
                <button
                  type="button"
                  onClick={handleStopStreaming}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700"
                >
                  <Square className="h-3.5 w-3.5 fill-current" />
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!question.trim()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-primary-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-primary-700 disabled:opacity-50"
                >
                  <Send className="h-4 w-4" />
                  Send
                </button>
              )}
            </form>
          </div>
        </section>
      </div>
    </main>
  );
}
