(() => {
  const form = document.getElementById('phone-search-form');
  const input = document.getElementById('phone-search-input');
  const submit = document.getElementById('phone-search-submit');
  const status = document.getElementById('phone-search-status');
  const results = document.getElementById('phone-search-results');
  let activeRequest;
  function clearSearch() {
    activeRequest?.abort();
    activeRequest = null;
    results.replaceChildren();
    results.hidden = true;
    status.textContent = '';
    submit.disabled = false;
    form.setAttribute('aria-busy', 'false');
  }
  input.addEventListener('input', clearSearch);
  form.addEventListener('reset', () => { clearSearch(); input.focus(); });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    clearSearch();
    const controller = new AbortController();
    activeRequest = controller;
    const timeout = setTimeout(() => controller.abort(), 20000);
    submit.disabled = true;
    form.setAttribute('aria-busy', 'true');
    status.textContent = 'Searching...';
    try {
      const response = await fetch('/api/registrations/search', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Demo-Request': '1' },
        body: JSON.stringify({ phone: input.value }), signal: controller.signal, cache: 'no-store'
      });
      if (activeRequest !== controller) return;
      if (!response.ok) {
        status.textContent = response.status === 429 ? 'Too many searches. Please try again in a minute.' : 'Search is unavailable. Please try again.';
        return;
      }
      const data = await response.json();
      if (activeRequest !== controller) return;
      for (const participant of data.items) {
        const item = document.createElement('li');
        const details = document.createElement('dl');
        for (const [label, value] of [['Runner name', participant.name], ['T-shirt printing name', participant.tshirt_name], ['T-shirt number', participant.registration_number], ['Mobile number (+91)', participant.phone]]) {
          const term = document.createElement('dt');
          term.textContent = label;
          const description = document.createElement('dd');
          description.setAttribute('data-i18n-skip', '');
          description.textContent = value || '-';
          details.append(term, description);
        }
        item.append(details);
        results.append(item);
      }
      results.hidden = !data.items.length;
      status.textContent = data.items.length ? 'Matching registrations' : 'No confirmed registration found for this mobile number.';
    } catch {
      if (activeRequest === controller) status.textContent = 'Search is unavailable. Please try again.';
    } finally {
      clearTimeout(timeout);
      if (activeRequest === controller) {
        submit.disabled = false;
        form.setAttribute('aria-busy', 'false');
        activeRequest = null;
      }
    }
  });
})();

(() => {
  const form = document.getElementById('test-registration');
  const status = document.getElementById('test-payment-status');
  const submit = document.getElementById('test-pay');
  const confirmation = document.getElementById('test-confirmation');
  const refresh = document.getElementById('test-refresh');
  const registrationNumber = document.getElementById('test-registration-number');
  function showNumber(number, reference = null) {
    registrationNumber.textContent = number ? `Registration number: ${number}` : reference ? `Registration reference: ${reference}` : '';
    registrationNumber.hidden = !number && !reference;
  }
  const livePage = document.body.dataset.paymentMode === 'live';
  const storagePrefix = livePage ? 'live' : 'test';
  let registrationId = localStorage.getItem(`${storagePrefix}-registration-id`);
  let requestKey = localStorage.getItem(`${storagePrefix}-request-key`) || crypto.randomUUID();
  let timer;
  let attempts = 0;
  let library;
  let ready = false;
  let submitting = false;
  let statusRequest = 0;
  let paymentConfig;
  let closingTimer;
  let remainingAtSync = Infinity;
  let openingAtSync = -Infinity;
  let syncedAt = performance.now();
  let registrationClosed = !document.getElementById('registration-closed').hidden;
  function closeRegistration() {
    registrationClosed = true;
    ready = false;
    submit.disabled = true;
    status.hidden = !registrationId;
    if (terms.open) terms.close();
    document.querySelectorAll('[data-registration-open]').forEach(element => { element.hidden = true; });
    document.querySelectorAll('[data-registration-closed]').forEach(element => { element.hidden = false; });
    const scheduled = openingAtSync > performance.now() - syncedAt;
    document.querySelectorAll('[data-registration-scheduled]').forEach(element => { element.hidden = !scheduled; });
    document.querySelectorAll('[data-registration-ended]').forEach(element => { element.hidden = scheduled; });
  }
  function checkDeadline() {
    clearTimeout(closingTimer);
    const remaining = remainingAtSync - (performance.now() - syncedAt);
    if (registrationClosed || remaining <= 0) closeRegistration();
    if (registrationClosed && remaining > 0 && Number.isFinite(openingAtSync)) {
      closingTimer = setTimeout(refreshAvailability, Math.max(100, Math.min(openingAtSync - (performance.now() - syncedAt) + 100, 2147483647)));
    } else if (!registrationClosed && Number.isFinite(remaining)) closingTimer = setTimeout(checkDeadline, Math.min(remaining, 2147483647));
    return registrationClosed;
  }
  function applyAvailability(config) {
    if ((config.test_only === false) !== livePage) throw new Error('Payment mode changed. Reload this page.');
    if (config.closes_at && config.server_now) {
      remainingAtSync = Date.parse(config.closes_at) - Date.parse(config.server_now);
      openingAtSync = config.opens_at ? Date.parse(config.opens_at) - Date.parse(config.server_now) : -Infinity;
      syncedAt = performance.now();
    }
    registrationClosed = config.registration_open === false;
    paymentConfig = config;
    if (!registrationClosed) {
      document.querySelectorAll('[data-registration-open]').forEach(element => { element.hidden = false; });
      document.querySelectorAll('[data-registration-closed], [data-registration-scheduled], [data-registration-ended]').forEach(element => { element.hidden = true; });
      ready = config.enabled; submit.disabled = !ready || submitting; status.hidden = false;
      if (!registrationId) status.textContent = livePage ? 'Registration payment through Razorpay.' : 'Razorpay TEST mode. No real payment or valid race entry.';
      updateAmount();
    }
    checkDeadline();
  }
  async function refreshAvailability() {
    try { applyAvailability(await api('/api/payments/config')); }
    catch { closingTimer = setTimeout(refreshAvailability, 30000); }
  }
  const ticker = document.getElementById('registration-ticker');
  const tickerToggle = document.getElementById('ticker-toggle');
  const tickerMotion = matchMedia('(prefers-reduced-motion: reduce)');
  function setTickerPaused(paused) {
    ticker.dataset.paused = String(paused);
    tickerToggle.setAttribute('aria-pressed', String(paused));
    const label = window.siteI18n.t(paused ? 'Resume announcement' : 'Pause announcement');
    tickerToggle.setAttribute('aria-label', label);
    tickerToggle.title = label;
    tickerToggle.querySelector('img').src = `https://unpkg.com/lucide-static@0.468.0/icons/${paused ? 'play' : 'pause'}.svg`;
  }
  setTickerPaused(tickerMotion.matches);
  tickerToggle.addEventListener('click', () => setTickerPaused(ticker.dataset.paused !== 'true'));
  tickerMotion.addEventListener('change', () => setTickerPaused(tickerMotion.matches));
  window.addEventListener('event-language-changed', () => setTickerPaused(ticker.dataset.paused === 'true'));
  document.addEventListener('visibilitychange', async () => {
    if (document.hidden) return;
    checkDeadline();
    try { applyAvailability(await api('/api/payments/config')); } catch {}
  });
  const runningQuotes = [
    'Your next step is your next victory.',
    'Run with purpose. Finish with pride.',
    'Small strides. Stronger you.',
    'Let your courage set the pace.',
    'One start. A thousand possibilities.',
    'Move forward. Make it count.',
    'Every kilometre builds belief.',
    'Find your rhythm. Own your run.',
    'Run for hope. Carry it forward.',
    'The finish begins with you.'
  ];
  const quoteChoices = new Map();
  const celebrated = new Set();
  function showSuccess(result, identifier) {
    const printingNotice = document.getElementById('success-printing-notice');
    printingNotice.textContent = result.tshirt_printing_notice || '';
    printingNotice.hidden = !result.tshirt_printing_notice;
    document.getElementById('success-shirt-number').textContent = result.registration_number || '';
    document.querySelector('.success-number').hidden = !result.registration_number;
    if (!quoteChoices.has(identifier)) {
      let choice = Math.floor(Math.random() * runningQuotes.length);
      try {
        const key = `${storagePrefix}-success-quote-${identifier}`;
        const saved = localStorage.getItem(key);
        if (saved !== null && /^[0-9]$/.test(saved)) choice = Number(saved);
        localStorage.setItem(key, String(choice));
      } catch {}
      quoteChoices.set(identifier, choice);
    }
    document.getElementById('success-quote').textContent = runningQuotes[quoteChoices.get(identifier)];
    const celebrationKey = `${storagePrefix}-celebrated-${identifier}`;
    try { if (sessionStorage.getItem(celebrationKey)) celebrated.add(identifier); } catch {}
    if (celebrated.has(identifier)) return;
    celebrated.add(identifier);
    try { sessionStorage.setItem(celebrationKey, '1'); } catch {}
    confirmation.focus({ preventScroll: true });
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
    confirmation.scrollIntoView({ behavior: reducedMotion ? 'instant' : 'smooth', block: 'center' });
    if (reducedMotion) return;
    const burst = document.createElement('div');
    burst.className = 'success-confetti';
    burst.setAttribute('aria-hidden', 'true');
    const colors = ['#65d6a5', '#f4cf58', '#e77fa0', '#ffffff'];
    for (let index = 0; index < 28; index++) {
      const piece = document.createElement('span');
      piece.style.setProperty('--color', colors[index % colors.length]);
      piece.style.setProperty('--drift', `${(Math.random() - 0.5) * Math.min(confirmation.clientWidth, 600)}px`);
      piece.style.setProperty('--delay', `${Math.random() * 200}ms`);
      burst.append(piece);
    }
    confirmation.append(burst);
    setTimeout(() => burst.remove(), 1500);
  }
  const confirmations = ['rules_acknowledged', 'no_refund_acknowledged', 'instagram_confirmed', 'whatsapp_confirmed'];
  const consent = form.elements.namedItem('test-consent');
  const terms = document.getElementById('registration-terms');
  const termsOpen = document.getElementById('terms-open');
  const termsAccept = document.getElementById('terms-accept');
  function updateConsent() {
    termsAccept.disabled = !consent.checked;
    document.getElementById('consent-state').textContent = consent.checked ? 'Accepted' : 'Not yet accepted';
  }
  function openTerms() {
    if (!terms.open) {
      terms.showModal();
      terms.querySelector('.terms-body').scrollTop = 0;
    }
  }
  termsOpen.addEventListener('click', event => { event.preventDefault(); openTerms(); });
  document.getElementById('terms-close').addEventListener('click', () => terms.close());
  termsAccept.addEventListener('click', () => { if (consent.checked) terms.close(); });
  terms.addEventListener('close', () => { updateConsent(); termsOpen.focus({ preventScroll: true }); });
  consent.addEventListener('change', updateConsent);
  consent.addEventListener('invalid', () => {
    if ([...form.elements].every(field => field === consent || !field.willValidate || field.validity.valid)) openTerms();
  });
  form.addEventListener('reset', () => queueMicrotask(updateConsent));
  updateConsent();
  function requiresGuardian() {
    const birthday = form.elements.namedItem('test-date_of_birth').value;
    const eventDate = form.dataset.eventDate;
    return Boolean(birthday && birthday > `${Number(eventDate.slice(0, 4)) - 18}${eventDate.slice(4)}`);
  }
  function updateParticipantRules() {
    const birthday = form.elements.namedItem('test-date_of_birth');
    const category = form.elements.namedItem('test-category').selectedOptions[0];
    const eventDate = form.dataset.eventDate;
    const latestBirthday = `${Number(eventDate.slice(0, 4)) - Number(category.dataset.minAge)}${eventDate.slice(4)}`;
    if (birthday.max !== latestBirthday) birthday.setCustomValidity('');
    birthday.max = latestBirthday;
    document.getElementById('registration-guardian-declaration').hidden = !requiresGuardian();
    const printingName = form.elements.namedItem('test-tshirt_name');
    printingName.setCustomValidity(!printingName.value.trim() || /\p{C}/u.test(printingName.value) ? window.siteI18n.t('Enter a single-line printing name without control characters.') : '');
    document.getElementById('printing-name-preview').textContent = printingName.value;
  }
  form.addEventListener('input', updateParticipantRules);
  form.addEventListener('change', updateParticipantRules);
  window.addEventListener('event-language-changed', updateParticipantRules);
  updateParticipantRules();
  function updateAmount() {
    if (!paymentConfig) return;
    const category = form.elements.namedItem('test-category').value;
    document.getElementById('test-amount').textContent = new Intl.NumberFormat('en-IN', { style: 'currency', currency: paymentConfig.currency }).format(paymentConfig.amounts_paise[category] / 100);
  }
  form.elements.namedItem('test-category').addEventListener('change', updateAmount);
  async function api(path, options = {}) {
    let response;
    try {
      response = await fetch(path, { ...options, headers: { 'Content-Type': 'application/json', 'X-Demo-Request': '1' }, signal: AbortSignal.timeout(20000) });
    } catch {
      throw new Error('The server could not be reached. Check your connection and retry.');
    }
    const data = await response.json();
    if (!response.ok) throw Object.assign(new Error(typeof data.detail === 'string' ? data.detail : data.detail?.message || (livePage ? 'Check the participant details and consent.' : 'Check the test details and consent.')), {
      code: data.detail?.code, registrationId: data.detail?.registration_id
    });
    return data;
  }
  function loadCheckout() {
    if (window.Razorpay) return Promise.resolve();
    if (!library) library = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      script.onload = resolve;
      script.onerror = () => { library = null; script.remove(); reject(new Error('Razorpay could not load. Retry when online.')); };
      document.head.append(script);
    });
    return library;
  }
  async function checkStatus() {
    clearTimeout(timer);
    if (!registrationId) return;
    const identifier = registrationId;
    const current = ++statusRequest;
    try {
      const result = await api(`/api/registrations/${identifier}`);
      if (current !== statusRequest || identifier !== registrationId) return;
      showNumber(result.registration_number, identifier);
      confirmation.hidden = result.status !== 'CONFIRMED';
      status.textContent = `${result.status.replaceAll('_', ' ')} / ${result.test_only === false ? 'PAYMENT' : 'TEST MODE'}`;
      refresh.hidden = false;
      if (result.status === 'CONFIRMED') {
        document.getElementById('test-bib-number').textContent = result.bib;
        showSuccess(result, identifier);
        const download = document.getElementById('test-bib-download');
        download.hidden = !result.pdf_ready;
        download.href = `/api/registrations/${registrationId}/bib.pdf`;
        document.getElementById('test-email-state').textContent = `Confirmation email: ${result.email_status}.`;
        if (!result.pdf_ready) status.textContent += ' / preparing PDF';
      }
      if ((result.status === 'PENDING' || (result.status === 'CONFIRMED' && !result.pdf_ready)) && ++attempts < 20) timer = setTimeout(checkStatus, 3000);
    } catch (error) { if (current === statusRequest) { confirmation.hidden = true; status.textContent = error.message; } }
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (checkDeadline()) return;
    if (!ready || submitting || !form.reportValidity()) return;
    if (terms.open) terms.close();
    submitting = true; submit.disabled = true; confirmation.hidden = true;
    clearTimeout(timer); statusRequest++;
    document.getElementById('test-new').disabled = true;
    localStorage.setItem(`${storagePrefix}-request-key`, requestKey);
    try {
      await loadCheckout();
      const body = JSON.stringify({
        name: form.elements.namedItem('test-name').value.trim(), email: form.elements.namedItem('test-email').value.trim(),
        phone: '+91' + form.elements.namedItem('test-phone').value.trim(),
        tshirt_name: form.elements.namedItem('test-tshirt_name').value,
        date_of_birth: form.elements.namedItem('test-date_of_birth').value,
        is_differently_abled: form.elements.namedItem('test-is_differently_abled').checked,
        prize_division: form.elements.namedItem('test-prize_division').value,
        ...Object.fromEntries(confirmations.map(field => [field, form.elements.namedItem('test-consent').checked])),
        guardian_consent: requiresGuardian() && form.elements.namedItem('test-consent').checked,
        ...Object.fromEntries(['area_name', 'post', 'taluk', 'district', 'pincode'].map(field => [field, form.elements.namedItem(`test-${field}`).value.trim()])),
        category: form.elements.namedItem('test-category').value, shirt_size: form.elements.namedItem('test-shirt').value,
        request_key: requestKey, test_only: paymentConfig.test_only !== false
      });
      let order;
      try {
        order = await api('/api/registrations', { method: 'POST', body });
      } catch (error) {
        if (error.code !== 'registration_details_changed' || !error.registrationId) throw error;
        registrationId = error.registrationId;
        localStorage.setItem(`${storagePrefix}-registration-id`, registrationId);
        refresh.hidden = false;
        order = await api(`/api/registrations/${encodeURIComponent(registrationId)}`, { method: 'PATCH', body });
      }
      registrationId = order.id; localStorage.setItem(`${storagePrefix}-registration-id`, registrationId);
      showNumber(order.registration_number, registrationId);
      if (['CONFIRMED', 'REFUNDED', 'PARTIALLY_REFUNDED'].includes(order.status)) { await checkStatus(); return; }
      status.textContent = livePage ? 'Payment pending. Your registration is confirmed only after payment verification.' : 'Pending test payment. Confirmation requires a verified server webhook.';
      const display = order.checkout.config?.display || {};
      const checkout = new window.Razorpay({ ...order.checkout,
        config: { ...order.checkout.config, display: {
          ...display,
          language: window.siteI18n.language === 'ta' ? 'tam' : 'en',
          blocks: { ...display.blocks, preferred_apps: {
            name: 'PhonePe / Google Pay / CRED',
            instruments: [
              { method: 'upi', flows: ['intent'], apps: ['phonepe', 'google_pay', 'cred'] }
            ]
          } },
          sequence: [...new Set(['block.preferred_apps', 'upi', ...(display.sequence || [])])],
          preferences: { ...display.preferences, show_default_blocks: true }
        } },
        handler: () => { attempts = 0; checkStatus(); }, modal: { ondismiss: () => { attempts = 0; checkStatus(); } }, theme: { color: '#133c33' }
      });
      checkout.on('payment.failed', () => { status.textContent = livePage ? 'Payment failed. No bib is issued until payment is confirmed.' : 'Test payment failed. No bib is issued until a payment is captured.'; });
      checkout.open(); refresh.hidden = false;
    } catch (error) {
      if (error.code === 'registration_closed') closeRegistration();
      status.textContent = error.message;
    }
    finally { submitting = false; submit.disabled = !ready; document.getElementById('test-new').disabled = false; }
  });
  refresh.addEventListener('click', () => { attempts = 0; checkStatus(); });
  document.getElementById('test-new').addEventListener('click', () => {
    if (checkDeadline()) return;
    clearTimeout(timer); registrationId = null; requestKey = crypto.randomUUID();
    statusRequest++;
    localStorage.removeItem(`${storagePrefix}-registration-id`); localStorage.removeItem(`${storagePrefix}-request-key`);
    confirmation.hidden = true; refresh.hidden = true; form.reset();
    updateParticipantRules();
    showNumber(null);
    updateAmount();
    status.textContent = livePage ? 'New registration. Previous entries remain saved.' : 'New test. Previous entries remain saved for this browser session.';
  });
  async function initialize() {
    try {
      await api('/api/demo/config');
      const config = await api('/api/payments/config');
      if ((config.test_only === false) !== livePage) throw new Error('Payment mode changed. Reload this page.');
      applyAvailability(config);
      ready = config.enabled && !registrationClosed; submit.disabled = !ready;
      paymentConfig = config;
      updateAmount();
      status.textContent = livePage ? (ready ? 'Registration payment through Razorpay.' : 'Online registration is currently unavailable.') : (ready ? 'Razorpay TEST mode. No real payment or valid race entry.' : 'Razorpay test checkout is awaiting configuration.');
      if (registrationClosed) status.textContent = 'Registration is closed. Please contact the organisers directly.';
      if (registrationId) await checkStatus();
    } catch { ready = false; submit.disabled = true; status.textContent = livePage ? 'Checkout is unavailable. Reload this page or retry later.' : 'Test checkout is unavailable. Please retry later.'; }
  }
  initialize();
})();