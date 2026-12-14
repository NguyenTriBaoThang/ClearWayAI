import * as THREE from 'three';
import { bake } from './bakeGeometry';
import { colors, local, statusColor, yaw, signalAt, lodFor } from './hcmcModel';
import type { Footprints, Row, Trace, Twin, XY } from './hcmcModel';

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
  const canopy = new THREE.IcosahedronGeometry(1, 0);
  for (const lane of graph.lanes) {
    segments(lane.shape, (p, a, len) => {
      if (lane.kind === 'crossing') {
        for (let d = -len / 2 + 0.4; d < len / 2; d += 0.85)
          box([p[0] + d * Math.sin(a), p[1] + d * Math.cos(a)], '#bdccdc', lane.width, 0.04, 0.4, 0.16, a);
      } else if (lane.kind === 'walk') {
        box(p, '#627892', lane.width, 0.12, len + 0.1, 0.06, a);
        // Decorative planting along the sidewalk, kept clear of junctions.
        for (let d = 10 - len / 2; d < len / 2 - 7; d += 17) {
          const x = p[0] + d * Math.sin(a), z = p[1] + d * Math.cos(a);
          box([x, z], '#6a5646', 0.26, 3, 0.26, 1.6);
          const crown = add(canopy, '#247166');
          crown.position.set(x, 4, z);
          crown.scale.set(1.8, 2.4, 1.8);
          crown.rotation.y = d;
        }
      } else {
        box(p, asphalt, lane.width + 0.08, 0.06, len + 0.15, 0.03, a);
        for (let d = -len / 2 + 1; d < len / 2 - 1; d += 5) {
          const dx = lane.width / 2 * Math.cos(a) + d * Math.sin(a),
            dz = -lane.width / 2 * Math.sin(a) + d * Math.cos(a);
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
  const lanes = new Map(graph.lanes.map(lane => [lane.id, lane]));
  const heads = graph.nodes.flatMap(node => node.approaches.map(approach => {
    // SUMO orders lanes from the driver's right. The stop line follows each
    // lane's own end tangent, including skewed feeders.
    const stops = approach.lanes.map(id => {
      const lane = lanes.get(id)!;
      const end = lane.shape.length - 1;
      const [x, z] = local(lane.shape[end], origin);
      const [px, pz] = local(lane.shape[end - 1], origin);
      const a = Math.atan2(x - px, z - pz);
      box([x - 0.4 * Math.sin(a), z - 0.4 * Math.cos(a)], '#f4faff', lane.width, 0.04, 0.5, 0.32, a);
      return { x, z, a, width: lane.width };
    });
    const { x, z, a, width } = stops[0];
    const across = (distance: number): XY => [x + Math.cos(a) * distance, z - Math.sin(a) * distance];
    const curb = -width / 2 - 0.42;
    const middle = (stops.length - 1) * width / 2;
    box(across(curb), '#adbed2', 0.21, 6.5, 0.21, 3.25, a);
    box(across((middle + curb) / 2), '#adbed2', middle - curb, 0.16, 0.16, 6.4, a);
    const [hx, hz] = across(middle);
    box([hx, hz], '#10192d', 0.84, 1.9, 0.52, 5.65, a);
    return { approach, hx, hz, a };
  }));
  const bulbs = new THREE.InstancedMesh(new THREE.SphereGeometry(0.225, 10, 8),
    new THREE.MeshBasicMaterial(), heads.length * 3);
  const pose = new THREE.Matrix4();
  heads.forEach(({ hx, hz, a }, i) => {
    for (let k = 0; k < 3; k++) {
      bulbs.setMatrixAt(i * 3 + k, pose.makeTranslation(
        hx - Math.sin(a) * 0.3, 6.22 - k * 0.56, hz - Math.cos(a) * 0.3));
    }
  });
  scene.add(bulbs);
  const lit = [new THREE.Color('#ff3048'), new THREE.Color('#ffc530'), new THREE.Color('#27fc91')];
  const dark = new THREE.Color('#283549');
  const city = new THREE.Mesh(bake(parts), new THREE.MeshLambertMaterial({ vertexColors: true }));
  scene.add(city);
  parts.children.forEach((obj) => (obj as THREE.Mesh).geometry.dispose());
  materials.forEach((material) => material.dispose());
  return (seconds: number) => {
    heads.forEach(({ approach }, i) => {
      const active = signalAt(approach, seconds);
      lit.forEach((color, k) => bulbs.setColorAt(i * 3 + k, active === 'ryG'[k] ? color : dark));
    });
    if (bulbs.instanceColor) bulbs.instanceColor.needsUpdate = true;
    for (const { marker, history } of readiness) {
      const latest = history.reduce<(typeof history)[number] | undefined>(
        (prev, row) => (row.observed <= seconds && (!prev || row.observed > prev.observed) ? row : prev),
        undefined,
      );
      marker.material.color.set(statusColor(latest, seconds));
    }
  };
}

export function makeFleet(scene: THREE.Scene, trace: Trace, origin: XY, fleet: THREE.Group) {
  const meshes = new Map<string, { detail: THREE.InstancedMesh; simple: THREE.InstancedMesh }>();
  for (const type of new Set(trace.fleet)) {
    const model = fleet.getObjectByName(type);
    if (!(model instanceof THREE.Mesh)) throw Error('Missing vehicle prototype ' + type);
    const geometry = model.geometry as THREE.BufferGeometry;
    geometry.computeBoundingBox();
    const { min, max } = geometry.boundingBox!;
    const size = max.clone().sub(min);
    const block = new THREE.BoxGeometry(size.x, size.y, size.z);
    block.translate(0, size.y / 2, -size.z / 2);
    const color = { car: '#9fd6ff', motorcycle: '#ffd981', bus: '#8b9ffe', ambulance: '#ffffff' }[type];
    const instance = (shape: THREE.BufferGeometry, material: THREE.Material) => {
      const mesh = new THREE.InstancedMesh(shape, material, trace.fleet.filter(t => t === type).length);
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.frustumCulled = false;
      scene.add(mesh);
      return mesh;
    };
    meshes.set(type, {
      detail: instance(geometry, new THREE.MeshLambertMaterial({ vertexColors: true })),
      simple: instance(block, new THREE.MeshLambertMaterial({ color })),
    });
    model.material.dispose();
  }
  const transform = new THREE.Object3D();
  return (rows: Row[], camera: THREE.Vector3) => {
    meshes.forEach(({ detail, simple }) => { detail.count = simple.count = 0; });
    let detailed = 0;
    for (const [id, x, y, angle] of rows) {
      const [east, south] = local([x, y], origin);
      transform.position.set(east, 0.34, south);
      transform.rotation.y = yaw(angle);
      transform.updateMatrix();
      const level = lodFor(transform.position.distanceToSquared(camera));
      if (level === 'detail') detailed++;
      const mesh = meshes.get(trace.fleet[id])![level];
      mesh.setMatrixAt(mesh.count++, transform.matrix);
    }
    meshes.forEach(({ detail, simple }) => {
      detail.instanceMatrix.needsUpdate = simple.instanceMatrix.needsUpdate = true;
    });
    return detailed;
  };
}
