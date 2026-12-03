(() => {
  if (document.body.dataset.paymentMode === 'live') return;
  const form = document.getElementById('demo-form');
  const start = document.getElementById('demo-start');
  const availability = document.getElementById('demo-availability');
  const feedback = document.getElementById('demo-feedback');
  const modal = document.getElementById('demo-checkout');
  const modalStatus = document.getElementById('checkout-status');
  const close = document.getElementById('checkout-close');
  const outcomes = document.getElementById('checkout-outcomes');
  const clear = document.getElementById('demo-clear');
  let currentOrder = null;
  let requestKey = null;
  let submittedPayload = null;
  let busy = false;
  let restoringBib = false;
  const states = { pending: 'Awaiting simulation', success: 'Demo payment successful', failed: 'Demo payment failed', cancelled: 'Demo payment cancelled' };

  function money(amount, currency) {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency }).format(amount / 100);
  }

  async function api(path, options = {}) {
    let response;
    try {
      response = await fetch(path, {
        ...options,
        headers: { 'Content-Type': 'application/json', 'X-Demo-Request': '1' },
        signal: AbortSignal.timeout(10000)
      });
    } catch {
      throw new Error('The demo server is unavailable or waking up. Your last request may have been saved; retry in a minute to check it.');
    }
    if (response.status === 204) return null;
    if (response.status === 429) throw new Error('Too many demo attempts. Please wait a minute before trying again.');
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the test name, category, size and demo consent.');
    return data;
  }

  function setBusy(value) {
    busy = value;
    start.disabled = value;
    close.disabled = value;
    clear.disabled = value;
    outcomes.querySelectorAll('button').forEach(button => button.disabled = value);
    form.querySelectorAll('input, select').forEach(input => input.disabled = value);
    document.querySelectorAll('input[name="category"]').forEach(input => input.disabled = value);
  }

  function showBib(order) {
    document.getElementById('runner-name').value = order.name;
    document.getElementById('shirt-size').value = order.shirt_size;
    document.getElementById('runner-phone').value = (order.phone || '').replace(/^\+91/, '');
    const lane = [...document.querySelectorAll('input[name="category"]')].find(input => input.value === order.category);
    if (lane) {
      lane.checked = true;
      restoringBib = true;
      lane.dispatchEvent(new Event('change', { bubbles: true }));
      restoringBib = false;
    }
    document.getElementById('bib-name').textContent = order.name;
    document.getElementById('bib-category').textContent = order.category_label;
    document.getElementById('bib-shirt').textContent = 'T-shirt: ' + order.shirt_size;
    const number = document.getElementById('bib-number');
    number.textContent = order.bib || 'AK 260000';
    number.style.fontSize = order.bib ? '28px' : '';
    document.getElementById('bib-validity').textContent = 'DEMO ONLY / NOT VALID FOR ENTRY';
  }

  function openCheckout(order) {
    showBib(order);
    currentOrder = order;
    document.getElementById('checkout-amount').textContent = money(order.amount_paise, order.currency);
    document.getElementById('checkout-summary').textContent = `${order.name} / ${order.category_label} / ${window.siteI18n.t('T-shirt size')}: ${order.shirt_size}`;
    modalStatus.textContent = states[order.status];
    outcomes.hidden = order.status !== 'pending';
    if (!modal.open) modal.showModal();
  }

  window.addEventListener('event-language-changed', () => {
    if (currentOrder) document.getElementById('checkout-summary').textContent = `${currentOrder.name} / ${currentOrder.category_label} / ${window.siteI18n.t('T-shirt size')}: ${currentOrder.shirt_size}`;
  });

  async function history() {
    const orders = await api('/api/demo/registrations');
    const list = document.getElementById('demo-history');
    list.replaceChildren();
    document.getElementById('demo-records').hidden = orders.length === 0;
    orders.forEach(order => {
      const item = document.createElement('li');
      const text = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = order.name;
      const detail = document.createElement('small');
      detail.textContent = `${order.category_label} / ${states[order.status]}${order.bib ? ' / ' + order.bib : ''}`;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'demo-button secondary';
      button.textContent = order.status === 'pending' ? 'Resume demo' : 'View result';
      button.addEventListener('click', () => { if (!busy) openCheckout(order); });
      text.append(title, detail);
      item.append(text, button);
      list.append(item);
    });
  }

  function resetRequest() {
    if (restoringBib) return;
    requestKey = null;
    submittedPayload = null;
    currentOrder = null;
    document.getElementById('bib-number').textContent = 'AK 260000';
    document.getElementById('bib-number').style.fontSize = '';
    document.getElementById('bib-validity').textContent = 'PROVISIONAL / NOT VALID FOR ENTRY';
  }

  form.addEventListener('input', resetRequest);
  document.getElementById('lane-options').addEventListener('change', resetRequest);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || !form.reportValidity()) return;
    if (!document.getElementById('runner-name').value.trim()) return;
    requestKey ||= crypto.randomUUID();
    submittedPayload ||= {
      name: document.getElementById('runner-name').value.trim(),
      phone: '+91' + document.getElementById('runner-phone').value.trim(),
      category: document.querySelector('input[name="category"]:checked').value,
      shirt_size: document.getElementById('shirt-size').value,
      request_key: requestKey,
      demo_only: document.getElementById('demo-consent').checked
    };
    setBusy(true);
    feedback.textContent = 'Saving demo entry...';
    try {
      const order = await api('/api/demo/registrations', { method: 'POST', body: JSON.stringify(submittedPayload) });
      openCheckout(order);
      feedback.textContent = 'Demo entry saved locally. No real payment has been made.';
      await history();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      setBusy(false);
    }
  });

  outcomes.addEventListener('click', async event => {
    const button = event.target.closest('[data-outcome]');
    if (!button || busy || !currentOrder) return;
    const orderId = currentOrder.id;
    setBusy(true);
    modalStatus.textContent = 'Saving simulated result...';
    try {
      const result = await api(`/api/demo/registrations/${orderId}/payment`, { method: 'POST', body: JSON.stringify({ outcome: button.dataset.outcome }) });
      showBib(result);
      currentOrder = result;
      requestKey = null;
      submittedPayload = null;
      outcomes.hidden = true;
      modalStatus.textContent = states[result.status] + '. No money was charged.';
      feedback.textContent = result.bib ? `${result.bib} saved. This is not a race entry.` : states[result.status] + '. You can start another demo.';
      await history();
    } catch (error) {
      modalStatus.textContent = error.message;
    } finally {
      setBusy(false);
    }
  });

  close.addEventListener('click', () => modal.close());
  modal.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
  modal.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      if (!busy) modal.close();
    }
  });
  clear.addEventListener('click', async () => {
    if (busy) return;
    setBusy(true);
    try {
      await api('/api/demo/registrations', { method: 'DELETE' });
      resetRequest();
      feedback.textContent = 'Your local demo entries have been cleared.';
      await history();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      setBusy(false);
    }
  });

  async function initialize() {
    if (location.protocol === 'file:') {
      availability.textContent = 'Checkout needs the local server. Open http://127.0.0.1:8787 to try the demo.';
      return;
    }
    try {
      const event = await api('/api/event');
      const details = event.event;
      const date = new Intl.DateTimeFormat('en-IN', { dateStyle: 'full', timeZone: 'UTC' }).format(new Date(details.date + 'T00:00:00Z'));
      window.dispatchEvent(new CustomEvent('demo-event-loaded', { detail: {
        name: details.name_en, nameTamil: details.name_ta, tagline: details.tagline_en,
        taglineTamil: details.tagline_ta, edition: details.edition, date,
        venue: details.venue, instagram: details.instagram,
        prize: 'INR ' + new Intl.NumberFormat('en-IN').format(details.total_prize_inr),
        categories: event.categories.map(category => ({ id: category.id, label: category.label, distance: String(category.distance_km), unit: 'KM' }))
      } }));
      const config = await api('/api/demo/config');
      const updateAmount = () => {
        const category = document.querySelector('input[name="category"]:checked').value;
        availability.textContent = `Test amount: ${money(config.amounts_paise[category], config.currency)}. No real charge.`;
        if (config.ephemeral_storage) availability.textContent += ' Test details only. Saved entries may disappear when this free demo sleeps, restarts or redeploys.';
      };
      document.getElementById('lane-options').addEventListener('change', updateAmount);
      updateAmount();
      await history();
      start.disabled = false;
    } catch {
      availability.textContent = 'Demo checkout is unavailable or waking up. Please reload in a minute.';
    }
  }
  initialize();
})();