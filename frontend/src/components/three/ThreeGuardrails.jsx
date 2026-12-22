import { Component, createContext, useContext, useEffect, useState } from "react";

const MotionContext = createContext({
  reduceMotion: false,
  toggleReduceMotion: () => {},
  webglSupported: true,
});

function detectWebGL() {
  if (typeof window === "undefined") return true;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl"))
    );
  } catch {
    return false;
  }
}

export function MotionProvider({ children }) {
  const [reduceMotion, setReduceMotion] = useState(() => {
    if (typeof window === "undefined") return false;
    const saved = localStorage.getItem("acadguard_reduce_motion");
    if (saved !== null) return saved === "true";
    return window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches || false;
  });
  const [webglSupported] = useState(() => detectWebGL());

  const toggleReduceMotion = () => {
    setReduceMotion((prev) => {
      const next = !prev;
      localStorage.setItem("acadguard_reduce_motion", String(next));
      return next;
    });
  };

  return (
    <MotionContext.Provider
      value={{ reduceMotion, toggleReduceMotion, webglSupported }}
    >
      {children}
    </MotionContext.Provider>
  );
}

export function useMotionPreference() {
  return useContext(MotionContext);
}

export function usePageVisible() {
  const [visible, setVisible] = useState(
    typeof document === "undefined" ? true : !document.hidden
  );
  useEffect(() => {
    const onVis = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, []);
  return visible;
}

export class ThreeErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return this.props.fallback || null;
    }
    return this.props.children;
  }
}
