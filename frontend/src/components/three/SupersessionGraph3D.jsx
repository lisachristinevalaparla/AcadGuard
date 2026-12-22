import { useMemo, useState } from "react";
import { Canvas } from "@react-three/fiber";
import { Html, Line, OrbitControls } from "@react-three/drei";
import { usePageVisible } from "./ThreeGuardrails";

const REG_COLORS = {
  R16: "#0891b2",
  R19: "#64748b",
  R20: "#d97706",
  R23: "#2563eb",
  R26: "#0d9488",
};

function GraphScene({ nodes, edges, selectedId, onSelectNode, onHoverNode }) {
  const positions = useMemo(() => {
    const map = {};
    const list = Object.values(nodes || {});
    const radius = Math.max(2.1, list.length * 0.35);
    list.forEach((n, idx) => {
      const angle = (idx / Math.max(1, list.length)) * Math.PI * 2;
      const y = n.type === "circular" ? 0.9 : -0.5;
      map[n.id] = [Math.cos(angle) * radius, y, Math.sin(angle) * radius];
    });
    return map;
  }, [nodes]);

  return (
    <>
      <ambientLight intensity={0.9} />
      <directionalLight position={[4, 6, 4]} intensity={1.0} />

      {Object.values(nodes || {}).map((node) => {
        const pos = positions[node.id] || [0, 0, 0];
        const isSuperseded = node.status === "superseded";
        const isSelected = selectedId === node.id;
        const color = REG_COLORS[node.regulation] || "#4f46e5";

        return (
          <group key={node.id} position={pos}>
            <mesh
              scale={isSelected ? 1.35 : 1}
              onClick={(e) => {
                e.stopPropagation();
                onSelectNode(node);
              }}
              onPointerOver={(e) => {
                e.stopPropagation();
                onHoverNode(node);
              }}
              onPointerOut={() => onHoverNode(null)}
            >
              {node.type === "circular" ? (
                <octahedronGeometry args={[0.32, 0]} />
              ) : (
                <sphereGeometry args={[0.28, 16, 16]} />
              )}
              <meshStandardMaterial
                color={color}
                transparent
                opacity={isSuperseded ? 0.35 : 0.95}
                emissive={isSelected ? color : "#000000"}
                emissiveIntensity={isSelected ? 0.6 : 0}
              />
            </mesh>
            <Html position={[0, 0.45, 0]} center distanceFactor={9}>
              <button
                type="button"
                onClick={() => onSelectNode(node)}
                className={`whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-bold shadow ${
                  isSuperseded
                    ? "bg-slate-200 text-slate-600 line-through"
                    : "bg-slate-900/85 text-white"
                }`}
              >
                {node.id}
              </button>
            </Html>
          </group>
        );
      })}

      {(edges || []).map((edge, idx) => {
        const start = positions[edge.source];
        const end = positions[edge.target];
        if (!start || !end) return null;
        return (
          <Line
            key={`${edge.source}_${edge.target}_${idx}`}
            points={[start, end]}
            color={edge.synthetic ? "#f59e0b" : "#10b981"}
            lineWidth={2}
          />
        );
      })}

      <OrbitControls enablePan={false} />
    </>
  );
}

export default function SupersessionGraph3D({ nodes = {}, edges = [] }) {
  const visible = usePageVisible();
  const [selectedNode, setSelectedNode] = useState(null);
  const [hoveredNode, setHoveredNode] = useState(null);
  const active = hoveredNode || selectedNode;

  return (
    <div className="space-y-2">
      <div className="h-64 w-full rounded-xl border border-surface-border bg-slate-950/95">
        <Canvas
          dpr={[1, 1.5]}
          frameloop={visible ? "demand" : "never"}
          camera={{ position: [0, 2.5, 5.8], fov: 45 }}
        >
          <GraphScene
            nodes={nodes}
            edges={edges}
            selectedId={selectedNode?.id}
            onSelectNode={setSelectedNode}
            onHoverNode={setHoveredNode}
          />
        </Canvas>
      </div>

      {/* Accessible text readout for hovered/selected node */}
      <div className="rounded-lg border border-surface-border bg-surface-subtle/60 p-2.5 text-xs">
        {active ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-mono font-bold text-ink-primary">{active.id}</span>{" "}
              <span className="text-ink-secondary">— {active.title}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <span className="rounded bg-primary-100 px-1.5 py-0.5 text-[10px] font-bold text-primary-800">
                {active.regulation}
              </span>
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                  active.status === "superseded"
                    ? "bg-red-100 text-red-700"
                    : "bg-emerald-100 text-emerald-700"
                }`}
              >
                {active.status}
              </span>
            </div>
          </div>
        ) : (
          <p className="text-ink-muted">
            Click or hover any 3D node to inspect its regulation, type, and active/superseded status.
            ({Object.keys(nodes).length} nodes, {edges.length} edges)
          </p>
        )}
      </div>
    </div>
  );
}
