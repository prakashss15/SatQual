import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Part } from "../types";

/**
 * Simplified parametric 3D view built from the SAME part list the calculations use (boxes in mm).
 * Not a CAD or finite-element model. Click a part to select it.
 */
export default function SatelliteModel({ parts, cg, exploded, selected, onSelect, sensors }: {
  parts: Part[]; cg: number[]; exploded: number; selected: string | null; onSelect: (id: string | null) => void;
  sensors: Record<string, string>;
}) {
  const mountRef = useRef<HTMLDivElement>(null);
  const meshes = useRef<Record<string, THREE.Mesh>>({});

  useEffect(() => {
    const el = mountRef.current!;
    const w = el.clientWidth, h = 460;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#070d1a");
    const camera = new THREE.PerspectiveCamera(40, w / h, 1, 5000);
    camera.position.set(380, -420, 330);
    camera.up.set(0, 0, 1);
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      el.innerHTML = "<p style='color:#94a3b8;padding:1rem'>WebGL is not available in this browser.</p>";
      return;
    }
    renderer.setSize(w, h);
    el.appendChild(renderer.domElement);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, 0, 150);
    controls.update();
    scene.add(new THREE.AmbientLight(0xffffff, 0.55));
    const light = new THREE.DirectionalLight(0xffffff, 0.9);
    light.position.set(300, -300, 600);
    scene.add(light);
    scene.add(new THREE.AxesHelper(80));

    // Exploded view: move each component outward from the Z axis (structure stays in place).
    meshes.current = {};
    for (const p of parts) {
      const [sx, sy, sz] = p.size_m.map((v) => v * 1000);
      let [cx, cy, cz] = p.center_m.map((v) => v * 1000);
      if (!p.structural && exploded > 0) {
        const r = Math.hypot(cx, cy) || 1;
        const dir = Math.hypot(cx, cy) < 1 ? [1, 0] : [cx / r, cy / r];
        const offset = exploded * (p.kind === "component" && Math.hypot(cx, cy) < 1 ? 90 : 60);
        cx += dir[0] * offset;
        cy += dir[1] * offset;
      }
      const geom = new THREE.BoxGeometry(sx, sy, sz);
      const mat = new THREE.MeshStandardMaterial({
        color: p.color, transparent: p.structural || p.id === "harness", opacity: p.id === "harness" ? 0.12 : p.structural ? 0.55 : 0.95,
      });
      const mesh = new THREE.Mesh(geom, mat);
      mesh.position.set(cx, cy, cz);
      mesh.userData.id = p.id;
      const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geom), new THREE.LineBasicMaterial({ color: 0x0f172a }));
      mesh.add(edges);
      scene.add(mesh);
      meshes.current[p.id] = mesh;
    }
    // Centre of gravity marker (red sphere) and sensor markers (small yellow spheres)
    const cgMesh = new THREE.Mesh(new THREE.SphereGeometry(5), new THREE.MeshBasicMaterial({ color: 0xff3355 }));
    cgMesh.position.set(cg[0] * 1000, cg[1] * 1000, cg[2] * 1000);
    scene.add(cgMesh);
    const used = new Set(Object.values(sensors));
    for (const id of used) {
      const p = parts.find((q) => q.id === id);
      if (!p) continue;
      const s = new THREE.Mesh(new THREE.SphereGeometry(2.5), new THREE.MeshBasicMaterial({ color: 0xfacc15 }));
      s.position.set(p.center_m[0] * 1000, p.center_m[1] * 1000, p.center_m[2] * 1000 + p.size_m[2] * 500 + 3);
      scene.add(s);
    }

    const ray = new THREE.Raycaster();
    const mouse = new THREE.Vector2();
    const onClick = (ev: MouseEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      mouse.set(((ev.clientX - rect.left) / rect.width) * 2 - 1, -((ev.clientY - rect.top) / rect.height) * 2 + 1);
      ray.setFromCamera(mouse, camera);
      const hit = ray.intersectObjects(Object.values(meshes.current), false)[0];
      onSelect(hit ? (hit.object.userData.id as string) : null);
    };
    renderer.domElement.addEventListener("click", onClick);
    let frame = 0;
    const animate = () => {
      frame = requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();
    return () => {
      cancelAnimationFrame(frame);
      renderer.domElement.removeEventListener("click", onClick);
      controls.dispose();
      renderer.dispose();
      el.innerHTML = "";
    };
  }, [parts, cg, exploded, sensors, onSelect]);

  // Highlight the selected part without rebuilding the scene.
  useEffect(() => {
    for (const [id, m] of Object.entries(meshes.current)) {
      (m.material as THREE.MeshStandardMaterial).emissive = new THREE.Color(id === selected ? 0x22d3ee : 0x000000);
    }
  }, [selected, parts, exploded]);

  return <div ref={mountRef} className="w-full overflow-hidden rounded-md border border-slate-700" />;
}
