import { lazy, Suspense } from 'react';
import { useTranslation } from '@/i18n/Language';

const Replay = lazy(() => import('./HcmcTwin').then(module => ({ default: module.HcmcTwin })));

export function HcmcTwin() {
  const tr = useTranslation();
  return <Suspense fallback={<p>{tr('Loading SUMO replay…')}</p>}><Replay /></Suspense>;
}
