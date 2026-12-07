import { useEffect, useRef } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

/** Helix curve for a compression spring. */
class HelixCurve extends THREE.Curve<THREE.Vector3> {
  constructor(private radius = 1, private height = 3.4, private turns = 8.5) { super(); }
  getPoint(t: number, target = new THREE.Vector3()) {
    // ground & closed ends: pitch flattens in the first / last 6 % of the wire
    const end = 0.06;
    const e = t < end ? (t / end) * 0.5 * end : t > 1 - end ? 1 - ((1 - t) / end) * 0.5 * end : t;
    const a = 2 * Math.PI * this.turns * t;
    return target.set(this.radius * Math.cos(a), this.height * (e - 0.5), this.radius * Math.sin(a));
  }
}

/** A fine-blanked gear segment / ratchet disc with a bore. */
function gearShape(teeth = 14, r = 0.42, depth = 0.07) {
  const s = new THREE.Shape();
  for (let i = 0; i <= teeth * 2; i++) {
    const a = (i / (teeth * 2)) * Math.PI * 2;
    const rr = i % 2 === 0 ? r : r - depth;
    const x = Math.cos(a) * rr, y = Math.sin(a) * rr;
    if (i === 0) s.moveTo(x, y); else s.lineTo(x, y);
  }
  const hole = new THREE.Path();
  hole.absarc(0, 0, r * 0.32, 0, Math.PI * 2, true);
  s.holes.push(hole);
  return s;
}

/** A stamped seat-adjuster lever with two holes. */
function leverShape() {
  const s = new THREE.Shape();
  s.moveTo(-0.55, -0.12);
  s.lineTo(0.4, -0.16);
  s.absarc(0.45, 0, 0.17, -Math.PI / 2, Math.PI / 2, false);
  s.lineTo(-0.55, 0.12);
  s.absarc(-0.55, 0, 0.12, Math.PI / 2, (3 * Math.PI) / 2, false);
  const h1 = new THREE.Path(); h1.absarc(0.45, 0, 0.07, 0, Math.PI * 2, true);
  const h2 = new THREE.Path(); h2.absarc(-0.55, 0, 0.05, 0, Math.PI * 2, true);
  s.holes.push(h1, h2);
  return s;
}

export default function Login3D({ burst }: { burst: boolean }) {
  const host = useRef<HTMLDivElement | null>(null);
  const burstRef = useRef(burst);
  burstRef.current = burst;

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      return; // no WebGL: the CSS gradient background still looks good
    }
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(el.clientWidth, el.clientHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.0;
    renderer.setClearColor(0x000000, 0);
    renderer.domElement.className = "three";
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0xeaf1f9, 0.045);
    const pmrem = new THREE.PMREMGenerator(renderer);
    const env = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environment = env;

    const camera = new THREE.PerspectiveCamera(38, el.clientWidth / el.clientHeight, 0.1, 100);
    camera.position.set(0, 0.4, 9.5);

    // ---- lights
    scene.add(new THREE.AmbientLight(0x9fb8d3, 0.6));
    const key = new THREE.DirectionalLight(0xe6f1fa, 2.2); key.position.set(4, 6, 6); scene.add(key);
    const rim = new THREE.PointLight(0x3080c3, 60, 30); rim.position.set(-5, 2, -3); scene.add(rim);
    const rim2 = new THREE.PointLight(0x8b7cf6, 25, 30); rim2.position.set(5, -3, -2); scene.add(rim2);

    // ---- hero spring
    const rig = new THREE.Group();
    rig.position.set(0, 0.1, 0);
    scene.add(rig);
    const steel = new THREE.MeshPhysicalMaterial({ color: 0xaebdcd, metalness: 1, roughness: 0.22, clearcoat: 1, clearcoatRoughness: 0.12, envMapIntensity: 1.3 });
    const spring = new THREE.Mesh(new THREE.TubeGeometry(new HelixCurve(1.05, 3.6, 8.5), 1400, 0.1, 28, false), steel);
    rig.add(spring);
    // press plates
    const plateMat = new THREE.MeshPhysicalMaterial({ color: 0x3080c3, metalness: 0.85, roughness: 0.28, clearcoat: 0.6, envMapIntensity: 1.1 });
    const plateGeo = new THREE.CylinderGeometry(1.45, 1.45, 0.14, 64);
    const top = new THREE.Mesh(plateGeo, plateMat); top.position.y = 1.95; rig.add(top);
    const bottom = new THREE.Mesh(plateGeo, plateMat); bottom.position.y = -1.95; rig.add(bottom);
    const glowRing = new THREE.Mesh(new THREE.TorusGeometry(1.55, 0.012, 8, 160), new THREE.MeshBasicMaterial({ color: 0x5bc0eb, transparent: true, opacity: 0.8 }));
    glowRing.rotation.x = Math.PI / 2; glowRing.position.y = -2.05; rig.add(glowRing);

    // second, smaller blue spring behind
    const blueSteel = new THREE.MeshPhysicalMaterial({ color: 0x3f8fd4, metalness: 0.9, roughness: 0.3, clearcoat: 1, envMapIntensity: 1.1 });
    const spring2 = new THREE.Mesh(new THREE.TubeGeometry(new HelixCurve(0.45, 2.0, 10), 900, 0.045, 16, false), blueSteel);
    spring2.position.set(-3.1, -0.4, -2.2); spring2.rotation.z = 0.5; scene.add(spring2);

    // ---- orbiting fine-blanked parts
    const partMat = new THREE.MeshPhysicalMaterial({ color: 0x9fb0c2, metalness: 1, roughness: 0.3, envMapIntensity: 1.2 });
    const extrude = { depth: 0.07, bevelEnabled: true, bevelThickness: 0.015, bevelSize: 0.012, bevelSegments: 2, curveSegments: 24 };
    const parts: { m: THREE.Mesh; r: number; s: number; y: number; ph: number; spin: THREE.Vector3 }[] = [];
    const geos = [new THREE.ExtrudeGeometry(gearShape(14), extrude), new THREE.ExtrudeGeometry(leverShape(), extrude), new THREE.ExtrudeGeometry(gearShape(22, 0.32, 0.045), extrude)];
    for (let i = 0; i < 9; i++) {
      const m = new THREE.Mesh(geos[i % geos.length], i % 3 === 1 ? blueSteel : partMat);
      const sc = 0.55 + Math.random() * 0.5;
      m.scale.setScalar(sc);
      scene.add(m);
      parts.push({ m, r: 2.3 + Math.random() * 1.6, s: (0.12 + Math.random() * 0.12) * (i % 2 ? 1 : -1), y: -1.6 + Math.random() * 3.2,
                   ph: (i / 9) * Math.PI * 2, spin: new THREE.Vector3(Math.random(), Math.random(), Math.random()).multiplyScalar(0.9) });
    }

    // ---- particles
    const N = 1600;
    const pos = new Float32Array(N * 3);
    for (let i = 0; i < N; i++) {
      const r = 5 + Math.random() * 14, th = Math.random() * Math.PI * 2, ph = Math.acos(2 * Math.random() - 1);
      pos[i * 3] = r * Math.sin(ph) * Math.cos(th); pos[i * 3 + 1] = r * Math.cos(ph) * 0.6; pos[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th) - 4;
    }
    const pg = new THREE.BufferGeometry(); pg.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const stars = new THREE.Points(pg, new THREE.PointsMaterial({ color: 0x3080c3, size: 0.03, transparent: true, opacity: 0.35, depthWrite: false }));
    scene.add(stars);

    // ---- blueprint floor
    const grid = new THREE.GridHelper(40, 60, 0x3080c3, 0xa0c5e3);
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.4;
    grid.position.y = -2.6; scene.add(grid);

    // ---- interaction
    const mouse = { x: 0, y: 0 };
    const onMove = (e: PointerEvent) => { mouse.x = (e.clientX / window.innerWidth) * 2 - 1; mouse.y = (e.clientY / window.innerHeight) * 2 - 1; };
    window.addEventListener("pointermove", onMove);
    const onResize = () => {
      if (!el.clientWidth || !el.clientHeight) return;
      renderer.setSize(el.clientWidth, el.clientHeight);
      camera.aspect = el.clientWidth / el.clientHeight; camera.updateProjectionMatrix();
    };
    window.addEventListener("resize", onResize);
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(onResize) : null;
    ro?.observe(el);

    const clock = new THREE.Clock();
    let warp = 0;
    let raf = 0;
    const speed = reduce ? 0.25 : 1;
    const loop = () => {
      const t = clock.getElapsedTime() * speed;
      if (burstRef.current) warp = Math.min(1, warp + 0.022);
      // press stroke: spring compresses rhythmically, plates follow
      const stroke = 0.5 + 0.5 * Math.sin(t * 1.7);
      const comp = 1 - 0.13 * stroke - 0.35 * warp;
      spring.scale.set(1 + 0.03 * stroke, comp, 1 + 0.03 * stroke);
      top.position.y = 1.95 * comp + 0.05;
      bottom.position.y = -1.95 * comp - 0.05;
      rig.rotation.y = t * 0.25 + warp * 3;
      rig.rotation.x = 0.12 + mouse.y * 0.08;
      (glowRing.material as THREE.MeshBasicMaterial).opacity = 0.35 + 0.45 * stroke;
      spring2.rotation.y = -t * 0.4;
      parts.forEach((p, i) => {
        const a = p.ph + t * p.s;
        p.m.position.set(Math.cos(a) * p.r + rig.position.x, p.y + Math.sin(t * 0.6 + i) * 0.25, Math.sin(a) * p.r * 0.7);
        p.m.rotation.x += 0.004 * p.spin.x * speed + warp * 0.05; p.m.rotation.y += 0.006 * p.spin.y * speed; p.m.rotation.z += 0.003 * p.spin.z * speed;
      });
      stars.rotation.y = t * 0.015;
      camera.position.x += (mouse.x * 0.6 - camera.position.x) * 0.04;
      camera.position.y += (0.4 - mouse.y * 0.35 - camera.position.y) * 0.04;
      camera.position.z = 9.5 - warp * 6.5;
      camera.lookAt(rig.position.x * 0.5, 0, 0);
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("resize", onResize);
      ro?.disconnect();
      scene.traverse((o) => {
        const m = o as THREE.Mesh;
        if (m.geometry) m.geometry.dispose();
        const mat = (m as any).material;
        if (mat) (Array.isArray(mat) ? mat : [mat]).forEach((x: THREE.Material) => x.dispose());
      });
      env.dispose(); pmrem.dispose(); renderer.dispose();
      if (renderer.domElement.parentElement === el) el.removeChild(renderer.domElement);
    };
  }, []);

  return <div ref={host} style={{ position: "absolute", inset: 0 }} aria-hidden="true" />;
}
