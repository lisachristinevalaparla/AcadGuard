import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { MotionProvider } from "./components/three/ThreeGuardrails";
import Navbar from "./components/Navbar";
import HomePage from "./pages/HomePage";
import LoginPage from "./pages/LoginPage";
import SignupPage from "./pages/SignupPage";
import StudentDashboard from "./pages/StudentDashboard";
import AdminDashboard from "./pages/AdminDashboard";
import StaffDashboard from "./pages/StaffDashboard";
import AnalyticsPage from "./pages/AnalyticsPage";

function roleHome(role) {
  if (role === "admin") return "/admin";
  if (role === "faculty" || role === "hod") return "/staff";
  return "/dashboard";
}

function ProtectedRoute({ children, allowedRoles = null }) {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="py-16 text-center text-sm text-ink-muted">
        Loading session...
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return <Navigate to={roleHome(user.role)} replace />;
  }
  return children;
}

function PublicOnlyHome() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="py-16 text-center text-sm text-ink-muted">
        Loading session...
      </div>
    );
  }
  if (user) {
    return <Navigate to={roleHome(user.role)} replace />;
  }
  return <HomePage />;
}

const ROUTE_TITLES = {
  "/": "AcadGuard AI — Two-Gate Academic Portal",
  "/login": "Sign In — AcadGuard AI",
  "/signup": "Student Signup — AcadGuard AI",
  "/dashboard": "Student Portal — AcadGuard AI",
  "/staff": "Staff Portal — AcadGuard AI",
  "/analytics": "HOD Analytics — AcadGuard AI",
  "/admin": "Exam Branch Admin — AcadGuard AI",
};

function TitleSync() {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = ROUTE_TITLES[pathname] || "AcadGuard AI";
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <MotionProvider>
      <AuthProvider>
        <BrowserRouter>
          <TitleSync />
          <div className="flex min-h-screen flex-col bg-surface-canvas">
            <Navbar />
            <div className="flex-1">
              <Routes>
            <Route path="/" element={<PublicOnlyHome />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/signup" element={<SignupPage />} />
            <Route
              path="/dashboard"
              element={
                <ProtectedRoute allowedRoles={["student"]}>
                  <StudentDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="/staff"
              element={
                <ProtectedRoute allowedRoles={["faculty", "hod", "admin"]}>
                  <StaffDashboard />
                </ProtectedRoute>
              }
            />
            <Route
              path="/analytics"
              element={
                <ProtectedRoute allowedRoles={["hod", "admin"]}>
                  <AnalyticsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin"
              element={
                <ProtectedRoute allowedRoles={["admin"]}>
                  <AdminDashboard />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </div>
            <footer className="border-t border-surface-border bg-surface-card py-4 text-center text-xs text-ink-muted">
              AcadGuard AI • Two-Gate Cohort-Isolated Academic Regulation Portal • Local CPU Inference
            </footer>
          </div>
        </BrowserRouter>
      </AuthProvider>
    </MotionProvider>
  );
}
