import { useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, OrbitControls } from "@react-three/drei";
import { usePageVisible } from "./ThreeGuardrails";

const COHORT_LAYERS = [
  { id: "R16", color: "#0891b2", y: -1.1 },
  { id: "R19", color: "#64748b", y: -0.55 },
  { id: "R20", color: "#d97706", y: 0.0 },
  { id: "R23", color: "#2563eb", y: 0.55 },
  { id: "R26", color: "#0d9488", y: 1.1 },
];

function CohortScene({ regulation, entryType }) {
  const groupRef = useRef();
  const targetRot = regulation
    ? COHORT_LAYERS.findIndex((l) => l.id === regulation) * 0.45
    : 0;

  useFrame((state, delta) => {
    if (!groupRef.current) return;
    if (regulation) {
      groupRef.current.rotation.y += (targetRot - groupRef.current.rotation.y) * Math.min(1, delta * 4);
    } else {
      groupRef.current.rotation.y = state.clock.getElapsedTime() * 0.25;
    }
  });

  return (
    <>
      <ambientLight intensity={0.85} />
      <directionalLight position={[3, 5, 4]} intensity={1.0} />
      <group ref={groupRef}>
        {COHORT_LAYERS.map((layer) => {
          const active = regulation === layer.id;
          return (
            <mesh
              key={layer.id}
              position={[0, layer.y, 0]}
              scale={active ? [1.18, 1.25, 1.18] : [0.95, 1, 0.95]}
            >
              <boxGeometry args={[2.1, 0.3, 1.4]} />
              <meshStandardMaterial
                color={layer.color}
                emissive={active ? layer.color : "#000000"}
                emissiveIntensity={active ? 0.45 : 0}
                transparent
                opacity={active ? 0.98 : 0.42}
              />
              <Html position={[1.3, 0, 0]} center distanceFactor={8}>
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                    active ? "bg-white text-slate-900 shadow" : "bg-slate-800/70 text-slate-200"
                  }`}
                >
                  {layer.id}
                </span>
              </Html>
            </mesh>
          );
        })}

        {entryType === "lateral" && (
          <mesh position={[0, 0, 0]} rotation={[Math.PI / 2, 0, 0]}>
            <torusGeometry args={[1.65, 0.05, 12, 40]} />
            <meshStandardMaterial
              color="#f59e0b"
              emissive="#d97706"
              emissiveIntensity={0.9}
            />
            <Html position={[-1.7, 0.3, 0]} center distanceFactor={8}>
              <span className="whitespace-nowrap rounded-full bg-amber-500 px-2 py-0.5 text-[10px] font-bold text-slate-950 shadow">
                Lateral: Joins Year 2
              </span>
            </Html>
          </mesh>
        )}
      </group>
      <OrbitControls enableZoom={false} enablePan={false} />
    </>
  );
}

export default function CohortBeacon3D({ regulation = null, entryType = null }) {
  const visible = usePageVisible();

  return (
    <div className="h-52 w-full">
      <Canvas
        dpr={[1, 1.5]}
        frameloop={visible ? (regulation ? "demand" : "always") : "never"}
        camera={{ position: [3.2, 1.5, 3.6], fov: 42 }}
      >
        <CohortScene regulation={regulation} entryType={entryType} />
      </Canvas>
    </div>
  );
}
