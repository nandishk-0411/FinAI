import { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Edges, PresentationControls } from "@react-three/drei";
import * as THREE from "three";

/** One calm, slowly spinning stack of translucent pages inside a privacy-shield frame. */
function Scene({ still }: { still: boolean }) {
  const group = useRef<THREE.Group>(null);
  useFrame((_, dt) => { if (!still && group.current) group.current.rotation.y += dt * 0.18; });
  const shield = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(0, 1.75); s.bezierCurveTo(0.9, 1.6, 1.45, 1.5, 1.45, 1.5);
    s.lineTo(1.45, 0.2); s.bezierCurveTo(1.45, -0.9, 0.7, -1.6, 0, -1.9);
    s.bezierCurveTo(-0.7, -1.6, -1.45, -0.9, -1.45, 0.2);
    s.lineTo(-1.45, 1.5); s.bezierCurveTo(-1.45, 1.5, -0.9, 1.6, 0, 1.75);
    return new THREE.ExtrudeGeometry(s, { depth: 0.08, bevelEnabled: false });
  }, []);
  return (
    <PresentationControls global snap polar={[-0.25, 0.25]} azimuth={[-0.9, 0.9]}>
      <group ref={group} rotation={[0.08, -0.5, 0]}>
        {[0, 1, 2, 3, 4].map((i) => (
          <group key={i} position={[i * 0.04 - 0.08, i * 0.03, -0.3 + i * 0.16]} rotation={[0, 0, (i - 2) * 0.035]}>
            <mesh>
              <boxGeometry args={[1.5, 2, 0.015]} />
              <meshStandardMaterial color="#0B1626" emissive="#0A6C8C" emissiveIntensity={0.35 + i * 0.12} transparent opacity={0.5 + i * 0.1} roughness={0.25} metalness={0.4} />
              <Edges color="#00D5FF" />
            </mesh>
            {[0.6, 0.3, 0, -0.3, -0.6].map((y, k) => (
              <mesh key={k} position={[-0.1 + (k === 4 ? -0.2 : 0), y, 0.012]}>
                <boxGeometry args={[k === 4 ? 0.7 : 1.05, 0.06, 0.004]} />
                <meshBasicMaterial color={k === 1 ? "#00D5FF" : "#5E86B8"} transparent opacity={k === 1 ? 1 : 0.55} />
              </mesh>
            ))}
          </group>
        ))}
        <mesh geometry={shield} position={[0, 0.1, 0.45]} scale={1.15}>
          <meshStandardMaterial color="#168BFF" transparent opacity={0.12} />
          <Edges color="#168BFF" />
        </mesh>
      </group>
    </PresentationControls>
  );
}

export default function Hero3D({ still }: { still: boolean }) {
  // Stop rendering while the hero is scrolled out of view.
  const box = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(true);
  useEffect(() => {
    const el = box.current; if (!el) return;
    const io = new IntersectionObserver(([e]) => setSeen(e.isIntersecting));
    io.observe(el); return () => io.disconnect();
  }, []);
  return (
    <div ref={box} style={{ width: "100%", height: "100%" }}>
    <Canvas camera={{ position: [0, 0, 10.4], fov: 38 }} dpr={[1, 1.4]} gl={{ antialias: true, alpha: true, powerPreference: "low-power" }} frameloop={still || !seen ? "demand" : "always"}>
      <ambientLight intensity={0.5} />
      <directionalLight position={[3, 4, 5]} intensity={1.2} color="#CFEFFF" />
      <pointLight position={[-3, -2, 3]} intensity={14} color="#00D5FF" />
      <Scene still={still} />
    </Canvas>
    </div>
  );
}
