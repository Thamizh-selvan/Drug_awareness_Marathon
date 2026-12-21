(() => {
  const login = document.getElementById('login-form');
  const workspace = document.getElementById('workspace');
  const search = document.getElementById('event-search');
  const statusForm = document.getElementById('event-status-form');
  const save = document.getElementById('event-save');
  const rows = document.getElementById('event-rows');
  const fields = ['tshirt_given', 'goodies_given', 'attended'];
  let csrf = '';
  let idleSeconds = 900;
  let idleTimer;
  let request;
  let sequence = 0;
  let page = 1;
  let items = [];
  let selected;
  let saving = false;
  function message(text, error = false) {
    const notice = document.getElementById('event-notice');
    notice.textContent = text; notice.classList.toggle('error', error);
  }
  function clearParticipant() {
    selected = null; statusForm.reset(); save.disabled = true;
    document.getElementById('event-participant').hidden = true;
    document.getElementById('event-participant-number').textContent = '';
    document.getElementById('event-participant-details').replaceChildren();
    fields.forEach(field => { document.getElementById(`event-time-${field}`).textContent = ''; });
  }
  function lock(locked) {
    saving = locked;
    for (const element of search.elements) element.disabled = locked;
    document.getElementById('event-status-fields').disabled = locked;
    document.getElementById('event-close').disabled = locked;
    rows.querySelectorAll('button').forEach(button => { button.disabled = locked; });
    for (const identifier of ['event-previous', 'event-next-page']) document.getElementById(identifier).disabled = locked || document.getElementById(identifier).dataset.unavailable === 'true';
    statusForm.setAttribute('aria-busy', String(locked));
  }
  function showLogin(text = 'Sign in to continue.') {
    csrf = ''; sequence++; request?.abort(); clearTimeout(idleTimer);
    clearParticipant(); lock(false); search.reset(); items = []; rows.replaceChildren();
    document.querySelectorAll('[id^="event-total-"], [id^="event-pending-"]').forEach(element => { element.textContent = '-'; });
    document.getElementById('event-result-count').textContent = '';
    document.getElementById('event-page').textContent = ''; message('');
    document.getElementById('notice').textContent = text;
    workspace.hidden = true; document.getElementById('login-view').hidden = false;
    document.getElementById('logout').hidden = true; login.reset();
  }
  function touch() {
    clearTimeout(idleTimer); idleTimer = setTimeout(() => showLogin('Session expired. Sign in again.'), idleSeconds * 1000);
  }
  async function api(path, options = {}) {
    const response = await fetch(`/api/organiser/${path}`, {
      ...options, credentials: 'same-origin', cache: 'no-store', signal: options.signal || AbortSignal.timeout(15000),
      headers: { 'Content-Type': 'application/json', 'X-Demo-Request': '1', 'X-Organiser-CSRF': csrf }
    });
    if (!response.ok) {
      if (response.status === 401) showLogin('Session expired. Sign in again.');
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === 'string' ? data.detail : 'The request could not be completed.');
    }
    if (csrf) touch();
    return response.status === 204 ? null : response.json();
  }
  function showParticipant(item) {
    clearParticipant(); selected = item;
    document.getElementById('event-participant-number').textContent = item.registration_number;
    const details = document.getElementById('event-participant-details');
    for (const [label, value] of [['Participant', item.name], ['Printing name', item.tshirt_name], ['Category', item.category.toUpperCase()], ['T-shirt size', item.shirt_size], ['Phone', item.phone]]) {
      const term = document.createElement('dt'); term.textContent = label;
      const description = document.createElement('dd'); description.textContent = value || '-'; details.append(term, description);
    }
    for (const field of fields) {
      statusForm.elements.namedItem(field).checked = item[field];
      const timestamp = item[`${field}_at`];
      document.getElementById(`event-time-${field}`).textContent = timestamp ? `Recorded ${new Date(timestamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' })} IST` : field === 'attended' ? 'Not attended' : 'Not given';
    }
    document.getElementById('event-participant').hidden = false;
  }
  function render(result) {
    items = result.items; rows.replaceChildren();
    for (const field of ['participants', ...fields]) document.getElementById(`event-total-${field}`).textContent = result.totals[field];
    for (const field of fields) document.getElementById(`event-pending-${field}`).textContent = result.pending[field];
    for (const [index, item] of items.entries()) {
      const row = document.createElement('tr');
      for (const value of [`${item.registration_number}\n${item.name}`, `${item.category.toUpperCase()} / ${item.shirt_size}`, item.tshirt_given ? 'Given' : 'Pending', item.goodies_given ? 'Given' : 'Pending', item.attended ? 'Attended' : 'Not attended']) {
        const cell = document.createElement('td'); cell.textContent = value; row.append(cell);
      }
      const cell = document.createElement('td'); const button = document.createElement('button');
      button.type = 'button'; button.className = 'icon-button'; button.dataset.index = index;
      button.title = `Open ${item.registration_number}`; button.setAttribute('aria-label', button.title);
      const icon = document.createElement('img'); icon.src = '/admin-details.svg'; icon.alt = ''; icon.width = 18; icon.height = 18;
      button.append(icon); cell.append(button); row.append(cell); rows.append(row);
    }
    document.getElementById('event-result-count').textContent = `${result.total} matching participants`;
    document.getElementById('event-empty').hidden = !!items.length;
    document.getElementById('event-page').textContent = `Page ${page} of ${Math.max(1, Math.ceil(result.total / result.page_size))}`;
    document.getElementById('event-previous').dataset.unavailable = String(page <= 1);
    document.getElementById('event-next-page').dataset.unavailable = String(page * result.page_size >= result.total);
    lock(false);
  }
  async function load({ saved = null } = {}) {
    if (!csrf) return false;
    request?.abort(); request = new AbortController(); const current = ++sequence;
    clearParticipant(); rows.replaceChildren(); items = []; message('Loading participants...');
    const params = new URLSearchParams(new FormData(search));
    if (!params.get('number')) params.delete('number');
    params.set('page', page); params.set('page_size', '25');
    try {
      const result = await api(`event-day?${params}`, { signal: AbortSignal.any([request.signal, AbortSignal.timeout(15000)]) });
      if (current !== sequence || !csrf) return false;
      if (page > 1 && !result.items.length) { page = 1; return load({ saved }); }
      render(result);
      if (saved) showParticipant(saved);
      else if (params.has('number') && items.length === 1) showParticipant(items[0]);
      message(saved ? `Saved for ${saved.registration_number}.` : items.length ? '' : 'No confirmed participants match these filters.');
      return true;
    } catch (error) {
      if (current === sequence && csrf && error.name !== 'AbortError') message(error.message, true);
      return false;
    }
  }
  async function start(session) {
    csrf = session.csrf; idleSeconds = session.idle_seconds; touch(); login.reset();
    document.getElementById('login-view').hidden = true; workspace.hidden = false;
    document.getElementById('logout').hidden = false; document.getElementById('notice').textContent = ''; page = 1; await load();
  }
  login.addEventListener('submit', async event => {
    event.preventDefault(); if (!login.reportValidity()) return;
    const button = document.getElementById('login-submit'); button.disabled = true;
    try { await start(await api('login', { method: 'POST', body: JSON.stringify({ password: login.elements.password.value }) })); }
    catch (error) { showLogin(error.message); }
    finally { button.disabled = false; }
  });
  document.getElementById('logout').addEventListener('click', async () => {
    try { await api('logout', { method: 'POST' }); showLogin('Signed out.'); }
    catch (error) { showLogin(error.message); }
  });
  search.addEventListener('submit', event => { event.preventDefault(); if (!saving && search.reportValidity()) { page = 1; load(); } });
  search.addEventListener('change', event => { if (!saving && event.target.tagName === 'SELECT' && search.reportValidity()) { page = 1; load(); } });
  document.getElementById('event-number').addEventListener('input', () => { sequence++; request?.abort(); clearParticipant(); rows.replaceChildren(); items = []; message(''); });
  search.addEventListener('reset', event => {
    if (saving) { event.preventDefault(); return; }
    queueMicrotask(() => { if (csrf) { page = 1; load(); document.getElementById('event-number').focus(); } });
  });
  document.getElementById('event-close').addEventListener('click', () => { if (!saving) { clearParticipant(); message(''); } });
  rows.addEventListener('click', event => {
    const button = event.target.closest('button[data-index]');
    if (!button || saving) return;
    showParticipant(items[Number(button.dataset.index)]); message(''); document.getElementById('event-participant').scrollIntoView({ block: 'nearest' });
  });
  for (const [identifier, delta] of [['event-previous', -1], ['event-next-page', 1]]) document.getElementById(identifier).addEventListener('click', () => { if (!saving) { page += delta; load(); } });
  statusForm.addEventListener('change', () => {
    if (!selected || saving) return;
    save.disabled = !fields.some(field => statusForm.elements.namedItem(field).checked !== selected[field]);
    message(save.disabled ? '' : 'Unsaved changes.');
  });
  statusForm.addEventListener('submit', async event => {
    event.preventDefault(); if (!selected || saving || save.disabled) return;
    const session = csrf; const snapshot = selected;
    const payload = { revision: snapshot.revision, registration_revision: snapshot.registration_revision };
    for (const field of fields) payload[field] = statusForm.elements.namedItem(field).checked;
    lock(true); save.disabled = true; message('Saving statuses...');
    try {
      const saved = await api(`event-day/${snapshot.id}`, { method: 'PATCH', body: JSON.stringify(payload) });
      if (csrf !== session || !csrf) return;
      lock(false); await load({ saved });
    } catch (error) {
      if (csrf === session && csrf) { clearParticipant(); message(`${error.message} Search again to check saved statuses before retrying.`, true); }
    } finally { if (csrf === session) lock(false); }
  });
  api('session').then(start).catch(error => showLogin(error.message));
  window.addEventListener('pagehide', () => showLogin());
})();