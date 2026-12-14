// Run with Node 22.6+ and --experimental-strip-types. No network or GPU required.
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { Scene, Mesh, MeshStandardMaterial } from 'three';
import { GLTFExporter } from 'three/examples/jsm/exporters/GLTFExporter.js';
import { VehicleAssetFactory } from '../src/features/digital-twin/VehicleAssetFactory.ts';
import { bake } from '../src/features/digital-twin/bakeGeometry.ts';

// GLTFExporter uses the browser's FileReader even for untextured binary geometry.
globalThis.FileReader ??= class {
  async readAsArrayBuffer(blob) {
    this.result = await blob.arrayBuffer();
    this.onloadend();
  }
};

const dir = new URL('../public/twin/', import.meta.url);
const read = name => readFile(new URL(name, dir));
const twin = JSON.parse(await read('hcmc.json'));
const map = JSON.parse(await read('footprints.json'));
const factory = new VehicleAssetFactory();
const fleet = new Scene();
const license = (await readFile(new URL('../../../LICENSE', import.meta.url), 'utf8')).replaceAll('\r', '');
fleet.userData = { license, source: 'ClearWay AI · VehicleAssetFactory', forward: '+Z', pivot: 'front bumper', unit: 'm' };
const models = {
  car: [factory.createPassengerCar('car', 0x9fd6ff), 1.9, 4.6],
  motorcycle: [factory.createMotorcycle('bike', 0xffd981), 0.7, 1.9],
  bus: [factory.createBus('bus', 0x8b9ffe), 2.5, 11],
  ambulance: [factory.createEmergencyAmbulance('ev'), 2.2, 6.5],
};
const material = new MeshStandardMaterial({ vertexColors: true });
for (const [name, [bundle, width, length]] of Object.entries(models)) {
  const geo = bake(bundle.group);
  geo.computeBoundingBox();
  const { min, max } = geo.boundingBox.clone();
  geo.translate(-(min.x + max.x) / 2, -min.y, -max.z);
  geo.scale(width / (max.x - min.x), 1, length / (max.z - min.z));
  const mesh = new Mesh(geo, material);
  mesh.name = name;
  fleet.add(mesh);
}
factory.dispose();
const bytes = await new GLTFExporter().parseAsync(fleet, { binary: true });
await writeFile(new URL('fleet.glb', dir), new Uint8Array(bytes));
const sha256 = async name => createHash('sha256').update(await read(name)).digest('hex');
const manifest = {
  source: twin.source, recorded: twin.recorded, mode: twin.mode, projection: twin.graph.projection,
  map: { source: map.source, retrieved: map.retrieved_utc, attribution: map.attribution, license: map.license,
    terms: 'https://www.openstreetmap.org/copyright', original_sha256: map.osm_sha256 },
  approximation: 'Uniform 8 m extrusion, trees and signal hardware are illustrative. Lanes, crossings and sidewalks follow SUMO.',
  assets: {
    'fleet.glb': { sha256: await sha256('fleet.glb'), source: fleet.userData.source, license: 'MIT',
      models: Object.keys(models), forward: '+Z', pivot: 'front bumper', unit: 'm' },
    'footprints.json': { sha256: await sha256('footprints.json'), count: map.buildings.length },
    'hcmc.json': { sha256: await sha256('hcmc.json'), network: twin.run.network_sha256,
      trace: twin.run.trace_sha256, camera: twin.camera.attribution },
  },
};
await writeFile(new URL('manifest.json', dir), JSON.stringify(manifest, null, 2) + '\n');
console.log('Exported', fleet.children.length, 'vehicle prototypes in', bytes.byteLength, 'bytes');
