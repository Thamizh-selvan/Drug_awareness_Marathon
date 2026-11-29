(() => {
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