import { useEffect, useMemo, useRef } from "react";
import type { MutableRefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

type Props = { kind: "vault" | "seal"; progress?: MutableRefObject<number>; active: boolean; still: boolean };

const STEEL = { color: "#7D9BE8", metalness: 0.95, roughness: 0.24 };
const DEEP = new THREE.Color("#4073FF"), PALE = new THREE.Color("#E8EDF8");
const DARK = { color: "#1B2F66", metalness: 0.9, roughness: 0.34 };

/** Soft studio reflections, so the metal reads as metal without loading an HDR file. */
function Studio() {
  const { gl, scene, invalidate } = useThree();
  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl), env = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = env.texture; scene.environmentIntensity = 1.5; invalidate();
    return () => { scene.environment = null; env.dispose(); pmrem.dispose(); };
  }, [gl, scene, invalidate]);
  return null;
}

/** A vault door. Scroll turns the wheel, then swings the door open on the light inside. */
function Vault({ progress, still }: { progress?: MutableRefObject<number>; still: boolean }) {
  const all = useRef<THREE.Group>(null), door = useRef<THREE.Group>(null), wheel = useRef<THREE.Group>(null), light = useRef<THREE.MeshBasicMaterial>(null);
  useFrame(({ pointer, viewport }) => {
    const p = still ? 0.62 : progress?.current ?? 0;
    const open = THREE.MathUtils.smoothstep(p, 0.42, 0.82);
    if (wheel.current) wheel.current.rotation.z = -p * Math.PI * 5;
    if (door.current) door.current.rotation.y = -open * 1.9;
    if (light.current) light.current.color.lerpColors(DEEP, PALE, open);
    if (all.current) {
      const narrow = viewport.width < viewport.height;
      all.current.scale.setScalar((0.58 + p * 0.55) * Math.min(1, viewport.width / 3.6));
      all.current.position.y = narrow ? viewport.height * 0.08 : 0;
    }
    if (all.current && !still) {
      all.current.rotation.y += (0.42 - open * 0.42 + pointer.x * 0.18 - all.current.rotation.y) * 0.08;
      all.current.rotation.x += (-pointer.y * 0.14 - all.current.rotation.x) * 0.08;
    }
  });
  const around = (n: number, r: number) => Array.from({ length: n }, (_, i) => { const a = (i / n) * Math.PI * 2; return [Math.cos(a) * r, Math.sin(a) * r, a] as const; });
  return (
    <group ref={all} rotation={[0, 0.42, 0]}>
      <mesh><torusGeometry args={[1.62, 0.2, 32, 96]} /><meshStandardMaterial {...DARK} /></mesh>
      <mesh position={[0, 0, 0.12]}><torusGeometry args={[1.45, 0.035, 16, 96]} /><meshStandardMaterial {...STEEL} /></mesh>
      <mesh position={[0, 0, -0.16]}><circleGeometry args={[1.45, 64]} /><meshBasicMaterial ref={light} color="#4073FF" toneMapped={false} /></mesh>
      <group ref={door} position={[-1.42, 0, 0.1]}>
        <group position={[1.42, 0, 0]}>
          <mesh rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[1.4, 1.32, 0.3, 96]} /><meshStandardMaterial {...DARK} /></mesh>
          {[1.18, 0.82].map((r) => <mesh key={r} position={[0, 0, 0.16]}><torusGeometry args={[r, 0.028, 12, 96]} /><meshStandardMaterial {...STEEL} /></mesh>)}
          {around(12, 1).map(([x, y], i) => <mesh key={i} position={[x, y, 0.17]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.055, 0.055, 0.08, 20]} /><meshStandardMaterial {...STEEL} /></mesh>)}
          <group ref={wheel} position={[0, 0, 0.34]}>
            <mesh><torusGeometry args={[0.5, 0.05, 16, 64]} /><meshStandardMaterial {...STEEL} /></mesh>
            {around(3, 0.36).map(([x, y, a], i) => <mesh key={i} position={[x, y, 0]} rotation={[0, 0, a + Math.PI / 2]}><capsuleGeometry args={[0.04, 0.62, 6, 14]} /><meshStandardMaterial {...STEEL} /></mesh>)}
            <mesh rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.15, 0.18, 0.2, 32]} /><meshStandardMaterial {...STEEL} /></mesh>
          </group>
        </group>
      </group>
    </group>
  );
}

/** The closing object: a polished shield with a cut-in tick. */
function Seal({ still }: { still: boolean }) {
  const ref = useRef<THREE.Group>(null);
  const [body, tick] = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(0, 1.5); s.bezierCurveTo(0.45, 1.2, 0.9, 1.08, 1.3, 1.05); s.bezierCurveTo(1.36, -0.2, 0.95, -1.05, 0, -1.6);
    s.bezierCurveTo(-0.95, -1.05, -1.36, -0.2, -1.3, 1.05); s.bezierCurveTo(-0.9, 1.08, -0.45, 1.2, 0, 1.5);
    const t = new THREE.Shape([[-0.62, 0], [-0.4, 0.22], [-0.12, -0.08], [0.46, 0.56], [0.68, 0.34], [-0.12, -0.52]].map(([x, y]) => new THREE.Vector2(x, y)));
    return [
      new THREE.ExtrudeGeometry(s, { depth: 0.16, bevelEnabled: true, bevelThickness: 0.22, bevelSize: 0.2, bevelSegments: 5, curveSegments: 28 }).center(),
      new THREE.ExtrudeGeometry(t, { depth: 0.08, bevelEnabled: true, bevelThickness: 0.04, bevelSize: 0.03, bevelSegments: 3 }).center(),
    ];
  }, []);
  useFrame(({ clock, pointer }) => {
    if (still || !ref.current) return;
    const t = clock.elapsedTime;
    ref.current.rotation.y = Math.sin(t * 0.5) * 0.55 + pointer.x * 0.35;
    ref.current.rotation.x = Math.sin(t * 0.37) * 0.12 - pointer.y * 0.2;
    ref.current.position.y = Math.sin(t * 0.8) * 0.09;
  });
  return (
    <group ref={ref} rotation={[0.08, -0.45, 0.06]}>
      <mesh geometry={body}><meshStandardMaterial color="#D3DFFF" metalness={0.85} roughness={0.14} /></mesh>
      <mesh geometry={tick} position={[0, 0.02, 0.34]}><meshStandardMaterial color="#0A2AD8" emissive="#0A2AD8" emissiveIntensity={0.35} metalness={0.2} roughness={0.35} /></mesh>
    </group>
  );
}

export default function Object3D({ kind, progress, active, still }: Props) {
  return (
    <Canvas resize={{ offsetSize: true, scroll: false }} camera={{ position: [0, 0, 6.4], fov: 38 }} dpr={[1, 1.6]} gl={{ antialias: true, alpha: true }} frameloop={still ? "demand" : active ? "always" : "never"}>
      <Studio />
      <directionalLight position={[3, 4, 5]} intensity={2.2} color="#DCE7FF" />
      <pointLight position={[-3, -2, 3]} intensity={26} color="#2F6BFF" />
      {kind === "vault" ? <Vault progress={progress} still={still} /> : <Seal still={still} />}
    </Canvas>
  );
}
