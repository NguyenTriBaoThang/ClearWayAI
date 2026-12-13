import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { colors, local, statusColor, yaw } from './hcmcModel';
import type { Footprints, Row, Trace, Twin, XY } from './hcmcModel';
import { VehicleAssetFactory } from './VehicleAssetFactory';

// Bake static meshes once. The same pass consolidates each vehicle prototype for instancing.
function bake(parts: THREE.Group) {
  parts.updateMatrixWorld();
  const geometries: THREE.BufferGeometry[] = [];
  parts.traverse((mesh) => {
    if (!(mesh instanceof THREE.Mesh)) return;
    const g = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry.clone();
    g.applyMatrix4(mesh.matrixWorld);
    g.deleteAttribute('uv');
    const rgb = new Float32Array(g.getAttribute('position').count * 3);
    for (let i = 0; i < rgb.length; i += 3) mesh.material.color.toArray(rgb, i);
    g.setAttribute('color', new THREE.BufferAttribute(rgb, 3));
    geometries.push(g);
  });
  const merged = mergeGeometries(geometries);
  geometries.forEach((g) => g.dispose());
  return merged;
}

export function makeMap(scene: THREE.Scene, twin: Twin, footprints: Footprints, origin: XY) {
  const { graph } = twin;
  const parts = new THREE.Group();
  const cube = new THREE.BoxGeometry();
  const materials = new Map<string, THREE.MeshBasicMaterial>();
  function add(geometry: THREE.BufferGeometry, color: string) {
    if (!materials.has(color)) materials.set(color, new THREE.MeshBasicMaterial({ color }));
    const part = new THREE.Mesh(geometry, materials.get(color));
    parts.add(part);
    return part;
  }
  function box(p: XY, color: string, w: number, h: number, d: number, y: number, angle = 0) {
    const part = add(cube, color);
    part.position.set(p[0], y, p[1]);
    part.scale.set(w, h, d);
    part.rotation.y = angle;
  }
  function polygon(ring: XY[], height: number, color: string) {
    const path = new THREE.Shape(
      ring.map((p) => {
        const [x, z] = local(p, origin);
        return new THREE.Vector2(x, -z);
      }),
    );
    const extrude = new THREE.ExtrudeGeometry(path, { depth: height, bevelEnabled: false });
    add(extrude, color).rotation.x = -Math.PI / 2;
  }
  for (const b of footprints.buildings) {
    // A uniform illustrative extrusion avoids implying surveyed heights.
    polygon(b.ring, 8, ['#234165', '#223b5a', '#294868'][Number(b.id) % 3]);
  }
  const asphalt = '#405774';
  graph.junctions.forEach((j) => polygon(j, 0.06, asphalt));
  function segments(points: XY[], place: (p: XY, angle: number, length: number) => void) {
    for (let i = 1; i < points.length; i++) {
      const [x, z] = local(points[i - 1], origin);
      const [x2, z2] = local(points[i], origin);
      const length = Math.hypot(x2 - x, z2 - z);
      if (length > 0.01) place([(x + x2) / 2, (z + z2) / 2], Math.atan2(x2 - x, z2 - z), length);
    }
  }
  for (const lane of graph.lanes) {
    segments(lane.shape, (p, a, len) => {
      if (lane.kind === 'crossing') {
        for (let d = -len / 2 + 0.4; d < len / 2; d += 0.85)
          box([p[0] + d * Math.sin(a), p[1] + d * Math.cos(a)], '#bdccdc', lane.width, 0.04, 0.4, 0.16, a);
      } else if (lane.kind === 'walk') {
        box(p, '#627892', lane.width, 0.12, len + 0.1, 0.06, a);
      } else {
        box(p, asphalt, lane.width + 0.08, 0.06, len + 0.15, 0.03, a);
        for (let d = -len / 2 + 1; d < len / 2 - 1; d += 5) {
          const dx = 1.55 * Math.cos(a) + d * Math.sin(a),
            dz = -1.55 * Math.sin(a) + d * Math.cos(a);
          box([p[0] + dx, p[1] + dz], '#91a7bf', 0.12, 0.025, 2, 0.085, a);
        }
      }
    });
  }
  const route = graph.route.flatMap((edge) => edge.shape);
  segments(route, (p, a, len) => {
    box(p, '#007ba4', 2.25, 0.03, len + 0.16, 0.21, a);
    box(p, colors.Route, 1.18, 0.04, len + 0.15, 0.26, a);
    for (let d = -len / 2 + 9; d < len / 2 - 3; d += 24) {
      for (const sign of [-1, 1]) {
        const dx = d * Math.sin(a) + sign * 0.55 * Math.cos(a),
          dz = d * Math.cos(a) - sign * 0.55 * Math.sin(a);
        box([p[0] + dx, p[1] + dz], '#efffff', 0.38, 0.04, 2, 0.3, a - sign * 0.65);
      }
    }
  });
  function ring(p: XY, radius: number, color: string) {
    const [x, z] = local(p, origin);
    const line = add(new THREE.RingGeometry(radius - 1.1, radius, 36), color);
    line.position.set(x, 0.36, z);
    line.rotation.x = -Math.PI / 2;
  }
  const readiness = graph.nodes.map((node) => {
    const marker = new THREE.Mesh(
      new THREE.RingGeometry(9.9, 11, 36),
      new THREE.MeshBasicMaterial({ color: colors.Unknown }),
    );
    const [x, z] = local(node.center, origin);
    marker.position.set(x, 0.36, z);
    marker.rotation.x = -Math.PI / 2;
    scene.add(marker);
    return { marker, history: twin.readiness?.[node.id] ?? [] };
  });
  for (const node of graph.nodes) {
    ring(node.gate, 4, colors.Unknown);
    ring(node.exit, 4, '#aabfd5');
    for (const p of [node.gate, node.exit]) box(local(p, origin), '#d8e6f8', 0.5, 6, 0.5, 3);
  }
  ring(graph.stops.scene, 12, '#cf9eff');
  ring(graph.stops.hospital, 12, '#f4f8ff');
  const city = new THREE.Mesh(bake(parts), new THREE.MeshLambertMaterial({ vertexColors: true }));
  scene.add(city);
  parts.children.forEach((obj) => (obj as THREE.Mesh).geometry.dispose());
  materials.forEach((material) => material.dispose());
  return (seconds: number) => {
    for (const { marker, history } of readiness) {
      const latest = history.reduce<(typeof history)[number] | undefined>(
        (prev, row) => (row.observed <= seconds && (!prev || row.observed > prev.observed) ? row : prev),
        undefined,
      );
      marker.material.color.set(statusColor(latest, seconds));
    }
  };
}

export function makeFleet(scene: THREE.Scene, trace: Trace, origin: XY) {
  const factory = new VehicleAssetFactory();
  const models = {
    car: factory.createPassengerCar('car', 0x9fd6ff),
    motorcycle: factory.createMotorcycle('bike', 0xffd981),
    bus: factory.createBus('bus', 0x8b9ffe),
    ambulance: factory.createEmergencyAmbulance('ev'),
  };
  const meshes = new Map<string, THREE.InstancedMesh>();
  for (const [type, bundle] of Object.entries(models)) {
    const geometry = bake(bundle.group);
    geometry.computeBoundingBox();
    const bounds = geometry.boundingBox!;
    // SUMO reports the front bumper. Scale along +Z to the demand file's length.
    const length = { car: 4.6, motorcycle: 1.9, bus: 11, ambulance: 6.5 }[type]!;
    geometry.translate(0, -bounds.min.y, -bounds.max.z);
    geometry.scale(1, 1, length / (bounds.max.z - bounds.min.z));
    const mesh = new THREE.InstancedMesh(
      geometry,
      new THREE.MeshLambertMaterial({ vertexColors: true }),
      trace.fleet.filter((t) => t === type).length,
    );
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    mesh.frustumCulled = false;
    scene.add(mesh);
    meshes.set(type, mesh);
  }
  factory.dispose();
  const transform = new THREE.Object3D();
  return (rows: Row[]) => {
    meshes.forEach((m) => {
      m.count = 0;
    });
    for (const [id, x, y, angle] of rows) {
      const mesh = meshes.get(trace.fleet[id])!;
      const [east, south] = local([x, y], origin);
      transform.position.set(east, 0.34, south);
      transform.rotation.y = yaw(angle);
      transform.updateMatrix();
      mesh.setMatrixAt(mesh.count++, transform.matrix);
    }
    meshes.forEach((m) => {
      m.instanceMatrix.needsUpdate = true;
    });
  };
}
