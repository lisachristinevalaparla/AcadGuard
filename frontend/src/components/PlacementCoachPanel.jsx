import { useEffect, useState } from "react";
import { Briefcase, Calculator, FileDown, FileText, MessageCircleQuestion, Play } from "lucide-react";
import { api } from "../api/client";
import MarkdownMessage from "./MarkdownMessage";

const TABS = [
  { id: "roadmap", label: "Role Roadmap", icon: Briefcase },
  { id: "interview", label: "Mock Interview", icon: MessageCircleQuestion },
  { id: "resume", label: "Resume Review", icon: FileText },
  { id: "aptitude", label: "Aptitude (Python)", icon: Calculator },
];

export default function PlacementCoachPanel({ sessionFiles = [] }) {
  const [tab, setTab] = useState("roadmap");
  const [roles, setRoles] = useState([]);
  const [roleId, setRoleId] = useState("software_developer");
  const [weeks, setWeeks] = useState(8);
  const [roadmap, setRoadmap] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  // Mock Interview state
  const [interview, setInterview] = useState(null);
  const [ivAnswer, setIvAnswer] = useState("");
  const [ivFeedback, setIvFeedback] = useState(null);

  // Resume Review state
  const [selectedFileId, setSelectedFileId] = useState("");
  const [resumeReview, setResumeReview] = useState(null);

  // Aptitude state
  const [aptTopic, setAptTopic] = useState("mixed");
  const [aptQ, setAptQ] = useState(null);
  const [aptResult, setAptResult] = useState(null);

  useEffect(() => {
    api.placementRoles().then(setRoles).catch(() => {});
  }, []);

  useEffect(() => {
    if (sessionFiles.length > 0 && !selectedFileId) {
      setSelectedFileId(String(sessionFiles[0].id));
    }
  }, [sessionFiles, selectedFileId]);

  const loadRoadmap = async (rId = roleId, w = weeks) => {
    setErr("");
    setBusy(true);
    try {
      const data = await api.placementRoadmap(rId, w);
      setRoadmap(data);
    } catch (e) {
      setErr(e.message || "Failed to load roadmap.");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (tab === "roadmap") {
      loadRoadmap(roleId, weeks);
    }
  }, [tab, roleId, weeks]);

  const handleExportPdf = async () => {
    setErr("");
    setBusy(true);
    try {
      const meta = await api.placementRoadmapPdf(roleId, weeks);
      const blob = await api.downloadGenerated(meta.download_url);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = meta.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setErr(e.message || "PDF export failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleStartInterview = async () => {
    setErr("");
    setBusy(true);
    setIvFeedback(null);
    setIvAnswer("");
    try {
      const data = await api.placementInterviewStart(roleId);
      setInterview(data);
    } catch (e) {
      setErr(e.message || "Failed to start mock interview.");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitInterviewAnswer = async (e) => {
    e.preventDefault();
    if (!ivAnswer.trim() || !interview?.interview_id) return;
    setErr("");
    setBusy(true);
    try {
      const res = await api.placementInterviewAnswer(interview.interview_id, ivAnswer.trim());
      setIvFeedback(res);
      setIvAnswer("");
      if (!res.completed) {
        setInterview((prev) => ({
          ...prev,
          question_number: res.next_question_number,
          question: res.next_question,
        }));
      }
    } catch (e2) {
      setErr(e2.message || "Failed to score answer.");
    } finally {
      setBusy(false);
    }
  };

  const handleResumeReview = async () => {
    if (!selectedFileId) {
      setErr("Upload your resume (PDF/DOCX/TXT) first using Attach below.");
      return;
    }
    setErr("");
    setBusy(true);
    try {
      const res = await api.placementResumeReview(Number(selectedFileId), roleId);
      setResumeReview(res);
    } catch (e) {
      setErr(e.message || "Failed to review resume.");
    } finally {
      setBusy(false);
    }
  };

  const handleNextAptitude = async () => {
    setErr("");
    setBusy(true);
    setAptResult(null);
    try {
      const q = await api.placementAptitudeQuestion(aptTopic);
      setAptQ(q);
    } catch (e) {
      setErr(e.message || "Failed to generate aptitude question.");
    } finally {
      setBusy(false);
    }
  };

  const handleCheckAptitude = async (opt) => {
    if (!aptQ?.question_id || aptResult) return;
    setErr("");
    setBusy(true);
    try {
      const res = await api.placementAptitudeCheck(aptQ.question_id, opt);
      setAptResult(res);
    } catch (e) {
      setErr(e.message || "Failed to check answer.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-indigo-200/80 pb-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {TABS.map((t) => {
            const Icon = t.icon;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold transition ${
                  tab === t.id
                    ? "bg-indigo-600 text-white"
                    : "bg-white text-ink-secondary hover:bg-indigo-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <select
            value={roleId}
            onChange={(e) => setRoleId(e.target.value)}
            className="rounded-lg border border-surface-border bg-white px-2 py-1 text-xs font-medium text-ink-primary"
          >
            {roles.map((r) => (
              <option key={r.id} value={r.id}>
                {r.title}
              </option>
            ))}
          </select>
        </div>
      </div>

      <p className="mt-1.5 text-[11px] font-medium text-indigo-800">
        General career guidance, not from your college regulations. Ask CGPA/backlog eligibility questions in chat (routed via TwoGateRAG).
      </p>

      {err && (
        <div className="mt-2 rounded-lg bg-red-50 px-2.5 py-1.5 text-[11px] font-medium text-red-700">
          {err}
        </div>
      )}

      {tab === "roadmap" && roadmap && (
        <div className="mt-2.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              {[4, 8, 12].map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWeeks(w)}
                  className={`rounded-md px-2 py-0.5 font-semibold ${
                    weeks === w ? "bg-indigo-600 text-white" : "bg-white text-ink-secondary"
                  }`}
                >
                  {w} Weeks
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={handleExportPdf}
              className="inline-flex items-center gap-1 rounded-lg bg-white px-2.5 py-1 font-semibold text-indigo-700 ring-1 ring-indigo-300 hover:bg-indigo-50"
            >
              <FileDown className="h-3.5 w-3.5" />
              Export Roadmap PDF
            </button>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {roadmap.plan.map((item) => (
              <div key={item.week} className="rounded-lg bg-white p-2 ring-1 ring-surface-border">
                <p className="font-semibold text-ink-primary">
                  {item.week}: {item.focus}
                </p>
                <ul className="mt-1 list-disc pl-4 text-[11px] text-ink-secondary">
                  {item.tasks.map((task, idx) => (
                    <li key={idx}>{task}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "interview" && (
        <div className="mt-2.5 space-y-2">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-ink-primary">
              One-Question-at-a-Time Rubric Mock Interview
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={handleStartInterview}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 font-semibold text-white hover:bg-indigo-700"
            >
              <Play className="h-3 w-3" />
              {interview ? "Restart Mock" : "Start Mock"}
            </button>
          </div>

          {ivFeedback?.evaluation && (
            <div className="rounded-lg bg-white p-2.5 ring-1 ring-indigo-200">
              <p className="font-semibold text-indigo-800">
                Score: {ivFeedback.evaluation.total}/{ivFeedback.evaluation.max_total} (Clarity{" "}
                {ivFeedback.evaluation.clarity}/10 · Tech {ivFeedback.evaluation.technical_accuracy}
                /10 · Completeness {ivFeedback.evaluation.completeness}/10)
              </p>
              <p className="mt-1 text-ink-secondary">{ivFeedback.evaluation.feedback}</p>
            </div>
          )}

          {ivFeedback?.completed ? (
            <div className="rounded-lg bg-emerald-50 p-2.5 ring-1 ring-emerald-200">
              <p className="font-bold text-emerald-900">
                Session Complete: {ivFeedback.summary.total_score}/{ivFeedback.summary.max_score} (
                {ivFeedback.summary.percentage}%)
              </p>
              <p className="mt-1 text-emerald-800">{ivFeedback.summary.next_step}</p>
            </div>
          ) : (
            interview && (
              <form onSubmit={handleSubmitInterviewAnswer} className="space-y-2">
                <div className="rounded-lg bg-white p-2.5 ring-1 ring-surface-border">
                  <p className="text-[11px] font-bold text-indigo-700">
                    Question {interview.question_number} of {interview.total_questions}
                  </p>
                  <p className="mt-0.5 font-medium text-ink-primary">{interview.question}</p>
                </div>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={ivAnswer}
                    onChange={(e) => setIvAnswer(e.target.value)}
                    placeholder="Type your answer..."
                    className="flex-1 rounded-lg border border-surface-border bg-white px-2.5 py-1.5 text-xs"
                  />
                  <button
                    type="submit"
                    disabled={busy || !ivAnswer.trim()}
                    className="rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white disabled:opacity-50"
                  >
                    Submit
                  </button>
                </div>
              </form>
            )
          )}
        </div>
      )}

      {tab === "resume" && (
        <div className="mt-2.5 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedFileId}
              onChange={(e) => setSelectedFileId(e.target.value)}
              className="flex-1 rounded-lg border border-surface-border bg-white px-2 py-1 text-xs"
            >
              {sessionFiles.length === 0 ? (
                <option value="">No uploaded resume in this session yet</option>
              ) : (
                sessionFiles.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.filename}
                  </option>
                ))
              )}
            </select>
            <button
              type="button"
              disabled={busy || sessionFiles.length === 0}
              onClick={handleResumeReview}
              className="rounded-lg bg-indigo-600 px-3 py-1 font-semibold text-white disabled:opacity-50"
            >
              {busy ? "Reviewing..." : "Review Resume"}
            </button>
          </div>
          {resumeReview && (
            <div className="rounded-lg bg-white p-2.5 ring-1 ring-surface-border">
              <MarkdownMessage content={resumeReview.review} />
            </div>
          )}
        </div>
      )}

      {tab === "aptitude" && (
        <div className="mt-2.5 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={aptTopic}
              onChange={(e) => setAptTopic(e.target.value)}
              className="rounded-lg border border-surface-border bg-white px-2 py-1 text-xs"
            >
              <option value="mixed">Mixed Topics</option>
              <option value="percentages">Percentages</option>
              <option value="time_work">Time & Work</option>
              <option value="speed_distance">Speed & Distance</option>
              <option value="profit_loss">Profit & Loss</option>
              <option value="series">Number Series</option>
            </select>
            <button
              type="button"
              disabled={busy}
              onClick={handleNextAptitude}
              className="rounded-lg bg-indigo-600 px-3 py-1 font-semibold text-white"
            >
              {aptQ ? "New Question" : "Generate Question"}
            </button>
            <span className="text-[11px] text-ink-muted">
              Answers computed deterministically in Python
            </span>
          </div>

          {aptQ && (
            <div className="rounded-lg bg-white p-2.5 ring-1 ring-surface-border space-y-2">
              <p className="font-medium text-ink-primary">{aptQ.question}</p>
              <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                {Object.entries(aptQ.options).map(([lbl, val]) => (
                  <button
                    key={lbl}
                    type="button"
                    disabled={!!aptResult || busy}
                    onClick={() => handleCheckAptitude(lbl)}
                    className={`rounded-lg border px-2 py-1.5 text-left font-medium transition ${
                      aptResult
                        ? lbl === aptResult.correct_option
                          ? "border-emerald-500 bg-emerald-50 text-emerald-800"
                          : lbl === aptResult.selected_option
                            ? "border-red-400 bg-red-50 text-red-700"
                            : "border-surface-border bg-white text-ink-muted"
                        : "border-surface-border bg-surface-subtle hover:border-indigo-400"
                    }`}
                  >
                    <span className="font-bold">{lbl}.</span> {val}
                  </button>
                ))}
              </div>
              {aptResult && (
                <p
                  className={`text-[11px] font-medium ${
                    aptResult.is_correct ? "text-emerald-700" : "text-red-700"
                  }`}
                >
                  {aptResult.is_correct ? "Correct! " : `Incorrect (Answer: ${aptResult.correct_option}). `}
                  {aptResult.explanation}
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
