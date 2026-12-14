import { createHash, createHmac, randomBytes } from 'node:crypto';

export async function feederScenario(key) {
  const apiRoot = 'http://127.0.0.1:8000';
  const base = '/api/v2/dispatch';
  const config = await (await fetch(apiRoot + base + '/console?mode=SIMULATION')).json();
  async function post(suffix, payload) {
    const path = base + '/missions' + suffix;
    const body = JSON.stringify(payload);
    const stamp = String(Math.floor(Date.now() / 1000));
    const nonce = randomBytes(16).toString('hex');
    const hash = createHash('sha256').update(body).digest('hex');
    const mac = createHmac('sha256', key).update(JSON.stringify(
      [config.instance_id, 'POST', path, hash, stamp, nonce, ''])).digest('hex');
    const response = await fetch(apiRoot + path, { method: 'POST', body, headers: {
      'Content-Type': 'application/json', 'x-dispatch-time': stamp,
      'x-dispatch-nonce': nonce, 'x-dispatch-signature': mac,
    } });
    if (!response.ok) throw Error(await response.text());
    return response.json();
  }
  const mission = await post('', { origin: { lat: 10.776889, lon: 106.700806 },
    scene: { lat: 10.762622, lon: 106.660172 } });
  const id = '/' + mission.mission_id;
  const [[x, y], [u, v]] = config.edges.e_3t2_1;
  const gps = await post(id + '/gps', { lon: x + .82 * (u - x), lat: y + .82 * (v - y), speed_kmh: 40 });
  const now = gps.plan.as_of;
  const load = { observed_at: now, queued: 3, stock: 5, arrivals_upper: 4, storage: 20,
    exit_open: true, emergency_access_clear: true };
  const submit = seq => post(id + '/plan', {
    route_id: mission.plan.route_id, route_version: mission.plan.route_version, event_seq: seq,
    source: 'SUMO', transition_s: 6, buffer_s: 3,
    edges: { e_3t2_1: { history: [{ timestamp: now, queue_length_m: 25 }],
      travel_time: { observed_at: now, seconds: 114, uncertainty_s: 2 } } },
    feeder_studies: { e_3t2_1: { approach: 'e_hv_1', feeder: 'e_conn_caothang_hv_rev',
      parallel: ['e_hv_2'], destination: 'n_choray', diversion_upper: 4, oldest_wait_s: 5,
      service_vps_lower: .5, loads: { e_conn_caothang_hv_rev: load, e_hv_2: {
        ...load, stock: seq === 1 ? 5 : 14 } } } },
  });
  return { submit, cancel: () => post(id + '/cancel', {}), id: mission.mission_id };
}
