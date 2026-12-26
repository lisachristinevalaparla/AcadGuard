import { lazy, Suspense } from "react";
import { ThreeErrorBoundary, useMotionPreference } from "./ThreeGuardrails";

const LazyRegulationLayers3D = lazy(() => import("./RegulationLayers3D"));
const LazyCohortBeacon3D = lazy(() => import("./CohortBeacon3D"));
const LazySupersessionGraph3D = lazy(() => import("./SupersessionGraph3D"));

const REG_DESCRIPTIONS = {
  R16: "R16 (2016-18 Batches): Legacy 10-point grading, attendance & grace-marks regulations.",
  R19: "R19 (2019 Batch): 160 credits, 50% subject + 75% aggregate attendance, 25 internal + 75 external.",
  R20: "R20 (2020-22 Batches): 40% subject + 75% aggregate attendance, 30 internal + 70 external.",
  R23: "R23 (2023-25 Batches): 160 credits, 40% subject + 75% aggregate attendance, NEP-aligned curriculum.",
  R26: "R26 (coming soon): Future cohort slot — regulation PDF has not been uploaded yet.",
};

function Hero2DFallback({ selectedReg, onSelectReg }) {
  return (
    <div className="space-y-2 rounded-xl border border-slate-700 bg-slate-900/90 p-4 text-xs text-white">
      <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-wider text-indigo-300">
        <span>Gate 1: Cohort Lock</span>
        <span>Gate 2: Supersession</span>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {["R16", "R19", "R20", "R23", "R26"].map((r) => (
          <button
            key={r}
            type="button"
            onClick={() => onSelectReg(r)}
            className={`rounded-lg border px-3 py-2 text-left font-bold transition ${
              selectedReg === r
                ? "border-indigo-400 bg-indigo-600 text-white"
                : "border-slate-700 bg-slate-800 text-slate-200 hover:border-slate-500"
            }`}
          >
            {r === "R26" ? "R26 (coming soon)" : `${r} Layer`}
          </button>
        ))}
      </div>
      <p className="text-[11px] text-slate-300">
        {REG_DESCRIPTIONS[selectedReg] || REG_DESCRIPTIONS.R23}
      </p>
    </div>
  );
}

export function HeroRegulationPanel({ selectedReg, onSelectReg, scrollProgress }) {
  const { reduceMotion, webglSupported } = useMotionPreference();
  const use3D = !reduceMotion && webglSupported;

  return (
    <div className="space-y-3">
      {use3D ? (
        <ThreeErrorBoundary
          fallback={<Hero2DFallback selectedReg={selectedReg} onSelectReg={onSelectReg} />}
        >
          <Suspense
            fallback={<Hero2DFallback selectedReg={selectedReg} onSelectReg={onSelectReg} />}
          >
            <LazyRegulationLayers3D
              selectedReg={selectedReg}
              onSelectReg={onSelectReg}
              scrollProgress={scrollProgress}
            />
          </Suspense>
        </ThreeErrorBoundary>
      ) : (
        <Hero2DFallback selectedReg={selectedReg} onSelectReg={onSelectReg} />
      )}

      {/* Always-present accessible text description */}
      <div className="rounded-lg border border-white/15 bg-white/10 px-3 py-2 text-xs text-primary-100">
        <span className="font-bold text-white">{selectedReg}:</span>{" "}
        {REG_DESCRIPTIONS[selectedReg] || REG_DESCRIPTIONS.R23}
      </div>
    </div>
  );
}

function Cohort2DFallback({ regulation, entryType }) {
  return (
    <div className="rounded-xl border border-white/15 bg-white/10 p-3 text-xs text-white">
      <div className="flex flex-wrap items-center gap-1.5">
        {["R16", "R19", "R20", "R23", "R26"].map((r) => (
          <span
            key={r}
            className={`rounded px-2 py-0.5 font-bold ${
              regulation === r
                ? "bg-white text-primary-900"
                : "bg-white/10 text-primary-200"
            }`}
          >
            {r}
          </span>
        ))}
        {entryType === "lateral" && (
          <span className="rounded-full bg-amber-400 px-2 py-0.5 text-[10px] font-bold text-slate-950">
            Lateral: Joins Year 2
          </span>
        )}
      </div>
      <p className="mt-2 text-[11px] text-primary-100">
        {regulation
          ? `Cohort locked to ${regulation} (${entryType || "regular"} entry).`
          : "Enter your Regd. No. to highlight your cohort layer."}
      </p>
    </div>
  );
}

export function CohortPreviewPanel({ regulation, entryType }) {
  const { reduceMotion, webglSupported } = useMotionPreference();
  const use3D = !reduceMotion && webglSupported;

  return (
    <div className="space-y-2">
      {use3D ? (
        <ThreeErrorBoundary
          fallback={<Cohort2DFallback regulation={regulation} entryType={entryType} />}
        >
          <Suspense
            fallback={<Cohort2DFallback regulation={regulation} entryType={entryType} />}
          >
            <LazyCohortBeacon3D regulation={regulation} entryType={entryType} />
          </Suspense>
        </ThreeErrorBoundary>
      ) : (
        <Cohort2DFallback regulation={regulation} entryType={entryType} />
      )}
      <p className="text-[11px] text-primary-100">
        {regulation
          ? `Active Cohort: ${regulation}${entryType === "lateral" ? " (Lateral — joins Year 2)" : ""}`
          : "Idle — waiting for Registration Number"}
      </p>
    </div>
  );
}

function Graph2DFallback({ nodes = {}, edges = [] }) {
  return (
    <div className="rounded-xl border border-surface-border bg-surface-subtle/60 p-3 text-xs">
      <p className="font-semibold text-ink-primary">
        Supersession Graph ({Object.keys(nodes).length} nodes, {edges.length} edges)
      </p>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {Object.values(nodes).map((n) => (
          <span
            key={n.id}
            className={`rounded px-2 py-0.5 font-mono text-[11px] font-bold ${
              n.status === "superseded"
                ? "bg-red-100 text-red-700 line-through"
                : "bg-emerald-100 text-emerald-800"
            }`}
          >
            {n.id} ({n.regulation})
          </span>
        ))}
      </div>
    </div>
  );
}

export function SupersessionGraphPanel({ nodes = {}, edges = [] }) {
  const { reduceMotion, webglSupported } = useMotionPreference();
  const use3D = !reduceMotion && webglSupported;

  if (!use3D) {
    return <Graph2DFallback nodes={nodes} edges={edges} />;
  }

  return (
    <ThreeErrorBoundary fallback={<Graph2DFallback nodes={nodes} edges={edges} />}>
      <Suspense fallback={<Graph2DFallback nodes={nodes} edges={edges} />}>
        <LazySupersessionGraph3D nodes={nodes} edges={edges} />
      </Suspense>
    </ThreeErrorBoundary>
  );
}
