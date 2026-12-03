(() => {
  const canvas = document.getElementById('course-scene');
  const context = canvas.getContext('2d', { alpha: false });
  if (!context) return;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const links = [...document.querySelectorAll('.track a')];
  const grain = document.createElement('canvas');
  grain.width = grain.height = 128;
  const grainContext = grain.getContext('2d');
  let seed = 24;
  for (let dot = 0; dot < 3800; dot++) {
    seed = (seed * 16807) % 2147483647;
    const horizontal = seed % 128;
    seed = (seed * 16807) % 2147483647;
    const vertical = seed % 128;
    grainContext.fillStyle = dot % 2 ? '#ffffff0c' : '#00000016';
    grainContext.fillRect(horizontal, vertical, 1.5, 1.5);
  }
  const texture = context.createPattern(grain, 'repeat');
  let viewportWidth = 0;
  let viewportHeight = 0;
  let density = 1;
  let frame = 0;
  let markers = [];

  function centerAt(distance) {
    const mobile = viewportWidth <= 800;
    return viewportWidth * ((mobile ? 1.03 : 0.92) + Math.sin(distance / 1000 + 0.5) * (mobile ? 0.06 : 0.1));
  }

  function coursePath(offset, scrollTop) {
    context.beginPath();
    const first = Math.floor((scrollTop - 80) / 16) * 16;
    const last = scrollTop + viewportHeight + 80;
    for (let distance = first; distance <= last; distance += 16) {
      const horizontal = centerAt(distance) + offset;
      if (distance === first) context.moveTo(horizontal, distance);
      else context.lineTo(horizontal, distance);
    }
  }

  function paint() {
    frame = 0;
    const scrollTop = window.scrollY;
    const mobile = viewportWidth <= 800;
    const trackWidth = viewportWidth * (mobile ? 0.66 : 0.62);
    context.setTransform(density, 0, 0, density, 0, -scrollTop * density);
    context.fillStyle = '#133c33';
    context.fillRect(0, scrollTop, viewportWidth, viewportHeight);
    coursePath(0, scrollTop);
    context.strokeStyle = '#f4ecdb';
    context.lineWidth = trackWidth + 16;
    context.stroke();
    coursePath(0, scrollTop);
    context.strokeStyle = '#bd3041';
    context.lineWidth = trackWidth;
    context.stroke();
    context.fillStyle = texture;
    context.fillRect(0, scrollTop, viewportWidth, viewportHeight);
    for (let lane = 0; lane <= 6; lane++) {
      coursePath(-trackWidth / 2 + trackWidth * lane / 6, scrollTop);
      context.strokeStyle = '#fff4dfa6';
      context.lineWidth = mobile ? 1.5 : 2.5;
      context.stroke();
    }
    const shade = context.createLinearGradient(0, 0, viewportWidth, 0);
    shade.addColorStop(0, '#0b211ce6');
    shade.addColorStop(mobile ? 0.62 : 0.43, '#0b211ce6');
    shade.addColorStop(mobile ? 0.86 : 0.72, '#0b211c40');
    shade.addColorStop(1, '#0b211c00');
    context.fillStyle = shade;
    context.fillRect(0, scrollTop, viewportWidth, viewportHeight);
    markers.forEach((marker, index) => {
      const distance = marker.top + (index === 0 ? 370 : 100);
      if (distance < scrollTop - 100 || distance > scrollTop + viewportHeight + 100) return;
      const left = centerAt(distance) - trackWidth / 2;
      context.save();
      context.translate(left, distance);
      context.rotate(-0.12);
      context.fillStyle = '#fff4df';
      if (index === 0 || index === markers.length - 1) {
        for (let stripe = 0; stripe < 12; stripe++) {
          context.fillStyle = stripe % 2 ? '#172b24' : '#fff4df';
          context.fillRect(stripe * trackWidth / 12, 0, trackWidth / 12, 18);
        }
      } else {
        context.fillRect(0, 0, trackWidth, 3);
      }
      context.font = `bold ${mobile ? 26 : 60}px Impact, sans-serif`;
      context.fillStyle = '#fff4df';
      const labelWidth = window.siteI18n.language === 'ta' ? Math.min(trackWidth * 0.85, Math.max(24, viewportWidth - left - trackWidth * 0.1 - 16)) : trackWidth * 0.85;
      context.fillText(window.siteI18n.t(marker.label), trackWidth * 0.1, -18, labelWidth);
      context.restore();
    });
    if (!reducedMotion.matches) {
      const runnerDistance = scrollTop + viewportHeight * 0.72;
      const selected = document.querySelector('input[name="category"]:checked');
      const laneIndex = (selected === document.querySelector('input[name="category"]') ? 0.5 : 1.5) + (mobile ? 0 : 1);
      const runnerHorizontal = centerAt(runnerDistance) - trackWidth / 2 + trackWidth * laneIndex / 6;
      context.save();
      context.translate(runnerHorizontal, runnerDistance);
      context.scale(mobile ? 0.75 : 1.2, mobile ? 0.75 : 1.2);
      const stride = Math.sin(scrollTop / 42) * 7;
      context.strokeStyle = '#132921';
      context.lineWidth = 6;
      context.lineCap = 'round';
      context.beginPath();
      context.moveTo(-5, 10); context.lineTo(-8, 25 + stride);
      context.moveTo(5, 10); context.lineTo(8, 25 - stride);
      context.stroke();
      context.strokeStyle = '#f5cfad';
      context.lineWidth = 4;
      context.beginPath();
      context.moveTo(-9, -5); context.lineTo(-15, 6 - stride);
      context.moveTo(9, -5); context.lineTo(15, 6 + stride);
      context.stroke();
      context.fillStyle = '#ffc20e';
      context.fillRect(-9, -10, 18, 24);
      context.fillStyle = '#17241f';
      context.beginPath(); context.arc(0, -15, 7, 0, Math.PI * 2); context.fill();
      context.restore();
    }
    const progress = Math.min(1, scrollTop / Math.max(1, document.documentElement.scrollHeight - viewportHeight));
    const active = markers.reduce((current, marker, index) => marker.top <= scrollTop + viewportHeight * 0.4 ? index : current, 0);
    links.forEach((link, index) => {
      if (index === active) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
    document.getElementById('course-marker').textContent = markers[active]?.label || 'START';
    document.getElementById('course-percent').textContent = Math.round(progress * 100) + '%';
    canvas.dataset.worldOffset = String(scrollTop);
    canvas.dataset.runnerVisible = String(!reducedMotion.matches);
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(paint);
  }

  function measure() {
    viewportWidth = document.documentElement.clientWidth;
    viewportHeight = window.innerHeight;
    density = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(viewportWidth * density);
    canvas.height = Math.round(viewportHeight * density);
    markers = links.map(link => ({
      top: document.querySelector(link.getAttribute('href')).getBoundingClientRect().top + window.scrollY,
      label: window.siteI18n.sourceText(link)
    }));
    schedule();
  }

  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', measure);
  window.addEventListener('event-language-changed', measure);
  document.getElementById('lane-options').addEventListener('change', schedule);
  reducedMotion.addEventListener('change', schedule);
  new ResizeObserver(measure).observe(document.querySelector('.shell'));
  measure();
})();