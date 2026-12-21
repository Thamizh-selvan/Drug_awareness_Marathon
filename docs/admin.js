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
  const cashDialog = document.getElementById('cash-dialog');
  const cashForm = document.getElementById('cash-form');
  const editDialog = document.getElementById('edit-dialog');
  const editForm = document.getElementById('edit-form');
  const cashPreview = document.getElementById('cash-preview');
  const deleteButton = document.getElementById('delete-selected');
  const selectPage = document.getElementById('select-page');
  const deleteDialog = document.getElementById('delete-dialog');
  const deleteForm = document.getElementById('delete-form');
  const deleteConfirmation = document.getElementById('delete-confirmation');
  const confirmDelete = document.getElementById('confirm-delete');
  const cancelDelete = document.getElementById('cancel-delete');
  const deleteEntries = document.getElementById('delete-entries');
  const selectedEntries = new Map();
  let deleteSnapshot = [];
  let deleting = false;
  let selectedItem;
  let cashKey;
  let cashPlayers = [];
  let cashTotal = 0;
  let importSequence = 0;
  let importing = false;
  let cashSaving = false;
  let csrf = '';
  let idleSeconds = 900;
  let idleTimer;
  let searchTimer;
  let page = 1;
  let total = 0;
  let sequence = 0;
  let currentRequest;
  let items = [];
  const eventSearch = document.getElementById('event-search');
  const eventNumber = document.getElementById('event-number');
  const eventStatusForm = document.getElementById('event-status-form');
  const eventNotice = document.getElementById('event-notice');
  const eventSave = document.getElementById('event-save');
  const eventFields = ['tshirt_given', 'goodies_given', 'attended'];
  let eventItem;
  let eventRequest;
  let eventSequence = 0;
  let eventSaving = false;

  function eventMessage(text, error = false) {
    eventNotice.textContent = text; eventNotice.classList.toggle('error', error);
  }
  function clearEventParticipant() {
    eventSequence++; eventRequest?.abort(); eventItem = null;
    document.getElementById('event-participant').hidden = true;
    document.getElementById('event-participant-number').textContent = '';
    document.getElementById('event-participant-details').replaceChildren();
    eventStatusForm.reset(); eventSave.disabled = true;
    eventStatusForm.removeAttribute('aria-busy');
    eventFields.forEach(field => { document.getElementById(`event-time-${field}`).textContent = ''; });
    eventMessage('');
  }
  function lockEventControls(locked) {
    eventSaving = locked;
    document.getElementById('event-status-fields').disabled = locked;
    for (const element of eventSearch.elements) element.disabled = locked;
    document.querySelectorAll('[data-workspace-tab]').forEach(button => { button.disabled = locked; });
  }
  function renderEventParticipant(item) {
    eventItem = item;
    document.getElementById('event-participant-number').textContent = item.registration_number;
    const details = document.getElementById('event-participant-details'); details.replaceChildren();
    for (const [label, value] of [['Participant', item.name], ['Printing name', item.tshirt_name], ['Category', item.category.toUpperCase()], ['T-shirt size', item.shirt_size], ['Phone', item.phone]]) {
      const term = document.createElement('dt'); term.textContent = label;
      const description = document.createElement('dd'); description.textContent = value || '-';
      details.append(term, description);
    }
    for (const field of eventFields) {
      eventStatusForm.elements.namedItem(field).checked = item[field];
      const timestamp = item[`${field}_at`];
      document.getElementById(`event-time-${field}`).textContent = timestamp ? `Recorded ${new Date(timestamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' })} IST` : field === 'attended' ? 'Not attended' : 'Not given';
    }
    document.getElementById('event-participant').hidden = false;
    eventSave.disabled = true;
  }
  async function loadEventParticipant() {
    if (!csrf || eventSaving) return;
    clearEventParticipant();
    const current = eventSequence;
    eventRequest = new AbortController();
    eventMessage('Loading event day...');
    const number = eventNumber.value;
    try {
      const response = await api(`/api/admin/event-day${number ? `?number=${encodeURIComponent(number)}` : ''}`, { signal: AbortSignal.any([eventRequest.signal, AbortSignal.timeout(15000)]) });
      const result = await response.json();
      if (current !== eventSequence || !csrf) return;
      for (const field of ['participants', ...eventFields]) document.getElementById(`event-total-${field}`).textContent = result.totals[field];
      if (result.items.length === 1) { renderEventParticipant(result.items[0]); eventMessage(''); }
      else eventMessage(number ? 'No confirmed participant found for this number.' : '');
    } catch (error) {
      if (current === eventSequence && csrf && error.name !== 'AbortError') eventMessage(error.message, true);
    }
  }
  eventSearch.addEventListener('submit', event => {
    event.preventDefault();
    if (!eventSaving && eventSearch.reportValidity()) loadEventParticipant();
  });
  eventNumber.addEventListener('input', () => { if (!eventSaving) clearEventParticipant(); });
  eventSearch.addEventListener('reset', event => {
    if (eventSaving) { event.preventDefault(); return; }
    clearEventParticipant(); eventNumber.focus();
  });
  eventStatusForm.addEventListener('change', () => {
    if (!eventItem || eventSaving) return;
    const changed = eventFields.some(field => eventStatusForm.elements.namedItem(field).checked !== eventItem[field]);
    eventSave.disabled = !changed; eventMessage(changed ? 'Unsaved changes.' : '');
  });
  eventStatusForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (!eventItem || eventSaving || eventSave.disabled) return;
    const snapshot = eventItem;
    const session = csrf;
    const payload = { revision: snapshot.revision, registration_revision: snapshot.registration_revision };
    for (const field of eventFields) payload[field] = eventStatusForm.elements.namedItem(field).checked;
    lockEventControls(true); eventSave.disabled = true;
    eventStatusForm.setAttribute('aria-busy', 'true'); eventMessage('Saving statuses...');
    try {
      const response = await api(`/api/admin/event-day/${snapshot.id}`, { method: 'PATCH', body: JSON.stringify(payload) });
      const saved = await response.json();
      if (csrf !== session || !csrf) return;
      for (const field of eventFields) {
        const counter = document.getElementById(`event-total-${field}`);
        counter.textContent = Number(counter.textContent) + Number(saved[field]) - Number(snapshot[field]);
      }
      renderEventParticipant(saved); eventMessage(`Saved for ${saved.registration_number}.`);
    } catch (error) {
      if (csrf === session && csrf) {
        clearEventParticipant(); eventMessage(`${error.message} Search again to check the saved statuses before retrying.`, true);
      }
    } finally {
      if (csrf === session) { lockEventControls(false); eventStatusForm.removeAttribute('aria-busy'); }
    }
  });
  function selectWorkspaceTab(name) {
    if (eventSaving) return;
    document.querySelectorAll('[data-workspace-tab]').forEach(button => {
      const selected = button.dataset.workspaceTab === name;
      button.setAttribute('aria-selected', String(selected)); button.tabIndex = selected ? 0 : -1;
      document.getElementById(button.getAttribute('aria-controls')).hidden = !selected;
    });
    clearEventParticipant();
    if (name === 'event-day') {
      sequence++; currentRequest?.abort(); clearTimeout(searchTimer); workspace.removeAttribute('aria-busy'); message('');
      eventSearch.reset(); loadEventParticipant(); eventNumber.focus();
    } else load();
  }
  document.querySelectorAll('[data-workspace-tab]').forEach(button => {
    button.addEventListener('click', () => selectWorkspaceTab(button.dataset.workspaceTab));
    button.addEventListener('keydown', event => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const name = event.key === 'Home' ? 'registrations' : event.key === 'End' ? 'event-day' : button.dataset.workspaceTab === 'registrations' ? 'event-day' : 'registrations';
      selectWorkspaceTab(name); document.getElementById(`${name}-tab`).focus();
    });
  });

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
    clearEventParticipant(); lockEventControls(false); eventSearch.reset();
    for (const field of ['participants', ...eventFields]) document.getElementById(`event-total-${field}`).textContent = '-';
    document.querySelectorAll('[data-workspace-tab]').forEach(button => {
      const selected = button.dataset.workspaceTab === 'registrations';
      button.setAttribute('aria-selected', String(selected)); button.tabIndex = selected ? 0 : -1;
      document.getElementById(button.getAttribute('aria-controls')).hidden = !selected;
    });
    deleting = false; deleteSnapshot = []; selectedEntries.clear();
    deleteDialog.close(); deleteForm.reset(); deleteEntries.replaceChildren(); updateSelection();
    rows.replaceChildren();
    document.getElementById('detail-values').replaceChildren();
    document.getElementById('result-count').textContent = '';
    document.getElementById('differently-abled-count').textContent = '';
    document.getElementById('detail-whatsapp').replaceChildren();
    dialog.close(); filters.reset();
    cashDialog.close(); editDialog.close(); cashForm.reset(); editForm.reset();
    selectedItem = null; cashPlayers = []; cashKey = null; importSequence++;
    cashPreview.replaceChildren(); document.getElementById('cash-results').replaceChildren();
    document.getElementById('cash-file').value = '';
    document.getElementById('edit-title').textContent = 'Edit participant';
    document.getElementById('cash-notice').textContent = '';
    document.getElementById('edit-notice').textContent = '';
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
  function displayBib(item) {
    return item.bib || (item.source === 'cash' && item.status === 'PAID_CASH' ? item.registration_number : null);
  }
  function totalPaid(item) {
    return item.amount_paise + (item.upgrade_cash_paise || 0);
  }
  function whatsappLink(item) {
    if (item.source !== 'cash' || item.status !== 'PAID_CASH' || !item.registration_number || !/^\+?91[6-9][0-9]{9}$/.test(item.phone || '')) return null;
    const event = document.body.dataset;
    const start = new Date(event.eventStart);
    const eventDate = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'long' }).format(start);
    const eventTime = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', hour: 'numeric', minute: '2-digit', hour12: true }).format(start).toUpperCase();
    const draft = [
      `Hello ${item.name},`,
      `Your registration for ${event.eventName} is confirmed.`,
      `Payment received by cash: ${money(totalPaid(item), item.currency)}.`,
      `BIB / T-shirt number: ${item.registration_number}`,
      `Category: ${item.category.toUpperCase()}`,
      `Date: ${eventDate}`,
      `Start: ${eventTime} IST`,
      `Venue: ${event.eventVenue}`,
      'See you at the starting line!'
    ].join('\n');
    const url = new URL(`https://wa.me/${item.phone.replace(/^\+/, '')}`);
    url.searchParams.set('text', draft);
    const link = document.createElement('a');
    link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
    link.className = 'cash-whatsapp'; link.textContent = 'Send confirmation on WhatsApp';
    return link;
  }
  function render() {
    rows.replaceChildren();
    for (const [index, item] of items.entries()) {
      const row = document.createElement('tr');
      const selection = cell(row, ''); selection.className = 'selection-cell';
      const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.dataset.deleteIndex = index;
      checkbox.setAttribute('aria-label', `Select ${item.name}`); selection.append(checkbox);
      const participant = cell(row, '');
      const name = document.createElement('strong'); name.textContent = item.name;
      const source = document.createElement('small'); source.textContent = [item.registration_number, item.source === 'cash' ? 'Paid by cash' : item.source === 'razorpay' ? (item.payment_mode === 'live' ? 'Razorpay live' : 'Razorpay test') : 'Simulator'].filter(Boolean).join(' / ');
      participant.append(name, source);
      if (item.can_delete !== true) {
        const reason = document.createElement('small'); reason.className = 'deletion-protection'; reason.id = `delete-reason-${index}`;
        reason.textContent = item.deletion_blocked_reason || 'Deletion is not available for this entry.';
        participant.append(reason); checkbox.title = reason.textContent; checkbox.setAttribute('aria-describedby', reason.id);
      }
      const whatsapp = whatsappLink(item);
      if (whatsapp) participant.append(whatsapp);
      const contact = cell(row, item.phone || '-');
      const email = document.createElement('small'); email.textContent = item.email; contact.append(email);
      cell(row, item.category.toUpperCase()); cell(row, item.shirt_size); cell(row, money(totalPaid(item), item.currency));
      const status = document.createElement('span'); status.className = `status ${item.status.toLowerCase()}`; status.textContent = item.status === 'PAID_CASH' ? 'PAID BY CASH' : item.status.replaceAll('_', ' ');
      cell(row, '').append(status); cell(row, displayBib(item)); cell(row, date(item.created_at));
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
    updateSelection();
  }
  function selectionKey(item) { return `${item.source}:${item.id}`; }
  function updateSelection() {
    const busy = deleting || workspace.getAttribute('aria-busy') === 'true';
    const eligible = items.filter(item => item.can_delete === true);
    for (const checkbox of rows.querySelectorAll('[data-delete-index]')) {
      const item = items[Number(checkbox.dataset.deleteIndex)];
      checkbox.disabled = busy || !item || item.can_delete !== true;
      checkbox.checked = Boolean(item && selectedEntries.has(selectionKey(item)));
      checkbox.closest('tr').classList.toggle('selected', checkbox.checked);
    }
    selectPage.disabled = busy || !eligible.length || !csrf;
    selectPage.checked = eligible.length > 0 && selectedEntries.size === eligible.length;
    selectPage.indeterminate = selectedEntries.size > 0 && selectedEntries.size < eligible.length;
    deleteButton.disabled = busy || !selectedEntries.size || !csrf;
    deleteButton.querySelector('span').textContent = `Delete selected (${selectedEntries.size})`;
    document.getElementById('selection-count').textContent = `${selectedEntries.size} selected on this page`;
    confirmDelete.disabled = deleting || !csrf || deleteConfirmation.value !== 'DELETE' || !deleteSnapshot.length;
    deleteConfirmation.disabled = deleting;
    cancelDelete.disabled = deleting;
  }
  rows.addEventListener('change', event => {
    const checkbox = event.target.closest('[data-delete-index]');
    if (!checkbox || checkbox.disabled) return;
    const item = items[Number(checkbox.dataset.deleteIndex)];
    if (item?.can_delete !== true) return;
    if (checkbox.checked) selectedEntries.set(selectionKey(item), item);
    else selectedEntries.delete(selectionKey(item));
    updateSelection();
  });
  selectPage.addEventListener('change', () => {
    if (selectPage.disabled) return;
    selectedEntries.clear();
    if (selectPage.checked) for (const item of items) if (item.can_delete === true) selectedEntries.set(selectionKey(item), item);
    updateSelection();
  });
  deleteButton.addEventListener('click', () => {
    if (deleteButton.disabled) return;
    deleteSnapshot = [...selectedEntries.values()]; deleteForm.reset(); deleteEntries.replaceChildren();
    for (const item of deleteSnapshot) {
      const entry = document.createElement('li'); entry.textContent = `${item.name} / ${item.category.toUpperCase()} / ${item.status} / ${item.source}`; deleteEntries.append(entry);
    }
    updateSelection(); deleteDialog.showModal(); cancelDelete.focus();
  });
  deleteConfirmation.addEventListener('input', updateSelection);
  cancelDelete.addEventListener('click', () => deleteDialog.close());
  deleteDialog.addEventListener('cancel', event => { if (deleting) event.preventDefault(); });
  deleteDialog.addEventListener('close', () => {
    deleteSnapshot = []; deleteForm.reset(); deleteEntries.replaceChildren(); updateSelection();
  });
  deleteForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (confirmDelete.disabled || !deleteForm.reportValidity()) return;
    const session = csrf;
    const payload = { confirmation: 'DELETE', entries: deleteSnapshot.map(({ id, source, revision, status }) => ({ id, source, revision, status })) };
    deleting = true; updateSelection();
    let resultMessage; let failed = false;
    try {
      const response = await api('/api/admin/registrations/delete', { method: 'POST', body: JSON.stringify(payload) });
      const result = await response.json(); resultMessage = `${result.deleted} registration${result.deleted === 1 ? '' : 's'} permanently deleted.`;
    } catch (error) { resultMessage = `${error.message} Refresh and review the list before trying again.`; failed = true; }
    finally {
      if (csrf === session) {
        deleting = false; deleteDialog.close(); selectedEntries.clear();
        await load(); message(resultMessage, failed); document.getElementById('refresh').focus();
      }
    }
  });
  async function load() {
    if (!csrf) return;
    selectedEntries.clear();
    if (!deleting) deleteDialog.close();
    currentRequest?.abort(); currentRequest = new AbortController();
    const current = ++sequence;
    workspace.setAttribute('aria-busy', 'true'); message('Loading registrations...');
    updateSelection();
    try {
      const response = await api(`/api/admin/registrations?${parameters()}`, { signal: AbortSignal.any([currentRequest.signal, AbortSignal.timeout(15000)]) });
      const result = await response.json();
      if (current !== sequence || !csrf) return;
      items = result.items; total = result.total;
      document.getElementById('differently-abled-count').textContent = `Differently-abled opt-ins (paid, matching filters): ${result.differently_abled_paid_count ?? 0}`;
      if (page > 1 && !items.length) { page = 1; await load(); return; }
      render(); message('');
    } catch (error) {
      if (current === sequence && error.name !== 'AbortError') {
        items = []; rows.replaceChildren(); message(error.message, true);
        document.getElementById('differently-abled-count').textContent = '';
      }
    } finally { if (current === sequence) { workspace.removeAttribute('aria-busy'); updateSelection(); } }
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
    selectedItem = item;
    document.getElementById('edit-participant').hidden = !['cash', 'razorpay'].includes(item.source);
    const values = document.getElementById('detail-values'); values.replaceChildren();
    const fields = [
      ['Registration ID', item.id], ['Participant', item.name], ['WhatsApp number', item.phone], ['Email', item.email],
      ['T-shirt printing name', item.tshirt_name], ['Date of birth', item.date_of_birth], ['Prize division', item.prize_division],
      ['Age on race day', item.race_day_age ?? 'Not recorded'], ['Competitive prize age eligibility', item.competitive_prize_eligible == null ? 'Not recorded' : item.competitive_prize_eligible ? 'Eligible (subject to verification)' : 'Not eligible'],
      ['Rules version', item.policy_version || 'Not recorded'], ['Acknowledged at', item.policy_accepted_at ? date(item.policy_accepted_at) : 'Not recorded'],
      ['Rules accepted', item.rules_acknowledged ? 'Yes' : 'Not recorded'], ['No-refund policy accepted', item.no_refund_acknowledged ? 'Yes' : 'Not recorded'],
      ['Instagram self-confirmed', item.instagram_confirmed ? 'Yes' : 'Not recorded'], ['WhatsApp self-confirmed', item.whatsapp_confirmed ? 'Yes' : 'Not recorded'],
      ['Guardian consent', item.guardian_consent ? 'Yes' : 'Not recorded / not required'],
      ['Registration number', item.registration_number], ['School / group', item.group_name], ['Cash receipt', item.receipt_reference],
      ['Differently abled (self-declared)', item.is_differently_abled === true ? 'Yes' : item.is_differently_abled === false ? 'Not selected' : 'Not recorded'],
      ['Area name', item.area_name], ['Post', item.post], ['Taluk', item.taluk], ['District', item.district], ['PIN code', item.pincode],
      ['Source', item.source], ['Category', item.category.toUpperCase()], ['T-shirt size', item.shirt_size],
      ['Original payment', money(item.amount_paise, item.currency)], ['Upgrade cash', money(item.upgrade_cash_paise || 0, item.currency)],
      ['Total including upgrade', money(totalPaid(item), item.currency)], ['Upgrade cash receipt', item.upgrade_receipt_reference], ['Upgraded at', item.upgraded_at ? date(item.upgraded_at) : null],
      ['Payment status', item.status], ['Bib', displayBib(item)],
      ['Registered', date(item.created_at)], ['Razorpay order', item.order_id], ['Razorpay payment', item.payment_id],
      ['Refunded', money(item.refunded_paise, item.currency)], ['Email status', item.email_status], ['PDF generated', item.pdf_ready ? 'Yes' : 'No']
    ];
    for (const [label, value] of fields) {
      const term = document.createElement('dt'); term.textContent = label;
      const detail = document.createElement('dd'); detail.textContent = value || '-'; values.append(term, detail);
      if (label === 'T-shirt printing name') detail.classList.add('printing-name');
    }
    const whatsapp = whatsappLink(item);
    document.getElementById('detail-whatsapp').replaceChildren(...(whatsapp ? [whatsapp] : []));
    dialog.showModal();
  });
  document.getElementById('close-details').addEventListener('click', () => dialog.close());
  const participantFields = ['name', 'email', 'phone', 'category', 'shirt_size', 'area_name', 'post', 'taluk', 'district', 'pincode', 'tshirt_name', 'date_of_birth', 'prize_division'];
  const confirmations = ['rules_acknowledged', 'no_refund_acknowledged', 'instagram_confirmed', 'whatsapp_confirmed', 'guardian_consent'];
  function participantFrom(form) {
    const participant = Object.fromEntries(participantFields.map(field => [field, field === 'tshirt_name' ? form.elements.namedItem(field).value : form.elements.namedItem(field).value.trim()]));
    for (const field of confirmations) participant[field] = form.elements.namedItem(field).checked;
    if (form !== editForm || selectedItem?.is_differently_abled != null || form.elements.is_differently_abled.checked) participant.is_differently_abled = form.elements.is_differently_abled.checked;
    if (form === editForm && selectedItem && participant.category !== selectedItem.category) {
      participant.upgrade_cash_received = form.elements.upgrade_cash_received.checked;
      participant.upgrade_receipt_reference = form.elements.upgrade_receipt_reference.value.trim();
    }
    participant.email ||= null;
    if (/^[6-9][0-9]{9}$/.test(participant.phone)) participant.phone = '+91' + participant.phone;
    return participant;
  }
  function updateParticipantRules(form) {
    const eventDate = document.body.dataset.eventDate;
    const birthday = form.elements.namedItem('date_of_birth');
    const minimum = Number(form.elements.category.selectedOptions[0].dataset.minAge);
    birthday.max = `${Number(eventDate.slice(0, 4)) - minimum}${eventDate.slice(4)}`;
    form.elements.guardian_consent.required = Boolean(birthday.value && birthday.value > `${Number(eventDate.slice(0, 4)) - 18}${eventDate.slice(4)}`);
    const printingName = form.elements.tshirt_name;
    printingName.setCustomValidity(!printingName.value.trim() || /\p{C}/u.test(printingName.value) ? 'Enter a single-line printing name without control characters.' : '');
    form.querySelector('output.printing-name').textContent = printingName.value;
  }
  for (const form of [cashForm, editForm]) {
    form.addEventListener('input', () => updateParticipantRules(form));
    form.addEventListener('change', () => updateParticipantRules(form));
  }
  function updateUpgrade() {
    const upgrading = selectedItem && editForm.elements.category.value !== selectedItem.category;
    const settlement = document.getElementById('upgrade-settlement');
    settlement.hidden = !upgrading; settlement.disabled = !upgrading;
    document.getElementById('upgrade-amount').textContent = upgrading ? `Cash difference due: ${money(Number(editForm.elements.category.selectedOptions[0].dataset.amount) - selectedItem.amount_paise)}` : '';
  }
  editForm.elements.category.addEventListener('change', () => {
    editForm.elements.upgrade_cash_received.checked = false;
    editForm.elements.upgrade_receipt_reference.value = '';
    updateUpgrade();
  });
  function updateCashTotal() {
    const bulk = cashForm.elements.entry_mode.value === 'csv';
    const count = bulk ? cashPlayers.length : 1;
    const amount = bulk ? cashTotal : Number(cashForm.elements.category.selectedOptions[0].dataset.amount);
    document.getElementById('cash-total').textContent = `${count} player${count === 1 ? '' : 's'} / ${money(amount)}`;
    document.getElementById('cash-save').disabled = cashSaving || importing || (bulk && !count);
  }
  function switchCashMode() {
    const bulk = cashForm.elements.entry_mode.value === 'csv';
    document.getElementById('cash-manual').hidden = bulk;
    document.getElementById('cash-manual').disabled = bulk;
    document.getElementById('cash-import').hidden = !bulk;
    cashForm.elements.cash_received.checked = false;
    updateCashTotal();
  }
  document.getElementById('new-cash').addEventListener('click', () => {
    cashForm.reset(); cashForm.hidden = false; cashPlayers = []; cashTotal = 0; importing = false; importSequence++;
    cashKey = crypto.randomUUID(); cashPreview.replaceChildren();
    document.getElementById('cash-results').replaceChildren(); document.getElementById('cash-results').hidden = true;
    document.getElementById('cash-inputs').disabled = false; document.getElementById('cash-notice').textContent = '';
    switchCashMode(); updateParticipantRules(cashForm); cashDialog.showModal();
  });
  cashForm.addEventListener('change', event => {
    if (event.target.name === 'entry_mode') switchCashMode();
    if (event.target.name !== 'cash_received') cashForm.elements.cash_received.checked = false;
    updateCashTotal();
  });
  document.getElementById('cash-file').addEventListener('change', async event => {
    const file = event.target.files[0]; const current = ++importSequence; const session = csrf;
    cashPlayers = []; cashTotal = 0; cashPreview.replaceChildren(); importing = false;
    if (!file) { updateCashTotal(); return; }
    if (file.size > 262144) { document.getElementById('cash-notice').textContent = 'CSV must be smaller than 256 KB.'; updateCashTotal(); return; }
    importing = true; updateCashTotal(); document.getElementById('cash-notice').textContent = 'Checking list...';
    try {
      const response = await api('/api/admin/cash-preview', { method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: await file.text() });
      const result = await response.json();
      if (!csrf || csrf !== session || current !== importSequence) return;
      cashPlayers = result.participants; cashTotal = result.total_paise;
      for (const player of cashPlayers) {
        const row = document.createElement('tr');
        cell(row, player.name); cell(row, player.tshirt_name).classList.add('printing-name'); cell(row, `${player.date_of_birth} / ${player.prize_division}`);
        cell(row, `${player.category.toUpperCase()} / ${player.shirt_size}`); cell(row, [player.phone, player.email].filter(Boolean).join(' / '));
        cell(row, [player.area_name, player.post, player.taluk, player.district, player.pincode].join(', '));
        cell(row, `Rules, no-refund policy, Instagram and WhatsApp accepted. Guardian: ${player.guardian_consent ? 'Yes' : 'Not required'}. Differently abled: ${player.is_differently_abled === true ? 'Yes' : player.is_differently_abled === false ? 'Not selected' : 'Not recorded'}`); cashPreview.append(row);
      }
      document.getElementById('cash-notice').textContent = '';
    } catch (error) { if (csrf === session && current === importSequence) document.getElementById('cash-notice').textContent = error.message; }
    finally { if (current === importSequence) { importing = false; updateCashTotal(); } }
  });
  async function download(response, filename, session) {
    const blob = await response.blob();
    if (!csrf || csrf !== session) return;
    const url = URL.createObjectURL(blob); const link = document.createElement('a');
    link.href = url; link.download = filename; document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  document.getElementById('cash-template').addEventListener('click', async () => {
    const session = csrf;
    try { await download(await api('/api/admin/cash-template.csv'), 'cash-participants-template.csv', session); }
    catch (error) { if (csrf === session) document.getElementById('cash-notice').textContent = error.message; }
  });
  cashForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (cashSaving || importing || !cashForm.reportValidity()) return;
    const players = cashForm.elements.entry_mode.value === 'csv' ? cashPlayers : [participantFrom(cashForm)];
    if (!players.length) return;
    const session = csrf;
    const payload = { request_key: cashKey, group_name: cashForm.elements.group_name.value.trim(), receipt_reference: cashForm.elements.receipt_reference.value.trim(), cash_received: cashForm.elements.cash_received.checked, participants: players };
    cashSaving = true; document.getElementById('cash-inputs').disabled = true; updateCashTotal();
    document.getElementById('cash-notice').textContent = 'Saving cash registrations...';
    try {
      const response = await api('/api/admin/cash-registrations', { method: 'POST', body: JSON.stringify(payload) });
      const result = await response.json();
      if (!csrf || csrf !== session) return;
      const results = document.getElementById('cash-results'); results.replaceChildren();
      for (const player of result.participants) { const item = document.createElement('li'); item.textContent = `${player.registration_number} / ${player.name}`; results.append(item); }
      results.hidden = false; cashForm.hidden = true;
      document.getElementById('cash-notice').textContent = `${result.participants.length} players recorded as paid by cash. Total ${money(result.total_paise)}.`;
      await load();
    } catch (error) { if (csrf === session) document.getElementById('cash-notice').textContent = error.message; }
    finally { cashSaving = false; document.getElementById('cash-inputs').disabled = false; updateCashTotal(); }
  });
  document.getElementById('close-cash').addEventListener('click', () => { if (!cashSaving) cashDialog.close(); });
  cashDialog.addEventListener('cancel', event => { if (cashSaving) event.preventDefault(); });
  document.getElementById('edit-participant').addEventListener('click', () => {
    if (!selectedItem) return;
    editForm.reset();
    for (const field of participantFields) editForm.elements.namedItem(field).value = selectedItem[field] || '';
    const currentRules = selectedItem.policy_version === document.body.dataset.policyVersion;
    for (const field of confirmations) editForm.elements.namedItem(field).checked = currentRules && selectedItem[field] === true;
    editForm.elements.is_differently_abled.checked = selectedItem.is_differently_abled === true;
    updateParticipantRules(editForm);
    const paid = selectedItem.source === 'cash' && selectedItem.status === 'PAID_CASH' || selectedItem.source === 'razorpay' && selectedItem.payment_mode === 'live' && selectedItem.status === 'CONFIRMED';
    const targetAmount = Number(editForm.elements.category.querySelector('option[value="7k"]').dataset.amount);
    editForm.elements.category.disabled = !(paid && selectedItem.category === '3k' && selectedItem.registration_number && !selectedItem.upgrade_cash_paise && targetAmount > selectedItem.amount_paise);
    updateUpgrade();
    editForm.elements.email.required = selectedItem.source !== 'cash';
    document.getElementById('edit-title').textContent = `Edit ${selectedItem.registration_number || 'participant'}`;
    document.getElementById('edit-notice').textContent = currentRules ? '' : 'Current rules have not been acknowledged. Obtain participant confirmations before saving.';
    dialog.close(); editDialog.showModal();
  });
  editForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (!selectedItem || !editForm.reportValidity()) return;
    const current = selectedItem; const session = csrf; const button = editForm.querySelector('button[type="submit"]'); button.disabled = true;
    try {
      await api(`/api/admin/registrations/${current.id}`, { method: 'PATCH', body: JSON.stringify({ ...participantFrom(editForm), revision: current.revision }) });
      if (!csrf || csrf !== session) return;
      editDialog.close(); editForm.reset(); selectedItem = null; await load(); message('Participant updated.');
    } catch (error) { if (csrf === session) document.getElementById('edit-notice').textContent = error.message; }
    finally { button.disabled = false; }
  });
  document.getElementById('close-edit').addEventListener('click', () => editDialog.close());
  for (const [button, kind, filename] of [
    [exportButton, 'registrations', 'registrations.xlsx'],
    [document.getElementById('export-tshirts'), 'tshirts', 'tshirt-printing.xlsx'],
    [document.getElementById('export-contacts'), 'contacts', 'paid-contacts.xlsx']
  ]) {
    button.addEventListener('click', async () => {
      const session = csrf; button.disabled = true; message('Preparing Excel export...');
      try {
        const response = await api(`/api/admin/export?${parameters(false)}&export_type=${kind}`, { method: 'POST', signal: AbortSignal.timeout(60000) });
        const blob = await response.blob();
        if (!csrf || csrf !== session) return;
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a'); link.href = url; link.download = filename;
        document.body.append(link); link.click(); link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000); message(kind === 'contacts' ? 'Contact list downloaded.' : kind === 'tshirts' ? 'T-shirt list downloaded.' : 'Excel export downloaded.');
      } catch (error) { if (csrf === session) message(error.message, true); }
      finally { button.disabled = false; }
    });
  }
  api('/api/admin/session').then(response => response.json()).then(start).catch(error => {
    showLogin(error.message === 'Administrator sign-in required.' ? 'Sign in to continue.' : error.message);
  });
  window.addEventListener('pagehide', () => showLogin());
})();