(() => {
  const form = document.getElementById('test-registration');
  const status = document.getElementById('test-payment-status');
  const submit = document.getElementById('test-pay');
  const confirmation = document.getElementById('test-confirmation');
  const refresh = document.getElementById('test-refresh');
  const registrationNumber = document.getElementById('test-registration-number');
  function showNumber(number) {
    registrationNumber.textContent = number ? `Registration number: ${number}` : '';
    registrationNumber.hidden = !number;
  }
  let registrationId = localStorage.getItem('test-registration-id');
  let requestKey = localStorage.getItem('test-request-key') || crypto.randomUUID();
  let timer;
  let attempts = 0;
  let library;
  let ready = false;
  let statusRequest = 0;
  let paymentConfig;
  const confirmations = ['rules_acknowledged', 'no_refund_acknowledged', 'instagram_confirmed', 'whatsapp_confirmed'];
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
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the test details and consent.');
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
      showNumber(result.registration_number);
      confirmation.hidden = result.status !== 'CONFIRMED';
      status.textContent = `${result.status.replaceAll('_', ' ')} / TEST MODE`;
      refresh.hidden = false;
      if (result.status === 'CONFIRMED') {
        document.getElementById('test-bib-number').textContent = result.bib;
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
    if (!ready || !form.reportValidity()) return;
    submit.disabled = true; confirmation.hidden = true;
    document.getElementById('test-new').disabled = true;
    localStorage.setItem('test-request-key', requestKey);
    try {
      await loadCheckout();
      const order = await api('/api/registrations', { method: 'POST', body: JSON.stringify({
        name: form.elements.namedItem('test-name').value.trim(), email: form.elements.namedItem('test-email').value.trim(),
        phone: '+91' + form.elements.namedItem('test-phone').value.trim(),
        tshirt_name: form.elements.namedItem('test-tshirt_name').value,
        date_of_birth: form.elements.namedItem('test-date_of_birth').value,
        prize_division: form.elements.namedItem('test-prize_division').value,
        ...Object.fromEntries(confirmations.map(field => [field, form.elements.namedItem('test-consent').checked])),
        guardian_consent: requiresGuardian() && form.elements.namedItem('test-consent').checked,
        ...Object.fromEntries(['area_name', 'post', 'taluk', 'district', 'pincode'].map(field => [field, form.elements.namedItem(`test-${field}`).value.trim()])),
        category: form.elements.namedItem('test-category').value, shirt_size: form.elements.namedItem('test-shirt').value,
        request_key: requestKey, test_only: form.elements.namedItem('test-consent').checked
      }) });
      registrationId = order.id; localStorage.setItem('test-registration-id', registrationId);
      showNumber(order.registration_number);
      if (order.status === 'CONFIRMED') { await checkStatus(); return; }
      status.textContent = 'Pending test payment. Confirmation requires a verified server webhook.';
      const checkout = new window.Razorpay({ ...order.checkout,
        config: { ...order.checkout.config, display: { ...order.checkout.config?.display, language: window.siteI18n.language === 'ta' ? 'tam' : 'en' } },
        handler: () => { attempts = 0; checkStatus(); }, modal: { ondismiss: () => { attempts = 0; checkStatus(); } }, theme: { color: '#133c33' }
      });
      checkout.on('payment.failed', () => { status.textContent = 'Test payment failed. No bib is issued until a payment is captured.'; });
      checkout.open(); refresh.hidden = false;
    } catch (error) { status.textContent = error.message; }
    finally { submit.disabled = !ready; document.getElementById('test-new').disabled = false; }
  });
  refresh.addEventListener('click', () => { attempts = 0; checkStatus(); });
  document.getElementById('test-new').addEventListener('click', () => {
    clearTimeout(timer); registrationId = null; requestKey = crypto.randomUUID();
    statusRequest++;
    localStorage.removeItem('test-registration-id'); localStorage.removeItem('test-request-key');
    confirmation.hidden = true; refresh.hidden = true; form.reset();
    updateParticipantRules();
    showNumber(null);
    updateAmount();
    status.textContent = 'New test. Previous entries remain saved for this browser session.';
  });
  async function initialize() {
    try {
      await api('/api/demo/config');
      const config = await api('/api/payments/config');
      ready = config.enabled; submit.disabled = !ready;
      paymentConfig = config;
      updateAmount();
      status.textContent = ready ? 'Razorpay TEST mode. No real payment or valid race entry.' : 'Razorpay test checkout is awaiting configuration.';
      if (registrationId) await checkStatus();
    } catch { status.textContent = 'Test checkout is unavailable. Please retry later.'; }
  }
  initialize();
})();