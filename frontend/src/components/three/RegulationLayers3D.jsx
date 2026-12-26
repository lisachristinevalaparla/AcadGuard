import { useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Html, OrbitControls } from "@react-three/drei";
import { usePageVisible } from "./ThreeGuardrails";

const LAYERS = [
  { id: "R16", color: "#0891b2", y: -1.3, label: "R16 (2016)" },
  { id: "R19", color: "#64748b", y: -0.65, label: "R19 (2019)" },
  { id: "R20", color: "#d97706", y: 0.0, label: "R20 (2020-22)" },
  { id: "R23", color: "#2563eb", y: 0.65, label: "R23 (2023-25)" },
  { id: "R26", color: "#0d9488", y: 1.3, label: "R26 (coming soon)" },
];

function HeroScene({ selectedReg, onSelectReg, scrollProgress }) {
  const groupRef = useRef();
  const gate1Ref = useRef();
  const gate2Ref = useRef();

  useFrame((state) => {
    const t = state.clock.getElapsedTime();
    if (groupRef.current) {
      groupRef.current.rotation.y = t * 0.14 + scrollProgress * 1.4;
      groupRef.current.position.y = Math.sin(t * 0.8) * 0.06 - scrollProgress * 0.3;
    }
    if (gate1Ref.current) {
      gate1Ref.current.rotation.z = t * 0.25;
    }
    if (gate2Ref.current) {
      gate2Ref.current.rotation.z = -t * 0.25;
    }
  });

  return (
    <>
      <ambientLight intensity={0.8} />
      <directionalLight position={[4, 6, 5]} intensity={1.1} />
      <group ref={groupRef}>
        {LAYERS.map((layer) => {
          const isSelected = selectedReg === layer.id;
          return (
            <mesh
              key={layer.id}
              position={[0, layer.y, 0]}
              scale={isSelected ? [1.12, 1.15, 1.12] : [1, 1, 1]}
              onClick={(e) => {
                e.stopPropagation();
                onSelectReg(layer.id);
              }}
            >
              <boxGeometry args={[2.6, 0.22, 1.7]} />
              <meshStandardMaterial
                color={layer.color}
                transparent
                opacity={isSelected ? 0.95 : 0.62}
                roughness={0.25}
                metalness={0.1}
              />
              <Html position={[1.48, 0, 0]} center distanceFactor={8}>
                <button
                  type="button"
                  onClick={() => onSelectReg(layer.id)}
                  className={`whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-bold shadow-sm transition ${
                    isSelected
                      ? "bg-white text-slate-900 ring-2 ring-indigo-500"
                      : "bg-slate-900/80 text-white"
                  }`}
                >
                  {layer.id === "R26" ? "R26 · Soon" : layer.id}
                </button>
              </Html>
            </mesh>
          );
        })}

        {/* Gate 1 Ring (Cohort Lock) */}
        <mesh ref={gate1Ref} position={[0, 0.35, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[1.95, 0.045, 12, 48]} />
          <meshStandardMaterial
            color="#6366f1"
            emissive="#4f46e5"
            emissiveIntensity={0.9}
          />
          <Html position={[-2.15, 0.25, 0]} center distanceFactor={8}>
            <span className="whitespace-nowrap rounded-full bg-indigo-600/90 px-2 py-0.5 text-[10px] font-bold text-white shadow">
              Gate 1: Cohort Lock
            </span>
          </Html>
        </mesh>

        {/* Gate 2 Ring (Supersession) */}
        <mesh ref={gate2Ref} position={[0, -0.35, 0]} rotation={[Math.PI / 2, 0, 0]}>
          <torusGeometry args={[2.15, 0.045, 12, 48]} />
          <meshStandardMaterial
            color="#14b8a6"
            emissive="#0d9488"
            emissiveIntensity={0.9}
          />
          <Html position={[2.2, -0.25, 0]} center distanceFactor={8}>
            <span className="whitespace-nowrap rounded-full bg-teal-600/90 px-2 py-0.5 text-[10px] font-bold text-white shadow">
              Gate 2: Supersession
            </span>
          </Html>
        </mesh>
      </group>
      <OrbitControls enableZoom={false} enablePan={false} />
    </>
  );
}

export default function RegulationLayers3D({
  selectedReg,
  onSelectReg,
  scrollProgress = 0,
}) {
  const visible = usePageVisible();

  return (
    <div className="h-72 w-full sm:h-80">
      <Canvas
        dpr={[1, 1.5]}
        frameloop={visible ? "always" : "never"}
        camera={{ position: [3.8, 2.2, 4.4], fov: 42 }}
      >
        <HeroScene
          selectedReg={selectedReg}
          onSelectReg={onSelectReg}
          scrollProgress={scrollProgress}
        />
      </Canvas>
    </div>
  );
}
