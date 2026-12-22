import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { KeyRound, ShieldCheck, Sparkles, Lock } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { CohortPreviewPanel } from "../components/three/ThreePanels";

const DEMO_USERS = [
  {
    label: "R23 Student",
    sub: "23FE1A0542",
    id: "23FE1A0542",
    pass: "student123",
    badge: "bg-reg-r23 text-white",
  },
  {
    label: "R26 Student",
    sub: "26FE1A0501",
    id: "26FE1A0501",
    pass: "student123",
    badge: "bg-reg-r26 text-white",
  },
  {
    label: "Admin",
    sub: "admin@college.edu",
    id: "admin@college.edu",
    pass: "admin123",
    badge: "bg-primary-700 text-white",
  },
  {
    label: "Faculty",
    sub: "faculty@college.edu",
    id: "faculty@college.edu",
    pass: "faculty123",
    badge: "bg-accent-600 text-white",
  },
  {
    label: "HOD CSE",
    sub: "hod.cse@college.edu",
    id: "hod.cse@college.edu",
    pass: "hod123",
    badge: "bg-primary-900 text-white",
  },
];

export default function LoginPage() {
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [previewCohort, setPreviewCohort] = useState(null);

  useEffect(() => {
    const trimmed = identifier.trim();
    if (trimmed.length < 6 || trimmed.includes("@")) {
      setPreviewCohort(null);
      return;
    }
    const timer = setTimeout(() => {
      api.detectCohort(trimmed).then(setPreviewCohort).catch(() => setPreviewCohort(null));
    }, 200);
    return () => clearTimeout(timer);
  }, [identifier]);

  const { login } = useAuth();
  const navigate = useNavigate();

  const executeLogin = async (id, pass) => {
    setError("");
    if (!id.trim() || !pass.trim()) {
      setError("Please enter both your Regd. No. / email and password.");
      return;
    }
    setSubmitting(true);
    try {
      const user = await login(id.trim(), pass);
      const dest =
        user.role === "admin"
          ? "/admin"
          : user.role === "faculty" || user.role === "hod"
          ? "/staff"
          : "/dashboard";
      navigate(dest, { replace: true });
    } catch (err) {
      setError(err.message || "Invalid credentials.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    executeLogin(identifier, password);
  };

  const handleDemoLogin = (demo) => {
    setIdentifier(demo.id);
    setPassword(demo.pass);
    executeLogin(demo.id, demo.pass);
  };

  return (
    <main className="mx-auto max-w-5xl px-4 py-10">
      <div className="grid overflow-hidden rounded-2xl border border-surface-border bg-surface-card shadow-sm md:grid-cols-2">
        {/* Left Branding Panel */}
        <div className="flex flex-col justify-between bg-gradient-to-br from-primary-900 to-primary-700 p-8 text-white">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-accent-100">
              <ShieldCheck className="h-4 w-4 text-accent-500" />
              AcadGuard AI Portal
            </div>
            <h1 className="mt-5 text-2xl font-extrabold tracking-tight">
              Regulation-Isolated Academic Advising
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-primary-100">
              Sign in with your University Registration Number or Exam Branch
              administrator email to access verified regulations and active
              circulars.
            </p>
          </div>

          <div className="mt-6">
            <CohortPreviewPanel
              regulation={previewCohort?.valid ? previewCohort.regulation : null}
              entryType={previewCohort?.valid ? previewCohort.entry_type : null}
            />
          </div>

          <div className="mt-6 space-y-2.5 rounded-xl bg-white/10 p-4 text-xs text-primary-100">
            <div className="flex items-center gap-2 font-semibold text-white">
              <Lock className="h-4 w-4 text-accent-500" />
              Two-Gate Verification Active
            </div>
            <p>
              Gate 1 locks queries to your cohort regulation. Gate 2 prunes
              superseded clauses before generating any answer.
            </p>
          </div>
        </div>

        {/* Right Form Panel */}
        <div className="p-7 md:p-8">
          <div className="flex items-center gap-2 text-primary-700">
            <KeyRound className="h-5 w-5" />
            <h2 className="text-xl font-bold text-ink-primary">Sign In</h2>
          </div>
          <p className="mt-1 text-xs text-ink-secondary">
            Enter your Regd. No. (e.g., 23FE1A0542) or Admin email.
          </p>

          {error && (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="login-identifier"
                className="block text-xs font-semibold text-ink-secondary"
              >
                Regd. No. / Admin Email
              </label>
              <input
                id="login-identifier"
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="23FE1A0542 or admin@college.edu"
                className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 text-sm focus:border-primary-500 focus:outline-none"
              />
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block text-xs font-semibold text-ink-secondary"
              >
                Password
              </label>
              <input
                id="login-password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 text-sm focus:border-primary-500 focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-primary-600 py-2.5 text-sm font-semibold text-white hover:bg-primary-700 disabled:opacity-60"
            >
              {submitting ? "Signing in..." : "Sign In"}
            </button>
          </form>

          {/* 1-Click Demo Login Buttons */}
          <div className="mt-6 border-t border-surface-border pt-4">
            <p className="flex items-center gap-1.5 text-xs font-semibold text-ink-muted">
              <Sparkles className="h-3.5 w-3.5 text-accent-600" />
              1-Click Demo Login
            </p>
            <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
              {DEMO_USERS.map((demo) => (
                <button
                  key={demo.id}
                  type="button"
                  disabled={submitting}
                  onClick={() => handleDemoLogin(demo)}
                  className="flex flex-col items-start rounded-lg border border-surface-border bg-surface-subtle p-2.5 text-left transition hover:border-primary-500 hover:bg-primary-50 disabled:opacity-60"
                >
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${demo.badge}`}
                  >
                    {demo.label}
                  </span>
                  <span className="mt-1 truncate font-mono text-[11px] font-medium text-ink-secondary">
                    {demo.sub}
                  </span>
                </button>
              ))}
            </div>
          </div>

          <p className="mt-5 text-center text-xs text-ink-secondary">
            New student?{" "}
            <Link
              to="/signup"
              className="font-semibold text-primary-600 hover:underline"
            >
              Register with Regd. No.
            </Link>
          </p>
        </div>
      </div>
    </main>
  );
}
