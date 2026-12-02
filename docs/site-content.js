(() => {
  const clock = document.querySelector('.clock');
  const startsAt = Date.parse(clock?.dataset.start);
  function updateClock() {
    if (!Number.isFinite(startsAt)) return;
    const remaining = Math.max(0, Math.ceil((startsAt - Date.now()) / 1000));
    const values = [Math.floor(remaining / 86400), Math.floor(remaining / 3600) % 24, Math.floor(remaining / 60) % 60, remaining % 60];
    clock.querySelectorAll('strong').forEach((element, index) => { element.textContent = String(values[index]).padStart(2, '0'); });
    if (remaining === 0) document.querySelector('.clock-note').textContent = 'The race has started';
  }
  updateClock();
  setInterval(updateClock, 1000);
  const button = document.getElementById('language-toggle');
  let tamil = false;
  function renderLanguage() {
    const language = tamil ? 'ta' : 'en';
    document.querySelectorAll('[data-org]').forEach(element => {
      element.textContent = window.publicEvent.organiser[`${element.dataset.org}_${language}`];
      element.lang = language;
    });
    document.querySelectorAll('.association-logo').forEach(image => {
      image.alt = window.publicEvent.organiser[`logo_alt_${language}`];
      image.lang = language;
    });
    for (const key of ['name', 'tagline']) {
      document.querySelectorAll(`[data-copy="${key}"]`).forEach(element => {
        element.textContent = tamil ? window.tamilEventCopy[key] : window.eventCopy[key];
        element.lang = language;
      });
    }
    button.textContent = tamil ? 'English' : 'தமிழ்';
    button.lang = tamil ? 'en' : 'ta';
    button.setAttribute('title', tamil ? 'Switch event and organiser text to English' : 'Switch event and organiser text to Tamil');
  }
  button.addEventListener('click', () => { tamil = !tamil; renderLanguage(); });
  window.addEventListener('demo-event-loaded', renderLanguage);
  const medal = document.querySelector('.medal-card');
  if (medal) {
    medal.addEventListener('animationend', () => medal.classList.remove('is-visible'), { once: true });
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) { medal.classList.add('is-visible'); observer.disconnect(); }
    }, { threshold: 0.3 });
    observer.observe(medal);
  }
})();