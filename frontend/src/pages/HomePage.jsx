import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { HeroRegulationPanel } from "../components/three/ThreePanels";
import { useAuth } from "../context/AuthContext";
import { useMotionPreference } from "../components/three/ThreeGuardrails";
import {
  ArrowRight,
  Cpu,
  FileCheck2,
  GitBranch,
  Layers,
  Lock,
  ScanSearch,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";

const PIPELINE_STEPS = [
  {
    step: "01",
    title: "Regd. No. Cohort Detection",
    desc: "Parses YY + FE + 1A/5A + 4 chars (e.g., 24FE5A4210 -> Lateral Entry -> R23) to lock the student's batch.",
    icon: ScanSearch,
  },
  {
    step: "02",
    title: "Gate 1: Metadata Lock",
    desc: "Queries ChromaDB with a strict where={regulation} filter so R23 students never retrieve R20 or R26 rules.",
    icon: Lock,
  },
  {
    step: "03",
    title: "Gate 2: Supersession Pruning",
    desc: "Traverses the NetworkX DiGraph to block obsolete clauses (e.g., R23_SEC_6_2) and inject active circulars (CIRC_2025_04).",
    icon: GitBranch,
  },
  {
    step: "04",
    title: "Grounded Answer + Audit Log",
    desc: "Synthesizes a cited answer via local qwen2.5:3b with clickable clause badges and a transparent Two-Gate Audit Log.",
    icon: FileCheck2,
  },
];

const COHORTS = [
  {
    code: "R16",
    badge: "bg-reg-r16 text-white",
    batches: "2016–2018 Regular • 2017–2019 Lateral",
    highlight: "180 credits, 75% aggregate attendance (65% condonation), 30/70 internal-external split.",
  },
  {
    code: "R19",
    badge: "bg-reg-r19 text-white",
    batches: "2019 Regular • 2020 Lateral",
    highlight: "160 credits, 50% subject & 75% aggregate attendance, 25/75 internal-external split.",
  },
  {
    code: "R20",
    badge: "bg-reg-r20 text-white",
    batches: "2020–2022 Regular • 2021–2023 Lateral",
    highlight: "40% subject & 75% aggregate attendance, 30/70 internal-external split, 35% SEE pass.",
  },
  {
    code: "R23",
    badge: "bg-reg-r23 text-white",
    batches: "2023–2025 Regular • 2024–2026 Lateral",
    highlight: "160 credits, 40% subject & 75% aggregate attendance, NEP-aligned curriculum & honors.",
  },
];

const METRICS_HIGHLIGHTS = [
  { value: "0.00%", label: "Cross-Cohort Leakage", sub: "vs 69–90% in Vanilla RAG" },
  { value: "1,187", label: "Real Regulation Clauses", sub: "R16, R19, R20 & R23 PDFs" },
  { value: "2-Gate", label: "Deterministic Safety", sub: "Chroma Filter + NetworkX" },
  { value: "100%", label: "Local CPU Inference", sub: "Zero Paid Cloud APIs" },
];

const ROLE_CARDS = [
  { role: "Student", desc: "Cohort-locked rules, PDF summaries, Code & Placement Coach.", cred: "23FE1A0542" },
  { role: "Faculty", desc: "Single, Compare (side-by-side) & As-Student lookups.", cred: "faculty@college.edu" },
  { role: "HOD", desc: "Department analytics, clarification rates & full audit logs.", cred: "hod.cse@college.edu" },
  { role: "Exam Branch", desc: "Upload R29+ PDFs & manage live Gate 2 supersessions.", cred: "admin@college.edu" },
];

export default function HomePage() {
  const { user, logout } = useAuth();
  const { reduceMotion, toggleReduceMotion } = useMotionPreference();
  const [selectedReg, setSelectedReg] = useState("R23");
  const [scrollProgress, setScrollProgress] = useState(0);

  const dashboardPath =
    user?.role === "admin"
      ? "/admin"
      : user?.role === "faculty" || user?.role === "hod"
      ? "/staff"
      : "/student";

  useEffect(() => {
    const onScroll = () => {
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      setScrollProgress(Math.min(1, window.scrollY / max));
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <main className="mx-auto max-w-6xl space-y-12 px-4 py-10">
      {/* Hero */}
      <section className="grid items-center gap-8 rounded-2xl border border-surface-border bg-gradient-to-br from-primary-900 via-primary-700 to-primary-600 p-8 text-white shadow-md md:grid-cols-12 md:p-10">
        <div className="md:col-span-7">
          <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-accent-100">
            <ShieldCheck className="h-4 w-4 text-accent-500" />
            Zero-Paid-API • CPU-Only Local RAG • IEEE/Springer Architecture
          </div>

          <h1 className="mt-4 max-w-3xl text-3xl font-extrabold tracking-tight md:text-5xl">
            Prevent Academic Rule Mix-Ups Across Student Batches
          </h1>

          <p className="mt-4 max-w-2xl text-sm leading-relaxed text-primary-100 md:text-base">
            AcadGuard AI enforces cohort-level regulation isolation (R16, R19,
            R20, R23, R26+) and automatically prunes outdated clauses superseded
            by newer Exam Branch circulars using a Two-Gate RAG pipeline.
          </p>

          <div className="mt-7 flex flex-wrap gap-3">
            {user ? (
              <>
                <Link
                  to={dashboardPath}
                  className="inline-flex items-center gap-2 rounded-xl bg-accent-500 px-5 py-2.5 text-sm font-bold text-white shadow-md transition hover:bg-accent-600"
                >
                  Open My Dashboard ({user.regd_no || user.email}) <ArrowRight className="h-4 w-4" />
                </Link>
                <button
                  type="button"
                  onClick={logout}
                  className="inline-flex items-center gap-2 rounded-xl border border-white/25 bg-white/10 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-white/20"
                >
                  Sign Out
                </button>
              </>
            ) : (
              <>
                <Link
                  to="/login"
                  className="inline-flex items-center gap-2 rounded-xl bg-accent-500 px-5 py-2.5 text-sm font-bold text-white shadow-md transition hover:bg-accent-600"
                >
                  Sign In <ArrowRight className="h-4 w-4" />
                </Link>
                <Link
                  to="/signup"
                  className="inline-flex items-center gap-2 rounded-xl border border-white/25 bg-white/10 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-white/20"
                >
                  Student Signup (Regd. No.)
                </Link>
              </>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-white/15 bg-slate-950/35 p-3 backdrop-blur md:col-span-5">
          <HeroRegulationPanel
            selectedReg={selectedReg}
            onSelectReg={setSelectedReg}
            scrollProgress={scrollProgress}
          />
        </div>
      </section>

      {/* Live Benchmark Strip */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {METRICS_HIGHLIGHTS.map((m) => (
          <div
            key={m.label}
            className="rounded-xl border border-surface-border bg-surface-card p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md"
          >
            <p className="text-2xl font-extrabold tracking-tight text-primary-700">
              {m.value}
            </p>
            <p className="mt-0.5 text-xs font-bold text-ink-primary">{m.label}</p>
            <p className="mt-0.5 text-[11px] text-ink-muted">{m.sub}</p>
          </div>
        ))}
      </section>

      {/* The Rule Mix-Up Problem */}
      <section className="grid gap-6 rounded-2xl border border-surface-border bg-surface-card p-6 md:grid-cols-2 md:p-8">
        <div>
          <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-700">
            <ShieldAlert className="h-4 w-4" />
            The Rule Mix-Up Problem
          </div>
          <h2 className="mt-2 text-2xl font-bold text-ink-primary">
            Why Standard RAG Fails Multi-Cohort Universities
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-ink-secondary">
            Multiple batches study on campus simultaneously under different
            academic regulations. Standard vector search retrieves semantically
            similar chunks regardless of batch or circular updates—causing
            critical advising errors.
          </p>
        </div>
        <div className="space-y-3 text-xs">
          <div className="rounded-xl border border-surface-border bg-surface-subtle p-3.5">
            <p className="font-bold text-ink-primary">
              Cross-Cohort Leakage (100% in Vanilla RAG)
            </p>
            <p className="mt-1 text-ink-secondary">
              An R23 student asking about credit promotion or attendance can be
              served R20 (55% credits) or R26 (45% credits, 80% lab attendance)
              rules.
            </p>
          </div>
          <div className="rounded-xl border border-surface-border bg-surface-subtle p-3.5">
            <p className="font-bold text-ink-primary">
              Stale Clause Citations (100% without Gate 2)
            </p>
            <p className="mt-1 text-ink-secondary">
              Even cohort-filtered RAG retrieves superseded PDF sections like{" "}
              <code className="font-mono">R23_SEC_6_2</code> (65% medical
              condonation) instead of active circular{" "}
              <code className="font-mono">CIRC_2025_04</code> (60% threshold).
            </p>
          </div>
        </div>
      </section>

      {/* 4-Step Pipeline */}
      <section id="how-it-works" className="scroll-mt-20">
        <div className="mb-5">
          <h2 className="text-2xl font-bold text-ink-primary">
            Two-Gate RAG Pipeline
          </h2>
          <p className="mt-1 text-sm text-ink-secondary">
            Every student query passes through deterministic cohort locking and
            directed supersession pruning before LLM synthesis.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {PIPELINE_STEPS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.step}
                className="rounded-xl border border-surface-border bg-surface-card p-5 shadow-sm"
              >
                <div className="flex items-center justify-between">
                  <span className="rounded-md bg-primary-50 px-2 py-0.5 font-mono text-xs font-bold text-primary-700">
                    STEP {item.step}
                  </span>
                  <Icon className="h-5 w-5 text-accent-600" />
                </div>
                <h3 className="mt-3 text-sm font-bold text-ink-primary">
                  {item.title}
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">
                  {item.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>

      {/* Regulation Cohorts */}
      <section id="regulations" className="scroll-mt-20">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="text-2xl font-bold text-ink-primary">
              Supported Regulation Cohorts
            </h2>
            <p className="mt-1 text-sm text-ink-secondary">
              Extensible to R29+ dynamically via the Exam Branch Admin console.
            </p>
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {COHORTS.map((c) => (
            <button
              key={c.code}
              type="button"
              onClick={() => {
                setSelectedReg(c.code === "R16" ? "R19" : c.code);
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
              className="rounded-xl border border-surface-border bg-surface-card p-5 text-left transition hover:-translate-y-0.5 hover:border-primary-400 hover:shadow-md"
            >
              <span
                className={`inline-block rounded-md px-2.5 py-0.5 text-xs font-bold ${c.badge}`}
              >
                {c.code}
              </span>
              <p className="mt-2.5 text-xs font-semibold text-ink-primary">
                {c.batches}
              </p>
              <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">
                {c.highlight}
              </p>
            </button>
          ))}
        </div>
      </section>

      {/* Role-Based Portals */}
      <section id="roles" className="scroll-mt-20">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="text-2xl font-bold text-ink-primary">
              4-Role Campus Access
            </h2>
            <p className="mt-1 text-sm text-ink-secondary">
              JWT + RBAC isolation across Students, Faculty, HOD, and Exam Branch Admins.
            </p>
          </div>
          <Link
            to="/login"
            className="inline-flex items-center gap-1.5 text-xs font-bold text-primary-700 hover:underline"
          >
            Try 1-Click Demo Logins <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {ROLE_CARDS.map((rc) => (
            <Link
              key={rc.role}
              to="/login"
              className="rounded-xl border border-surface-border bg-surface-card p-4 transition hover:-translate-y-0.5 hover:border-accent-500 hover:shadow-md"
            >
              <p className="text-sm font-bold text-ink-primary">{rc.role}</p>
              <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                {rc.desc}
              </p>
              <p className="mt-2.5 font-mono text-[11px] font-semibold text-primary-600">
                {rc.cred}
              </p>
            </Link>
          ))}
        </div>
      </section>

      {/* Architecture Overview */}
      <section id="architecture" className="scroll-mt-20 rounded-2xl border border-surface-border bg-surface-card p-6 md:p-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-primary-600">
              <Layers className="h-4 w-4" />
              Local CPU-Only Architecture
            </div>
            <h2 className="mt-1.5 text-xl font-bold text-ink-primary">
              FastAPI + ChromaDB + NetworkX + Ollama (qwen2.5:3b)
            </h2>
            <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">
              Built to run on standard 8–16 GB RAM laptops with zero paid APIs:
              PyMuPDF for section extraction,{" "}
              <code className="font-mono">BAAI/bge-small-en-v1.5</code> for CPU
              embeddings, persistent ChromaDB for Gate 1 metadata filtering,
              NetworkX DiGraph for Gate 2 pruning, and SQLite + JWT RBAC.
            </p>
          </div>
          <div className="flex items-center gap-2 rounded-xl bg-surface-subtle px-4 py-3 text-xs font-semibold text-ink-primary">
            <Cpu className="h-4 w-4 text-accent-600" />
            <span>100% On-Premise Privacy</span>
          </div>
        </div>
      </section>

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-surface-border pt-6 text-xs text-ink-muted">
        <span>AcadGuard AI · Two-Gate Academic Regulation &amp; Placement Assistant</span>
        <button
          type="button"
          onClick={toggleReduceMotion}
          aria-pressed={reduceMotion}
          className="rounded-md px-2 py-1 text-[11px] font-medium text-ink-muted underline-offset-2 hover:bg-surface-subtle hover:text-ink-primary hover:underline"
        >
          {reduceMotion ? "Enable 3D motion" : "Reduce motion (2D view)"}
        </button>
      </footer>
    </main>
  );
}
