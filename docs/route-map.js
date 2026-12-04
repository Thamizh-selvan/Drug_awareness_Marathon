(() => {
  const container = document.getElementById('route-map');
  const status = document.getElementById('route-map-status');
  const fit = document.getElementById('route-fit');
  const expand = document.getElementById('route-expand');
  const expandedMap = document.getElementById('route-expanded');
  const mapView = document.getElementById('route-view');
  function updateExpansion(isExpanded) {
    const label = isExpanded ? 'Collapse map' : 'Expand map';
    expand.setAttribute('aria-expanded', String(isExpanded));
    expand.setAttribute('aria-label', label);
    expand.title = label;
    expand.querySelector('img').src = `https://unpkg.com/lucide-static@0.468.0/icons/${isExpanded ? 'minimize' : 'maximize'}.svg`;
  }
  expand.addEventListener('click', () => {
    if (expandedMap.open) { expandedMap.close(); return; }
    expandedMap.append(mapView);
    expandedMap.showModal();
    updateExpansion(true);
    expand.focus();
  });
  expandedMap.addEventListener('close', () => {
    document.getElementById('route-map-home').append(mapView);
    updateExpansion(false);
    expand.focus({ preventScroll: true });
  });
  const points = document.getElementById('route-points');
  const files = new Map();
  const routeConfig = window.publicEvent.routes;
  let map;
  let layer;
  let directionMarker;
  let library;
  let requestNumber = 0;
  let selected = '3k';
  let tileFailure = false;
  let renderProfile = () => {};
  const colors = { '3k': '#b91c3c', '7k': '#1558b0' };

  function loadLibrary() {
    if (window.L) return Promise.resolve(window.L);
    if (!library) library = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
      script.integrity = 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=';
      script.crossOrigin = '';
      script.onload = () => resolve(window.L);
      script.onerror = () => { script.remove(); library = null; reject(new Error('Map library unavailable.')); };
      document.head.append(script);
    });
    return library;
  }

  function loadRoute(category) {
    if (!files.has(category)) files.set(category, fetch(routeConfig[category].geojson, { signal: AbortSignal.timeout(15000) })
      .then(response => { if (!response.ok) throw new Error('Route unavailable.'); return response.json(); })
      .then(data => {
        if (data.type !== 'FeatureCollection' || !Array.isArray(data.features)) throw new Error('Invalid route.');
        const line = data.features.find(feature => feature.geometry?.type === 'LineString');
        if (!line || line.geometry.coordinates.length < 2) throw new Error('Missing course line.');
        return data;
      }).catch(error => { files.delete(category); throw error; }));
    return files.get(category);
  }

  function text(value) {
    const element = document.createElement('span');
    element.textContent = value;
    return element;
  }

  function pointSymbol(name, index) {
    if (/^start\s*\/\s*finish/i.test(name)) return '\u{1F3C1}';
    if (/water/i.test(name)) return 'W';
    return name.match(/^(\d+)\s*km/i)?.[1] || String(index + 1);
  }

  function fitRoute() {
    if (map && layer) map.fitBounds(layer.getBounds(), { padding: [36, 36], animate: false, maxZoom: 16 });
  }

  async function showRoute(category) {
    if (!Object.hasOwn(colors, category)) return;
    selected = category;
    const current = ++requestNumber;
    document.querySelector(`input[name="route-distance"][value="${category}"]`).checked = true;
    document.getElementById('route-title').textContent = `${category.toUpperCase()} course`;
    document.getElementById('route-distance').textContent = '--';
    document.getElementById('route-elevation').textContent = '--';
    points.replaceChildren();
    renderProfile = () => {};
    document.getElementById('route-profile').replaceChildren();
    fit.disabled = true;
    if (layer) { layer.remove(); layer = null; }
    directionMarker?.remove();
    container.dataset.route = '';
    if (location.protocol === 'file:') {
      status.textContent = 'The interactive map is unavailable. Course details remain available.';
      return;
    }
    status.textContent = `Loading ${category.toUpperCase()} course...`;
    let data;
    try { data = await loadRoute(category); }
    catch { if (current === requestNumber) status.textContent = 'Course data is unavailable. Select the route again to retry.'; return; }
    if (current !== requestNumber) return;
    const line = data.features.find(feature => feature.geometry?.type === 'LineString');
    const metadata = line.properties || {};
    document.getElementById('route-direction').textContent = routeConfig[category].direction;
    document.getElementById('route-title').textContent = `${category.toUpperCase()}: ${(routeConfig[category].distance_m / 1000).toFixed(1)} km loop`;
    document.getElementById('route-distance').textContent = `${(routeConfig[category].distance_m / 1000).toFixed(1)} km loop`;
    document.getElementById('route-elevation').textContent = Number.isFinite(metadata.elevation_gain_m) ? `${metadata.elevation_gain_m} m` : 'Not supplied';
    const checkpoints = data.features.filter(feature => feature.geometry?.type === 'Point');
    checkpoints.forEach((feature, index) => {
      const name = feature.properties?.name || 'Checkpoint';
      const item = document.createElement('li');
      const key = text(pointSymbol(name, index));
      key.className = 'route-point-key';
      key.setAttribute('aria-hidden', 'true');
      item.append(key, text(name));
      points.append(item);
    });
    try {
      const leaflet = await loadLibrary();
      if (current !== requestNumber) return;
      const otherCategory = Object.keys(routeConfig).find(key => key !== category);
      const otherData = otherCategory ? await loadRoute(otherCategory).catch(() => null) : null;
      if (current !== requestNumber) return;
      if (!map) {
        map = leaflet.map(container, { scrollWheelZoom: false, zoomAnimation: false });
        leaflet.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
          maxZoom: 19,
          attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        }).on('tileerror', () => {
          tileFailure = true;
          status.textContent = 'Street tiles are unavailable. The course line and checkpoints remain available.';
        }).addTo(map);
        new ResizeObserver(() => { map.invalidateSize({ pan: false }); fitRoute(); renderProfile(); }).observe(container);
      }
      const background = (otherData?.features || []).filter(feature => feature.geometry?.type === 'LineString' || /^start\s*\/\s*finish/i.test(feature.properties?.name || '')).map(feature => ({ ...feature, properties: { ...feature.properties, background: true } }));
      layer = leaflet.geoJSON({ type: 'FeatureCollection', features: [...background, ...data.features] }, {
        style: feature => feature.properties?.background ? { color: colors[otherCategory], weight: 4, opacity: 0.3, dashArray: '6 6' } : { color: colors[category], weight: 5, opacity: 0.95 },
        pointToLayer(feature, position) {
          const name = `${feature.properties?.background ? otherCategory.toUpperCase() + ' ' : ''}${feature.properties?.name || 'Checkpoint'}`;
          const icon = text(pointSymbol(feature.properties?.name || '', checkpoints.indexOf(feature)));
          icon.className = 'route-pin';
          icon.style.backgroundColor = /water/i.test(name) ? '#076b62' : colors[category];
          const marker = leaflet.marker(position, {
            icon: leaflet.divIcon({ html: icon, className: '', iconSize: [28, 28], iconAnchor: [14, 14] }),
            title: name, alt: name, keyboard: true, opacity: feature.properties?.background ? 0.6 : 1
          }).bindTooltip(text(name), { direction: 'top', offset: [0, -12] }).bindPopup(text(name));
          marker.on('add', () => marker.getElement()?.setAttribute('aria-label', name));
          return marker;
        }
      }).addTo(map);
      container.setAttribute('aria-label', `${metadata.name || category.toUpperCase()} map with start, finish and checkpoints`);
      container.dataset.route = category;
      fit.disabled = false;
      expand.disabled = false;
      fitRoute();
      const arrowIndex = Math.floor(line.geometry.coordinates.length * 0.35);
      const arrowFrom = line.geometry.coordinates[arrowIndex];
      const arrowTo = line.geometry.coordinates[arrowIndex + 1];
      const originPoint = map.latLngToLayerPoint([arrowFrom[1], arrowFrom[0]]);
      const nextPoint = map.latLngToLayerPoint([arrowTo[1], arrowTo[0]]);
      const angle = Math.atan2(nextPoint.y - originPoint.y, nextPoint.x - originPoint.x) * 180 / Math.PI + 90;
      const arrow = document.createElement('img');
      arrow.src = 'https://unpkg.com/lucide-static@0.468.0/icons/arrow-up.svg';
      arrow.alt = 'Running direction';
      arrow.width = 28; arrow.height = 28;
      arrow.style.cssText = `transform:rotate(${angle}deg);background:white;border-radius:50%;border:2px solid ${colors[category]}`;
      directionMarker = leaflet.marker([arrowFrom[1], arrowFrom[0]], { icon: leaflet.divIcon({ html: arrow, className: '', iconSize: [28, 28], iconAnchor: [14, 14] }), title: 'Running direction', alt: 'Running direction' }).addTo(map);
      renderProfile = () => window.renderRouteProfile(line, routeConfig[category], leaflet, colors[category]);
      renderProfile();
      status.textContent = tileFailure ? 'Street tiles are unavailable. Course details remain available.' : `${metadata.name || category.toUpperCase()} loaded. ${checkpoints.length} marked checkpoints.`;
    } catch {
      if (current === requestNumber) status.textContent = 'The interactive map is unavailable. Course details remain available.';
    }
  }

  document.querySelectorAll('input[name="route-distance"]').forEach(input => {
    input.addEventListener('change', () => showRoute(input.value));
    input.addEventListener('click', () => { if (fit.disabled && selected === input.value) showRoute(input.value); });
  });
  document.getElementById('lane-options').addEventListener('change', event => {
    if (event.target.matches('input[name="category"]')) showRoute(event.target.value);
  });
  fit.addEventListener('click', fitRoute);
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) { observer.disconnect(); showRoute(selected); }
  }, { rootMargin: '300px' });
  observer.observe(container);
})();