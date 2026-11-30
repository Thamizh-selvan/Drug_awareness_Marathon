(() => {
  const loginView = document.getElementById('login-view');
  const workspace = document.getElementById('workspace');
  const loginForm = document.getElementById('login-form');
  const filters = document.getElementById('filters');
  const notice = document.getElementById('notice');
  const rows = document.getElementById('registration-rows');
  const logout = document.getElementById('logout');
  const exportButton = document.getElementById('export');
  const dialog = document.getElementById('registration-details');
  let csrf = '';
  let idleSeconds = 900;
  let idleTimer;
  let searchTimer;
  let page = 1;
  let total = 0;
  let sequence = 0;
  let currentRequest;
  let items = [];

  function message(text, error = false) {
    notice.textContent = text;
    notice.classList.toggle('error', error);
  }
  function showLogin(text = 'Sign in to continue.') {
    sequence++;
    currentRequest?.abort();
    clearTimeout(idleTimer);
    clearTimeout(searchTimer);
    csrf = ''; items = []; total = 0; page = 1;
    rows.replaceChildren();
    document.getElementById('detail-values').replaceChildren();
    document.getElementById('result-count').textContent = '';
    dialog.close(); filters.reset();
    workspace.hidden = true; logout.hidden = true; loginView.hidden = false;
    loginForm.reset(); message(text);
  }
  function touchSession() {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => showLogin('Session expired. Sign in again.'), idleSeconds * 1000);
  }
  async function api(path, options = {}) {
    const response = await fetch(path, {
      ...options, credentials: 'same-origin', cache: 'no-store',
      signal: options.signal || AbortSignal.timeout(15000),
      headers: { 'Content-Type': 'application/json', 'X-Demo-Request': '1', 'X-Admin-CSRF': csrf, ...options.headers }
    });
    if (!response.ok) {
      if (response.status === 401) showLogin('Session expired. Sign in again.');
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === 'string' ? data.detail : 'The request could not be completed.');
    }
    if (csrf) touchSession();
    return response;
  }
  function parameters(includePage = true) {
    const params = new URLSearchParams(new FormData(filters));
    if (includePage) {
      params.set('page', page);
      params.set('page_size', document.getElementById('page-size').value);
    }
    return params;
  }
  function money(paise, currency = 'INR') {
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency }).format(paise / 100);
  }
  function date(value) {
    return new Date(value).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
  }
  function cell(row, value) {
    const element = document.createElement('td');
    element.textContent = value ?? '-'; row.append(element); return element;
  }
  function render() {
    rows.replaceChildren();
    for (const [index, item] of items.entries()) {
      const row = document.createElement('tr');
      const participant = cell(row, '');
      const name = document.createElement('strong'); name.textContent = item.name;
      const source = document.createElement('small'); source.textContent = item.source === 'razorpay' ? 'Razorpay test' : 'Simulator';
      participant.append(name, source);
      const contact = cell(row, item.phone || '-');
      const email = document.createElement('small'); email.textContent = item.email; contact.append(email);
      cell(row, item.category.toUpperCase()); cell(row, item.shirt_size); cell(row, money(item.amount_paise, item.currency));
      const status = document.createElement('span'); status.className = `status ${item.status.toLowerCase()}`; status.textContent = item.status.replaceAll('_', ' ');
      cell(row, '').append(status); cell(row, item.bib); cell(row, date(item.created_at));
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'icon-button'; button.dataset.index = index;
      button.title = 'Registration details'; button.setAttribute('aria-label', `Details for ${item.name}`);
      const icon = document.createElement('img'); icon.src = '/admin-details.svg'; icon.alt = ''; icon.width = 18; icon.height = 18; button.append(icon);
      cell(row, '').append(button); rows.append(row);
    }
    const pageSize = Number(document.getElementById('page-size').value);
    document.getElementById('result-count').textContent = `${total} registration${total === 1 ? '' : 's'}`;
    document.getElementById('page-number').textContent = `Page ${page} of ${Math.max(1, Math.ceil(total / pageSize))}`;
    document.getElementById('previous').disabled = page <= 1;
    document.getElementById('next').disabled = page * pageSize >= total;
    document.getElementById('empty').hidden = items.length !== 0;
  }
  async function load() {
    if (!csrf) return;
    currentRequest?.abort(); currentRequest = new AbortController();
    const current = ++sequence;
    workspace.setAttribute('aria-busy', 'true'); message('Loading registrations...');
    try {
      const response = await api(`/api/admin/registrations?${parameters()}`, { signal: AbortSignal.any([currentRequest.signal, AbortSignal.timeout(15000)]) });
      const result = await response.json();
      if (current !== sequence || !csrf) return;
      items = result.items; total = result.total;
      if (page > 1 && !items.length) { page = 1; await load(); return; }
      render(); message('');
    } catch (error) {
      if (current === sequence && error.name !== 'AbortError') {
        items = []; rows.replaceChildren(); message(error.message, true);
      }
    } finally { if (current === sequence) workspace.removeAttribute('aria-busy'); }
  }
  async function start(session) {
    csrf = session.csrf; idleSeconds = session.idle_seconds;
    loginForm.reset(); loginView.hidden = true; workspace.hidden = false; logout.hidden = false;
    touchSession(); await load();
  }
  loginForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (!loginForm.reportValidity()) return;
    const button = document.getElementById('login-submit'); button.disabled = true;
    message('Signing in...');
    try {
      const response = await api('/api/admin/login', { method: 'POST', body: JSON.stringify({ password: loginForm.elements.password.value }) });
      await start(await response.json());
    } catch (error) { loginForm.reset(); message(error.message, true); }
    finally { button.disabled = false; }
  });
  logout.addEventListener('click', async () => {
    logout.disabled = true;
    try { await api('/api/admin/logout', { method: 'POST' }); showLogin('Signed out.'); }
    catch (error) { message(error.message, true); }
    finally { logout.disabled = false; }
  });
  filters.addEventListener('submit', event => { event.preventDefault(); clearTimeout(searchTimer); page = 1; load(); });
  filters.addEventListener('input', event => {
    if (event.target.name !== 'query') return;
    clearTimeout(searchTimer); searchTimer = setTimeout(() => { page = 1; load(); }, 300);
  });
  filters.addEventListener('change', event => { if (event.target.tagName === 'SELECT') { page = 1; load(); } });
  filters.addEventListener('reset', () => { clearTimeout(searchTimer); if (csrf) setTimeout(() => { page = 1; load(); }, 0); });
  document.getElementById('page-size').addEventListener('change', () => { page = 1; load(); });
  document.getElementById('previous').addEventListener('click', () => { if (page > 1) { page--; load(); } });
  document.getElementById('next').addEventListener('click', () => { page++; load(); });
  rows.addEventListener('click', event => {
    const button = event.target.closest('button[data-index]');
    if (!button) return;
    const item = items[Number(button.dataset.index)];
    const values = document.getElementById('detail-values'); values.replaceChildren();
    const fields = [
      ['Registration ID', item.id], ['Participant', item.name], ['Phone', item.phone], ['Email', item.email],
      ['Source', item.source], ['Category', item.category.toUpperCase()], ['T-shirt size', item.shirt_size],
      ['Amount', money(item.amount_paise, item.currency)], ['Payment status', item.status], ['Bib', item.bib],
      ['Registered', date(item.created_at)], ['Razorpay order', item.order_id], ['Razorpay payment', item.payment_id],
      ['Refunded', money(item.refunded_paise, item.currency)], ['Email status', item.email_status], ['PDF generated', item.pdf_ready ? 'Yes' : 'No']
    ];
    for (const [label, value] of fields) {
      const term = document.createElement('dt'); term.textContent = label;
      const detail = document.createElement('dd'); detail.textContent = value || '-'; values.append(term, detail);
    }
    dialog.showModal();
  });
  document.getElementById('close-details').addEventListener('click', () => dialog.close());
  exportButton.addEventListener('click', async () => {
    const session = csrf; exportButton.disabled = true; message('Preparing Excel export...');
    try {
      const response = await api(`/api/admin/export?${parameters(false)}`, { method: 'POST', signal: AbortSignal.timeout(60000) });
      const blob = await response.blob();
      if (!csrf || csrf !== session) return;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a'); link.href = url; link.download = 'registrations.xlsx';
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000); message('Excel export downloaded.');
    } catch (error) { message(error.message, true); }
    finally { exportButton.disabled = false; }
  });
  api('/api/admin/session').then(response => response.json()).then(start).catch(error => {
    showLogin(error.message === 'Administrator sign-in required.' ? 'Sign in to continue.' : error.message);
  });
  window.addEventListener('pagehide', () => showLogin());
})();