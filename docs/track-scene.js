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
  let finishStarted = null;
  const mascot = new Image();
  mascot.addEventListener('load', schedule);
  mascot.src = 'mascot.svg';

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
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - viewportHeight);
    const finishScroll = Math.max(1, Math.min(maxScroll, markers.at(-1)?.scrollTop ?? maxScroll));
    const progress = Math.max(0, Math.min(1, scrollTop / finishScroll));
    const selected = document.querySelector('input[name="category"]:checked');
    const laneIndex = (selected === document.querySelector('input[name="category"]') ? 0.5 : 1.5) + (mobile ? 0 : 1);
    const laneOffset = trackWidth * laneIndex / 6;
    const distances = markers.map((marker, index) => index === 0
      ? Math.min(marker.top + 370, viewportHeight * 0.65)
      : index === markers.length - 1
        ? Math.min(document.documentElement.scrollHeight - 120, finishScroll + viewportHeight * 0.62)
        : marker.top + 100);
    const startDistance = distances[0] || 0;
    const finishDistance = distances.at(-1) || startDistance;
    const runnerDistance = startDistance + (finishDistance - startDistance) * progress;
    const runnerHorizontal = centerAt(runnerDistance) - trackWidth / 2 + Math.cos(-0.12) * laneOffset;
    const runnerFeet = runnerDistance + Math.sin(-0.12) * laneOffset;
    const finished = progress >= 0.995;
    if (!finished) finishStarted = null;
    else if (finishStarted === null) finishStarted = performance.now();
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
      const distance = distances[index];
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
        if (index === markers.length - 1) {
          context.fillStyle = '#fff4df';
          context.fillRect(0, -74, 4, 94);
          context.fillRect(trackWidth - 4, -74, 4, 94);
          context.fillStyle = '#ffc20e';
          if (finished) {
            context.beginPath();
            context.moveTo(0, -56); context.lineTo(laneOffset - 14, -38);
            context.lineTo(laneOffset - 26, -19); context.lineTo(0, -34); context.closePath(); context.fill();
            context.beginPath();
            context.moveTo(laneOffset + 14, -38); context.lineTo(trackWidth, -56);
            context.lineTo(trackWidth, -34); context.lineTo(laneOffset + 26, -19); context.closePath(); context.fill();
          } else context.fillRect(0, -56, trackWidth, 22);
        }
      } else {
        context.fillRect(0, 0, trackWidth, 3);
      }
      context.font = `bold ${mobile ? 26 : 60}px Impact, sans-serif`;
      context.fillStyle = '#fff4df';
      const labelWidth = window.siteI18n.language === 'ta' ? Math.min(trackWidth * 0.85, Math.max(24, viewportWidth - left - trackWidth * 0.1 - 16)) : trackWidth * 0.85;
      context.fillText(window.siteI18n.t(marker.label), trackWidth * 0.1, index === markers.length - 1 ? -86 : -18, labelWidth);
      context.restore();
    });
    if (mascot.complete && mascot.naturalWidth && document.body.dataset.page === 'home') {
      context.save();
      context.translate(runnerHorizontal, runnerFeet);
      const mascotWidth = mobile ? 68 : 88;
      const mascotHeight = mascotWidth * 1.25;
      const stride = finished || reducedMotion.matches ? 0 : Math.sin(scrollTop / 42) * 0.06;
      context.rotate(stride);
      context.drawImage(mascot, -mascotWidth / 2, -mascotHeight * 275 / 300, mascotWidth, mascotHeight);
      context.restore();
      if (finished) {
        context.save();
        context.font = `bold ${mobile ? 16 : 22}px "Trebuchet MS", sans-serif`;
        context.textAlign = 'center';
        context.fillStyle = '#ffffff';
        context.strokeStyle = '#133c33';
        context.lineWidth = 5;
        const cheer = window.siteI18n.t('Hooray!');
        context.strokeText(cheer, runnerHorizontal, runnerFeet - mascotHeight - 30, mobile ? 95 : 160);
        context.fillText(cheer, runnerHorizontal, runnerFeet - mascotHeight - 30, mobile ? 95 : 160);
        const elapsed = reducedMotion.matches ? 1 : Math.min(1, (performance.now() - finishStarted) / 1400);
        context.globalAlpha = 1 - elapsed;
        const colors = ['#ffc20e', '#ffffff', '#65d6a5', '#e77fa0'];
        for (let piece = 0; piece < 28; piece++) {
          context.fillStyle = colors[piece % colors.length];
          const spread = Math.sin(piece * 2.4) * (mobile ? 60 : 100) * elapsed;
          const height = -mascotHeight - Math.abs(Math.cos(piece * 1.7)) * 80 + elapsed * 120;
          context.fillRect(runnerHorizontal + spread, runnerFeet + height, 5, 8);
        }
        context.restore();
        if (elapsed < 1) schedule();
      }
    }
    const active = markers.reduce((current, marker, index) => marker.top <= scrollTop + viewportHeight * 0.4 ? index : current, 0);
    links.forEach((link, index) => {
      if (index === active) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
    document.getElementById('course-marker').textContent = markers[active]?.label || 'START';
    document.getElementById('course-percent').textContent = Math.round(progress * 100) + '%';
    canvas.dataset.worldOffset = String(scrollTop);
    canvas.dataset.runnerVisible = String(Boolean(mascot.complete && mascot.naturalWidth && document.body.dataset.page === 'home'));
    canvas.dataset.mascotLoaded = String(Boolean(mascot.complete && mascot.naturalWidth));
    canvas.dataset.runnerX = runnerHorizontal.toFixed(2);
    canvas.dataset.runnerY = (runnerFeet - scrollTop).toFixed(2);
    canvas.dataset.runnerWorld = runnerFeet.toFixed(2);
    canvas.dataset.startLine = (startDistance + Math.sin(-0.12) * laneOffset).toFixed(2);
    canvas.dataset.finishLine = (finishDistance + Math.sin(-0.12) * laneOffset).toFixed(2);
    canvas.dataset.finishReached = String(finished);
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
    markers = links.map(link => {
      const target = document.querySelector(link.getAttribute('href'));
      const top = target.getBoundingClientRect().top + window.scrollY;
      return {
        top,
        scrollTop: Math.max(0, top - (parseFloat(getComputedStyle(target).scrollMarginTop) || 0)),
        label: window.siteI18n.sourceText(link)
      };
    });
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