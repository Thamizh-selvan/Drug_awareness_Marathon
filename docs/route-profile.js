window.renderRouteProfile = (line, route, leaflet, color) => {
  const host = document.getElementById('route-profile');
  host.replaceChildren();
  const coordinates = line.geometry.coordinates;
  if (!coordinates.every(point => Number.isFinite(point[2]))) return;
  const heights = coordinates.map(point => point[2]);
  const distances = [0];
  for (let index = 1; index < coordinates.length; index++) {
    const previous = coordinates[index - 1];
    const current = coordinates[index];
    distances.push(distances[index - 1] + leaflet.latLng(previous[1], previous[0]).distanceTo(leaflet.latLng(current[1], current[0])) / 1000);
  }
  const length = distances.at(-1);
  if (!length) return;
  const minimum = Math.floor(Math.min(...heights) - 2);
  const maximum = Math.ceil(Math.max(...heights) + 2);
  const width = Math.max(280, Math.min(host.clientWidth - 24, 800));
  const right = width - 20;
  const horizontal = distance => 55 + distance / length * (right - 55);
  const vertical = height => 135 - (height - minimum) / (maximum - minimum) * 100;
  function element(tag, attributes, text) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    return node;
  }
  const caption = document.createElement('figcaption');
  caption.textContent = `Elevation · ${route.direction} · water at ${route.water_km.join(' / ')} km`;
  const svg = element('svg', { viewBox: `0 0 ${width} 180`, role: 'img', 'aria-label': `${line.properties.name} elevation, ${minimum} to ${maximum} metres; water stations at ${route.water_km.join(', ')} kilometres.` });
  const path = heights.map((height, index) => `${index ? 'L' : 'M'}${horizontal(distances[index]).toFixed(1)},${vertical(height).toFixed(1)}`).join(' ');
  svg.append(element('path', { d: `${path} L${right},135 L55,135 Z`, fill: color, opacity: '.12' }));
  svg.append(element('path', { d: path, fill: 'none', stroke: color, 'stroke-width': '3' }));
  for (const height of [minimum, maximum]) svg.append(element('text', { x: '2', y: vertical(height), 'font-size': '16' }, `${height} m`));
  svg.append(element('text', { x: '55', y: '170', 'font-size': '16' }, '0 km'));
  svg.append(element('text', { x: right, y: '170', 'font-size': '16', 'text-anchor': 'end' }, `${(length).toFixed(2)} km`));
  for (const station of route.water_km) {
    if (station > length) continue;
    const position = horizontal(station);
    svg.append(element('line', { x1: position, x2: position, y1: '30', y2: '135', stroke: '#076b62', 'stroke-dasharray': '4 4' }));
    svg.append(element('image', { href: 'https://unpkg.com/lucide-static@0.468.0/icons/droplet.svg', x: position - 10, y: '5', width: '20', height: '20' }));
    svg.append(element('text', { x: position, y: '154', 'text-anchor': 'middle', 'font-size': '15' }, `${station}`));
  }
  host.append(caption, svg);
};