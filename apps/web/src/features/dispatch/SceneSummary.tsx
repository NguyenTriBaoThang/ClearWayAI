import { useTranslation } from '@/i18n/Language';
import { MapPin } from 'lucide-react';
import { clock, seconds, words, type Snapshot } from './protocol';

export function SceneSummary({ data, stale }: { data: Snapshot; stale: boolean }) {
  const tr = useTranslation();
  const zone = data.plan.scene_zone;
  const stamp = (value: number | null) => value === null ? '—' : clock(value);
  const leg = (index: number, label: string) => {
    const metrics = zone.legs[index];
    return (
      <div>
        <small>{tr(label)}</small>
        <b>{metrics.travel_s === null ? '—' : tr(seconds(metrics.travel_s))}</b>
        <span>{stamp(metrics.departed_at)} → {stamp(metrics.arrived_at)}</span>
        <small>{tr('Reroutes ·')} {tr(metrics.reroutes ?? '—')}</small>
      </div>
    );
  };
  return (
    <section className="dc-panel dc-scene">
      <div className="dc-line">
        <h2><MapPin size={17} /> {tr('Scene stop')}</h2>
        <span className="dc-warn">{zone.stop.mock_permitted ? tr('Mock bay') : tr('Access unverified')} · {zone.stop.radius_m} m · {stale ? tr('stale') : tr(words(zone.fix))}</span>
      </div>
      <div className="dc-window-values">
        {leg(0, '01 · To scene')}
        <div>
          <small>{tr('On scene')}</small>
          <b>{zone.dwell_s === null || stale ? '—' : seconds(zone.dwell_s)}</b>
          {zone.pickup_at !== null ? tr('Pickup · ') + stamp(zone.pickup_at) :
            data.mission.status === 'ON_SCENE' && data.mission.hospital ? tr('Awaiting confirmation') : tr('No pickup recorded')}
        </div>
        {data.mission.hospital && leg(1, '02 · To hospital')}
      </div>
      <div className="dc-access">
        {(['approach', 'egress'] as const).map((role) => (
          <div key={role}>
            <strong>{role === 'approach' ? tr('Approach') : tr('Egress')}</strong>
            {zone[role].map((id) => {
              const active = !stale && data.plan.status === 'TRACKING' && zone.route_access.includes(id);
              return <span key={id} className={active ? 'dc-key' : ''}>{id}{active && tr(' · route')}</span>;
            })}
            {!zone[role].length && <span className="dc-warn">{tr('No usable link')}</span>}
          </div>
        ))}
      </div>
      <small>{tr('Simulation ·')} {clock(data.as_of)} {tr('· Keep pedestrian and rescue access open. Times use the exercise clock.')}</small>
    </section>
  );
}
