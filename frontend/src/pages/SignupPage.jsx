import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertCircle, CheckCircle2, GraduationCap, UserPlus } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { CohortPreviewPanel } from "../components/three/ThreePanels";

const SUPPORTED_REGULATIONS = ["R16", "R19", "R20", "R23", "R26"];

const REG_BADGE_COLORS = {
  R16: "bg-reg-r16 text-white",
  R19: "bg-reg-r19 text-white",
  R20: "bg-reg-r20 text-white",
  R23: "bg-reg-r23 text-white",
  R26: "bg-reg-r26 text-white",
};

export default function SignupPage() {
  const [regdNo, setRegdNo] = useState("");
  const [fullName, setFullName] = useState("");
  const [regulation, setRegulation] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [detected, setDetected] = useState(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const { signup } = useAuth();
  const navigate = useNavigate();

  useEffect(() => {
    const trimmed = regdNo.trim();
    if (trimmed.length < 6) {
      setDetected(null);
      return;
    }

    const timer = setTimeout(() => {
      api
        .detectCohort(trimmed)
        .then((res) => {
          setDetected(res);
          if (res.valid && res.regulation) {
            setRegulation(res.regulation);
          }
        })
        .catch(() => setDetected(null));
    }, 250);

    return () => clearTimeout(timer);
  }, [regdNo]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!detected?.valid || !detected?.regulation) {
      setError("Please enter a valid University Regd. No. so your cohort can be detected.");
      return;
    }

    setSubmitting(true);
    try {
      await signup({
        regd_no: regdNo.trim().toUpperCase(),
        full_name: fullName.trim(),
        password,
      });
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err.message || "Signup failed. Please check your details.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="mx-auto max-w-5xl px-4 py-10">
      <div className="grid overflow-hidden rounded-2xl border border-surface-border bg-surface-card shadow-sm md:grid-cols-2">
        {/* Left Cohort Info Panel */}
        <div className="flex flex-col justify-between bg-gradient-to-br from-primary-900 to-primary-700 p-8 text-white">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-accent-100">
              <GraduationCap className="h-4 w-4 text-accent-500" />
              Automatic Cohort Detection
            </div>
            <h1 className="mt-5 text-2xl font-extrabold tracking-tight">
              Create Your Student Account
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-primary-100">
              Your regulation cohort and entry type are detected automatically
              from your University Registration Number.
            </p>
          </div>

          <div className="mt-6">
            <CohortPreviewPanel
              regulation={regulation || (detected?.valid ? detected.regulation : null)}
              entryType={detected?.valid ? detected.entry_type : null}
            />
          </div>

          <div className="mt-6 space-y-2.5 rounded-xl bg-white/10 p-4 text-xs text-primary-100">
            <p className="font-bold text-white">Regd. No. Format Guide</p>
            <p className="font-mono text-accent-100">
              YY + FE + (1A | 5A) + 4 chars
            </p>
            <ul className="space-y-1">
              <li>
                • <code className="font-mono">23FE1A0542</code> → Regular (1A) →{" "}
                <strong>R23</strong>
              </li>
              <li>
                • <code className="font-mono">24FE5A4210</code> → Lateral (5A) →{" "}
                <strong>R23</strong>
              </li>
              <li>
                • <code className="font-mono">26FE1A0501</code> → Regular (1A) →{" "}
                <strong>R26</strong>
              </li>
            </ul>
          </div>
        </div>

        {/* Right Form Panel */}
        <div className="p-7 md:p-8">
          <div className="flex items-center gap-2 text-primary-700">
            <UserPlus className="h-5 w-5" />
            <h2 className="text-xl font-bold text-ink-primary">Student Signup</h2>
          </div>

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
                htmlFor="signup-regd"
                className="block text-xs font-semibold text-ink-secondary"
              >
                University Regd. No.
              </label>
              <input
                id="signup-regd"
                type="text"
                required
                value={regdNo}
                onChange={(e) => setRegdNo(e.target.value.toUpperCase())}
                placeholder="e.g. 24FE5A4210"
                className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 font-mono text-sm uppercase focus:border-primary-500 focus:outline-none"
              />

              {detected && (
                <div
                  className={`mt-2 rounded-lg p-2.5 text-xs ${
                    detected.valid
                      ? "bg-emerald-50 text-emerald-900"
                      : "bg-amber-50 text-amber-900"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    {detected.valid ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                    ) : (
                      <AlertCircle className="h-4 w-4 shrink-0 text-amber-600" />
                    )}
                    {detected.entry_type && (
                      <span className="rounded bg-white px-2 py-0.5 text-[11px] font-bold uppercase text-ink-primary shadow-sm">
                        {detected.entry_type}
                      </span>
                    )}
                    {detected.regulation && (
                      <span
                        className={`rounded px-2 py-0.5 text-[11px] font-bold ${
                          REG_BADGE_COLORS[detected.regulation] ||
                          "bg-primary-600 text-white"
                        }`}
                      >
                        {detected.regulation}
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-[11px]">{detected.message}</p>
                  {detected.confidence === "assumed" && (
                    <p className="mt-0.5 text-[11px] font-medium text-amber-700">
                      Regulation inferred; confirm with the Exam Branch.
                    </p>
                  )}
                </div>
              )}
            </div>

            <div>
              <label
                htmlFor="signup-name"
                className="block text-xs font-semibold text-ink-secondary"
              >
                Full Name
              </label>
              <input
                id="signup-name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g. Karthik Nair"
                className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 text-sm focus:border-primary-500 focus:outline-none"
              />
            </div>

            <div className="rounded-lg border border-surface-border bg-surface-subtle/60 p-3 text-xs">
              <p className="font-semibold text-ink-secondary">
                Detected Cohort & Entry Type (Read-Only)
              </p>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <span
                  className={`rounded px-2 py-0.5 text-[11px] font-bold ${
                    REG_BADGE_COLORS[detected?.regulation] || "bg-primary-600 text-white"
                  }`}
                >
                  {detected?.valid && detected?.regulation
                    ? `${detected.regulation} · ${
                        detected.entry_type === "lateral" ? "Lateral entry" : "Regular entry"
                      }`
                    : "Enter Regd. No. above"}
                </span>
              </div>
              <p className="mt-1.5 text-[11px] text-ink-muted">
                Wrong? Ask the Exam Branch to correct your profile.
              </p>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="signup-password"
                  className="block text-xs font-semibold text-ink-secondary"
                >
                  Password
                </label>
                <input
                  id="signup-password"
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Min 6 characters"
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 text-sm focus:border-primary-500 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="signup-confirm"
                  className="block text-xs font-semibold text-ink-secondary"
                >
                  Confirm Password
                </label>
                <input
                  id="signup-confirm"
                  type="password"
                  required
                  minLength={6}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter password"
                  className="mt-1 w-full rounded-lg border border-surface-border px-3 py-2 text-sm focus:border-primary-500 focus:outline-none"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-primary-600 py-2.5 text-sm font-semibold text-white hover:bg-primary-700 disabled:opacity-60"
            >
              {submitting ? "Creating Account..." : "Create Student Account"}
            </button>
          </form>

          <p className="mt-5 text-center text-xs text-ink-secondary">
            Already registered?{" "}
            <Link
              to="/login"
              className="font-semibold text-primary-600 hover:underline"
            >
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </main>
  );
}
