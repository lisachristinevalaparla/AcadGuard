import { Link, useNavigate } from "react-router-dom";
import { ShieldCheck, LogOut, Sparkles, UserCircle2 } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useMotionPreference } from "./three/ThreeGuardrails";

const REG_BADGE_COLORS = {
  R16: "bg-reg-r16 text-white",
  R19: "bg-reg-r19 text-white",
  R20: "bg-reg-r20 text-white",
  R23: "bg-reg-r23 text-white",
  R26: "bg-reg-r26 text-white",
};

export default function Navbar() {
  const { user, logout } = useAuth();
  const { reduceMotion, toggleReduceMotion } = useMotionPreference();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const displayId = user?.regd_no || user?.email;
  const reg = user?.regulation;
  const badgeClass =
    REG_BADGE_COLORS[reg] || "bg-primary-600 text-white";

  return (
    <header className="sticky top-0 z-30 border-b border-surface-border bg-surface-card/95 backdrop-blur">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
        <Link to="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary-700 text-white">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <span className="text-base font-bold tracking-tight text-ink-primary">
              AcadGuard AI
            </span>
            <p className="text-[11px] text-ink-muted">
              Two-Gate Academic Regulation Portal
            </p>
          </div>
        </Link>

        <nav className="flex items-center gap-2 sm:gap-3">
          <button
            type="button"
            onClick={toggleReduceMotion}
            aria-pressed={reduceMotion}
            title="Toggle 3D / motion effects"
            className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${
              reduceMotion
                ? "border-amber-300 bg-amber-50 text-amber-800"
                : "border-surface-border bg-surface-subtle text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <Sparkles className="h-3 w-3" />
            <span className="hidden sm:inline">
              {reduceMotion ? "Motion: Reduced" : "Reduce motion"}
            </span>
          </button>
          {!user ? (
            <>
              <Link
                to="/login"
                className="rounded-lg px-3 py-1.5 text-sm font-medium text-ink-secondary hover:bg-surface-subtle"
              >
                Sign In
              </Link>
              <Link
                to="/signup"
                className="rounded-lg bg-primary-600 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-primary-700"
              >
                Student Signup
              </Link>
            </>
          ) : (
            <div className="flex items-center gap-2">
              {(user.role === "faculty" ||
                user.role === "hod" ||
                user.role === "admin") && (
                <Link
                  to="/staff"
                  className="rounded-lg px-2.5 py-1.5 text-xs font-semibold text-ink-secondary hover:bg-surface-subtle"
                >
                  Staff Portal
                </Link>
              )}
              {(user.role === "hod" || user.role === "admin") && (
                <Link
                  to="/analytics"
                  className="rounded-lg px-2.5 py-1.5 text-xs font-semibold text-ink-secondary hover:bg-surface-subtle"
                >
                  Analytics
                </Link>
              )}
              {user.role === "admin" && (
                <Link
                  to="/admin"
                  className="rounded-lg px-2.5 py-1.5 text-xs font-semibold text-ink-secondary hover:bg-surface-subtle"
                >
                  Admin KB
                </Link>
              )}
              <Link
                to={
                  user.role === "admin"
                    ? "/admin"
                    : user.role === "faculty" || user.role === "hod"
                    ? "/staff"
                    : "/dashboard"
                }
                className="flex items-center gap-2 rounded-lg bg-surface-subtle px-3 py-1.5 text-xs font-semibold text-ink-primary hover:bg-primary-50"
              >
                <UserCircle2 className="h-4 w-4 text-primary-600" />
                <span>{displayId}</span>
                <span className="rounded bg-primary-100 px-1.5 py-0.5 text-[10px] font-bold uppercase text-primary-700">
                  {user.role}
                </span>
                {reg && (
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${badgeClass}`}
                  >
                    {reg}
                  </span>
                )}
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="flex items-center gap-1 rounded-lg border border-surface-border px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:bg-surface-subtle"
              >
                <LogOut className="h-3.5 w-3.5" />
                Logout
              </button>
            </div>
          )}
        </nav>
      </div>
    </header>
  );
}
