// Deterministic presentation fixture. No signal or dispatch commands leave the browser.
export type DemoScenario = 'normal_mixed' | 'amb_emergency' | 'peak_congestion' | 'adverse_weather';
export function demoTrip(time: number, scenario: DemoScenario, enabled: boolean, blocked: boolean) {
  const speed = scenario === 'peak_congestion' ? 9 : scenario === 'adverse_weather' ? 12 : 1000 / 60;
  const active = enabled && !blocked;
  const duration = 1000 / speed;
  const elapsed = time % (duration + 10);
  const x = enabled ? Math.min(850, -150 + elapsed * speed) : -150;
  return {
    x,
    trafficFactor: scenario === 'peak_congestion' ? 0.42 : scenario === 'adverse_weather' ? 0.68 : 1,
    duration,
    elapsed,
    speed: active && x < 850 ? speed : 0,
    eta: active ? (850 - x) / speed : null,
    progress: (x + 150) / 1000,
  };
}
