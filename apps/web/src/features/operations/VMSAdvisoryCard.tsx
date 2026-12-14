import { useTranslation } from '@/i18n/Language';
import React from 'react';
import { PanelFrame } from '../../components/PanelFrame';
import { advisoryVersion, boardEvent, zones } from '../corridor/networkFeed';
import { useNetworkAdvisories } from '../corridor/useNetworkAdvisories';
export type { VMSBoardStatusInput as VMSBoardItem } from '../digital-twin/VMSOverheadGantryMesh';

export interface VMSAdvisoryCardProps {
  activeMissionId?: string | null;
  corridorPreempted?: boolean;
}

export const VMSAdvisoryCard: React.FC<VMSAdvisoryCardProps> = () => {
  const tr = useTranslation();
  const { events, connected } = useNetworkAdvisories(zones.join(','));
  return <PanelFrame title={tr('Variable message signs')} badge="V2X simulator">
    <dl className="vms-board-list">{zones.map(zone => {
      const event = boardEvent(events, zone);
      return <div key={zone}>
        <dt>VMS-{zone.slice(-1).toUpperCase()} {event && advisoryVersion(event)}</dt>
        <dd>{event ? tr(event.message) : connected ? tr('No current advisory') : tr('Feed unavailable')}</dd>
        {event?.alternative_link && <dd>{tr('Cân nhắc đường')} {tr(event.alternative_link.name)}.</dd>}
      </div>;
    })}</dl>
  </PanelFrame>;
};
