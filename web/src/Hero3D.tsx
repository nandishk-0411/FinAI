import { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import * as THREE from "three";

/** Seeded so the network looks the same on every visit. */
function network(n: number) {
  let s = 7;
  const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const pts = Array.from({ length: n }, () => {
    const r = 2.3 + rnd() * 1.5, t = rnd() * Math.PI * 2, y = (rnd() - 0.5) * 1.5;
    return new THREE.Vector3(Math.cos(t) * r, y, Math.sin(t) * r);
  });
  const lines = pts.flatMap((a, i) => pts.slice(i + 1).filter((b) => a.distanceTo(b) < 1.25).flatMap((b) => [a, b]));
  return { nodes: new THREE.BufferGeometry().setFromPoints(pts), lines: new THREE.BufferGeometry().setFromPoints(lines) };
}

/** A faceted core inside fine orbits and a slow network: the "financial intelligence" object. */
function Scene({ still }: { still: boolean }) {
  const all = useRef<THREE.Group>(null), core = useRef<THREE.Group>(null), net = useRef<THREE.Group>(null);
  const geo = useMemo(() => network(70), []);
  const facets = useMemo(() => new THREE.EdgesGeometry(new THREE.IcosahedronGeometry(1.32, 1)), []);
  // Bright pulses that travel along the network links.
  const pulses = useRef<THREE.BufferAttribute>(null);
  const start = useMemo(() => new Float32Array(16 * 3), []);
  const orbit = useRef<THREE.Group>(null);
  useFrame(({ pointer, clock }, dt) => {
    if (still || !all.current || !core.current || !net.current) return;
    core.current.rotation.y += dt * 0.08;
    core.current.scale.setScalar(1 + Math.sin(clock.elapsedTime * 1.2) * 0.025);
    orbit.current?.children.forEach((c, i) => { c.rotation.z += dt * (0.35 + i * 0.12); });
    const ends = geo.lines.attributes.position, p = pulses.current;
    if (p) {
      for (let i = 0; i < p.count; i++) {
        const t = clock.elapsedTime * 0.7 + i * 0.37, seg = ((Math.floor(t) * 7 + i * 13) % (ends.count / 2)) * 2, k = t % 1;
        p.setXYZ(i, ends.getX(seg) + (ends.getX(seg + 1) - ends.getX(seg)) * k, ends.getY(seg) + (ends.getY(seg + 1) - ends.getY(seg)) * k, ends.getZ(seg) + (ends.getZ(seg + 1) - ends.getZ(seg)) * k);
      }
      p.needsUpdate = true;
    }
    net.current.rotation.y -= dt * 0.03;
    all.current.rotation.x += (0.28 - pointer.y * 0.12 - all.current.rotation.x) * 0.04;
    all.current.rotation.y += (pointer.x * 0.2 - all.current.rotation.y) * 0.04;
  });
  return (
    <group ref={all} rotation={[0.28, 0, 0]}>
      <group ref={core}>
        <mesh>
          <icosahedronGeometry args={[1.28, 1]} />
          <meshStandardMaterial color="#8A4E22" emissive="#3A1A08" metalness={0.45} roughness={0.32} flatShading />
        </mesh>
        <lineSegments geometry={facets}><lineBasicMaterial color="#F2A442" transparent opacity={0.75} /></lineSegments>
      </group>
      {[[1.85, 1.35, 0], [2.3, 1.75, 0.5], [2.95, 1.5, -0.35]].map(([r, x, z]) => (
        <mesh key={r} rotation={[x, 0, z]}>
          <torusGeometry args={[r, 0.006, 8, 160]} />
          <meshBasicMaterial color="#A96732" transparent opacity={0.7} />
        </mesh>
      ))}
      <group ref={orbit}>
        {([[1.85, 1.35, 0], [2.3, 1.75, 0.5], [2.95, 1.5, -0.35]] as const).map(([r, x, z]) => (
          <group key={r} rotation={[x, 0, z]}>
            <mesh position={[r, 0, 0]}><sphereGeometry args={[0.055, 12, 12]} /><meshBasicMaterial color="#F1E8D9" /></mesh>
          </group>
        ))}
      </group>
      <group ref={net}>
        <points frustumCulled={false}><bufferGeometry><bufferAttribute ref={pulses} attach="attributes-position" args={[start, 3]} /></bufferGeometry><pointsMaterial color="#FFD9A0" size={0.11} transparent opacity={0.9} /></points>
        <points geometry={geo.nodes}><pointsMaterial color="#F2A442" size={0.05} /></points>
        <lineSegments geometry={geo.lines}><lineBasicMaterial color="#A96732" transparent opacity={0.3} /></lineSegments>
      </group>
    </group>
  );
}

export default function Hero3D({ active, still }: { active: boolean; still: boolean }) {
  return (
    <Canvas resize={{ offsetSize: true, scroll: false }} camera={{ position: [0, 0, 7.4], fov: 40 }} dpr={[1, 1.6]} gl={{ antialias: true, alpha: true }} frameloop={still ? "demand" : active ? "always" : "never"}>
      <ambientLight intensity={0.5} />
      <directionalLight position={[2, 4, 3]} intensity={3} color="#F2A442" />
      <pointLight position={[-3, -1, 2]} intensity={25} color="#E88F36" />
      <pointLight position={[3, -2, -1]} intensity={14} color="#F1E8D9" />
      <Scene still={still} />
    </Canvas>
  );
}
