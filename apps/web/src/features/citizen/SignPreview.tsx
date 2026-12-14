import { useLayoutEffect, useRef } from 'react';
import * as THREE from 'three';
import { networkBoard, VMSOverheadGantryMesh } from '../digital-twin/VMSOverheadGantryMesh';
import { advisoryVersion, type Advisory, type Zone } from '../corridor/networkFeed';
import { useTranslation } from '@/i18n/Language';

export function SignPreview({ zone, event, connected }: {
  zone: Zone; event?: Advisory; connected: boolean;
}) {
  const tr = useTranslation();
  const host = useRef<HTMLDivElement>(null);
  const update = useRef<(event: Advisory | undefined, connected: boolean) => void>();
  useLayoutEffect(() => {
    const el = host.current!;
    const sign = new VMSOverheadGantryMesh('VMS-' + zone.slice(-1).toUpperCase(), zone, 0, 6);
    const scene = new THREE.Scene();
    scene.add(sign.group, new THREE.HemisphereLight(0xffffff, 0x7386a2, 2.5));
    const camera = new THREE.PerspectiveCamera(18, 3, 0.1, 40);
    camera.position.set(-10.7, 5, 1.2);
    camera.lookAt(0, 6.2, 0);
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('webgl2', { antialias: true, alpha: true });
    const renderer = context ? new THREE.WebGLRenderer({ canvas, context, alpha: true }) : null;
    renderer?.setSize(1200, 400, false);
    const surface = renderer ? canvas : sign.displayCanvas;
    el.dataset.renderer = renderer ? '3D' : '2D';
    el.appendChild(surface);
    update.current = (message, online) => {
      const board = networkBoard(sign, message, online);
      sign.updateAdvisory(board, performance.now() / 1000);
      renderer?.render(scene, camera);
      surface.dataset.board = board.board_id;
    };
    return () => {
      update.current = undefined;
      surface.remove();
      sign.dispose();
      renderer?.dispose();
      renderer?.forceContextLoss();
    };
  }, [zone]);
  useLayoutEffect(() => {
    update.current?.(event, connected);
  }, [zone, event, connected]);

  return <div className="ca-sign" ref={host} role="img"
    aria-label={tr('Simulated road sign') + ' ' + (event ? advisoryVersion(event) : '—')} />;
}
