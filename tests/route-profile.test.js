import { readFileSync } from 'node:fs';
import { beforeEach, expect, test } from 'vitest';

beforeEach(() => {
  document.body.innerHTML = '<figure id="route-profile"></figure>';
  window.eval(readFileSync('docs/route-profile.js', 'utf8'));
});

test('profile shows supplied heights and water markers', () => {
  const leaflet = { latLng: () => ({ distanceTo: () => 1000 }) };
  window.renderRouteProfile({ properties: { name: 'Test course' }, geometry: { coordinates: [[78, 11, 150], [78, 12, 175], [78, 13, 155]] } }, { direction: 'South loop', water_km: [1.5] }, leaflet, '#b91c3c');
  expect(document.querySelector('svg').getAttribute('aria-label')).toContain('148 to 177');
  expect(document.querySelectorAll('svg image')).toHaveLength(1);
  expect(document.querySelector('figcaption').textContent).toContain('1.5');
});

test('missing elevations do not generate a misleading profile', () => {
  window.renderRouteProfile({ geometry: { coordinates: [[78, 11], [78, 12]] } }, {}, {}, '#000');
  expect(document.querySelector('#route-profile').children).toHaveLength(0);
});