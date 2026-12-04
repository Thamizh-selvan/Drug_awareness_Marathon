(() => {
  const clocks = document.querySelectorAll('.clock');
  function updateClock() {
    for (const clock of clocks) {
      const startsAt = Date.parse(clock.dataset.start);
      if (!Number.isFinite(startsAt)) continue;
      const remaining = Math.max(0, Math.ceil((startsAt - Date.now()) / 1000));
      const values = [Math.floor(remaining / 86400), Math.floor(remaining / 3600) % 24, Math.floor(remaining / 60) % 60, remaining % 60];
      clock.querySelectorAll('strong').forEach((element, index) => { element.textContent = String(values[index]).padStart(2, '0'); });
      if (remaining === 0) {
        clock.parentElement.querySelector('.clock-note').textContent = 'The race has started';
        const label = clock.parentElement.querySelector('.success-countdown-label');
        if (label) label.textContent = 'Race day is here. See you on the course!';
      }
    }
  }
  updateClock();
  setInterval(updateClock, 1000);
  const button = document.getElementById('language-toggle');
  const originalTitle = document.title;
  let language = 'en';
  try { language = localStorage.getItem('event-language') === 'ta' ? 'ta' : 'en'; } catch {}
  const originals = new WeakMap();
  const attributes = ['aria-label', 'title', 'alt', 'placeholder'];
  const excluded = 'script, style, noscript, textarea, [data-i18n-skip], #bib-name, .printing-name, #demo-history strong, #checkout-summary';
  function translate(value) {
    if (language !== 'ta') return value;
    if (Object.hasOwn(window.tamilMessages, value)) return window.tamilMessages[value];
    for (const [pattern, replacement] of window.tamilPatterns) {
      if (pattern.test(value)) return value.replace(pattern, replacement);
    }
    return value;
  }
  function translatedValue(node, key, current) {
    const saved = originals.get(node) || {};
    const source = saved[key]?.output === current ? saved[key].source : current;
    const trimmed = source.trim();
    const output = trimmed ? source.replace(trimmed, () => translate(trimmed)) : source;
    saved[key] = { source, output };
    originals.set(node, saved);
    return output;
  }
  function translateTree(root) {
    if (root.nodeType === Node.TEXT_NODE) {
      if (root.parentElement?.closest(excluded)) return;
      const output = translatedValue(root, 'text', root.nodeValue);
      if (root.nodeValue !== output) root.nodeValue = output;
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE || root.closest(excluded)) return;
    for (const attribute of attributes) {
      if (!root.hasAttribute(attribute)) continue;
      const current = root.getAttribute(attribute);
      const output = translatedValue(root, attribute, current);
      if (current !== output) root.setAttribute(attribute, output);
    }
    for (const child of root.childNodes) translateTree(child);
  }
  window.siteI18n = Object.freeze({
    t: translate,
    get language() { return language; },
    sourceText(element) {
      return [...element.childNodes].map(node => originals.get(node)?.text?.source ?? node.textContent).join('').trim();
    }
  });
  const validationFields = new Set();
  function localizeValidation(field) {
    const validity = field.validity;
    if (!validity || validity.valid || validity.customError) return;
    let message = 'Check this value.';
    if (validity.valueMissing) message = field.type === 'checkbox' ? 'Please accept this checkbox.' : 'Please fill in this field.';
    else if (validity.typeMismatch) message = 'Enter a valid email address.';
    else if (validity.rangeOverflow) message = `Enter a date on or before ${field.max}.`;
    else if (validity.rangeUnderflow) message = `Enter a date on or after ${field.min}.`;
    else if (validity.patternMismatch) message = 'Use the requested format.';
    else if (validity.tooShort) message = `Enter at least ${field.minLength} characters.`;
    else if (validity.tooLong) message = `Use no more than ${field.maxLength} characters.`;
    field.setCustomValidity(translate(message));
    validationFields.add(field);
  }
  for (const form of document.querySelectorAll('#demo-form, #test-registration')) {
    form.addEventListener('invalid', event => localizeValidation(event.target), true);
    form.addEventListener('input', event => {
      if (validationFields.delete(event.target)) event.target.setCustomValidity('');
    }, true);
    form.addEventListener('change', event => {
      if (validationFields.delete(event.target)) event.target.setCustomValidity('');
    }, true);
    form.addEventListener('reset', () => {
      for (const field of form.elements) {
        if (validationFields.delete(field)) field.setCustomValidity('');
      }
    });
  }
  const observer = new MutationObserver(records => {
    observer.disconnect();
    for (const record of records) {
      if (record.type === 'childList') record.addedNodes.forEach(translateTree);
      else translateTree(record.target);
    }
    observeTranslations();
  });
  function observeTranslations() {
    observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: attributes });
  }
  function renderLanguage() {
    observer.disconnect();
    const tamil = language === 'ta';
    document.documentElement.lang = language;
    document.title = originalTitle.split(' | ').map(translate).join(' | ');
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
    button.setAttribute('title', tamil ? 'Switch to English' : 'தமிழுக்கு மாற்றவும்');
    translateTree(document.body);
    for (const field of validationFields) {
      field.setCustomValidity('');
      if (field.validity.valid) validationFields.delete(field);
      else localizeValidation(field);
    }
    observeTranslations();
    window.dispatchEvent(new CustomEvent('event-language-changed', { detail: { language } }));
  }
  button.addEventListener('click', () => {
    language = language === 'en' ? 'ta' : 'en';
    try { localStorage.setItem('event-language', language); } catch {}
    renderLanguage();
  });
  window.addEventListener('demo-event-loaded', () => queueMicrotask(renderLanguage));
  renderLanguage();
  const medal = document.querySelector('.medal-card');
  if (medal) {
    medal.addEventListener('animationend', () => medal.classList.remove('is-visible'), { once: true });
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) { medal.classList.add('is-visible'); observer.disconnect(); }
    }, { threshold: 0.3 });
    observer.observe(medal);
  }
})();