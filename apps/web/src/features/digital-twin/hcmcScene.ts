import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { makeFleet, makeMap } from './hcmcMeshes';
import { local, registration, sampleFrame, yaw } from './hcmcModel';
import type { Footprints, Twin, XY } from './hcmcModel';

export type Playback = { time: number; speed: number; playing: boolean; view: string; hidden?: boolean };
export type Metrics = { time: number; cars: number; speed: number | undefined; fps: number; calls: number };

export function mountTwin(
  host: HTMLDivElement,
  twin: Twin,
  buildings: Footprints,
  fleet: THREE.Group,
  playback: Playback,
  update: (m: Metrics) => void,
  orbit: () => void,
) {
  const { graph, trace } = twin;
  const { origin } = registration(graph);
  const vector = (point: XY, h = 0) => {
    const [x, z] = local(point, origin);
    return new THREE.Vector3(x, h, z);
  };
  const world = new THREE.Scene();
  world.background = new THREE.Color('#091528');
  const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 5000);
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.domElement.setAttribute('aria-label', 'Điện Biên Phủ · SUMO 3D replay');
  host.prepend(renderer.domElement);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.minDistance = 15;
  controls.maxDistance = 3000;
  controls.maxPolarAngle = Math.PI * 0.455;
  controls.addEventListener('start', orbit);
  const sun = new THREE.DirectionalLight(0xe1f1ff, 2.05);
  sun.position.set(-350, 550, 100);
  world.add(new THREE.HemisphereLight(0xeaf6ff, 0x7182a9, 1.65), sun);
  const grid = new THREE.GridHelper(2400, 120, 0x172e46, 0x12253d);
  grid.position.y = -0.12;
  world.add(grid);
  const updateReadiness = makeMap(world, twin, buildings, origin);
  const drawFleet = makeFleet(world, trace, origin, fleet);
  const anchor = graph.route.find((e) => e.id === twin.anchor)!;
  const pinLocations: Record<string, THREE.Vector3> = {
    scene: vector(graph.stops.scene),
    hospital: vector(graph.stops.hospital),
    camera: vector(anchor.shape[Math.floor((anchor.shape.length - 1) / 2)]),
  };
  for (const node of graph.nodes) {
    pinLocations[node.id] = vector(node.center);
    pinLocations['gate' + node.id] = vector(node.gate);
    pinLocations['exit' + node.id] = vector(node.exit);
  }
  const pins = Array.from(host.querySelectorAll<HTMLElement>('[data-pin]'));
  let preset = '',
    dirty = true;
  const resize = new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = host;
    if (!w || !h) return;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    preset = '';
    dirty = true;
  });
  resize.observe(host);
  controls.addEventListener('change', () => {
    dirty = true;
  });
  let last = performance.now(),
    start = last,
    fps = 0,
    count = 0,
    lastReport = 0;
  let frame = 0,
    shownTime = -1;
  const projected = new THREE.Vector3();
  const tick = (now: number) => {
    frame = requestAnimationFrame(tick);
    const dt = Math.min(0.25, (now - last) / 1000);
    last = now;
    if (playback.hidden) {
      start = now;
      count = 0;
      dirty = true;
      return;
    }
    if (playback.playing) {
      playback.time += dt * playback.speed;
      if (playback.time >= trace.frames.length * trace.step) playback.time = 0;
    }
    const { time, view } = playback;
    if (!dirty && shownTime === time && view === preset) return;
    shownTime = time;
    updateReadiness(time);
    const rows = sampleFrame(trace, time);
    const ev = rows.find((r) => r[0] === trace.ev);
    if (ev) pinLocations.ev = vector([ev[1], ev[2]], 3);
    else delete pinLocations.ev;
    if (view === 'chase' && ev) {
      const forward = new THREE.Vector3(Math.sin(yaw(ev[3])), 0, Math.cos(yaw(ev[3])));
      camera.position.copy(pinLocations.ev).addScaledVector(forward, -30);
      camera.position.y = 17;
      controls.target.copy(pinLocations.ev).addScaledVector(forward, 7);
    } else if (view !== preset && view !== 'orbit') {
      const point = pinLocations[view];
      if (point) {
        controls.target.copy(point);
        camera.position.copy(point).add(new THREE.Vector3(48, 88, 67));
      } else {
        controls.target.set(0, 0, 0);
        const distance = Math.max(590, 1640 / camera.aspect);
        camera.position.set(0.3, 0.82, 0.49).normalize().multiplyScalar(distance);
      }
    }
    preset = view;
    controls.update();
    const detailed = drawFleet(rows, camera.position);
    renderer.domElement.dataset.detailed = String(detailed);
    renderer.render(world, camera);
    dirty = false;
    const w = host.clientWidth,
      h = host.clientHeight;
    for (const el of pins) {
      const key = el.dataset.pin!;
      const point = pinLocations[key];
      const feeder = key.startsWith('gate') || key.startsWith('exit');
      if (
        !point ||
        (feeder && view !== key.slice(4)) ||
        (view === 'chase' && (el.classList.contains('node') || camera.position.distanceTo(point) > 145))
      ) {
        el.hidden = true;
        continue;
      }
      projected.copy(point).project(camera);
      const x = ((projected.x + 1) * w) / 2,
        y = ((1 - projected.y) * h) / 2;
      const below = el.matches('.gate,.destination,.camera');
      const margin = key === 'ev' ? 34 : 58;
      el.hidden = Math.abs(projected.z) > 1 || x < margin || x > w - margin ||
        y < (below ? 4 : 65) || y > h - (below ? 66 : 4);
      if (!el.hidden) el.style.transform = `translate(${x}px,${y}px)`;
    }
    if (!playback.playing) {
      count = 0;
      start = now;
    } else count++;
    if (now - start >= 1000) {
      fps = Math.round((1000 * count) / (now - start));
      count = 0;
      start = now;
    }
    if (now - lastReport >= 120 || !playback.playing) {
      update({ time, cars: rows.length, speed: ev?.[4], fps, calls: renderer.info.render.calls });
      lastReport = now;
    }
  };
  frame = requestAnimationFrame(tick);
  return () => {
    cancelAnimationFrame(frame);
    resize.disconnect();
    controls.dispose();
    world.traverse((obj) => {
      if (obj instanceof THREE.Mesh || obj instanceof THREE.LineSegments) {
        obj.geometry.dispose();
        obj.material.dispose();
        if (obj instanceof THREE.InstancedMesh) obj.dispose();
      }
    });
    renderer.dispose();
    renderer.domElement.remove();
  };
}
