import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

for (const width of [390, 1440]) test(`admin on-spot cash uses four fields and safe retries at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  const requests = [];
  let fail = true;
  let expired = false;
  await page.route('**/api/admin/**', route => {
    const url = new URL(route.request().url());
    if (expired) return route.fulfill({ status: 401, json: { detail: 'Sign in required.' } });
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: { csrf: 'on-spot-fixture', idle_seconds: 900 } });
    if (url.pathname.endsWith('/on-spot-registrations')) {
      expect(route.request().headers()['x-admin-csrf']).toBe('on-spot-fixture');
      requests.push(route.request().postDataJSON());
      if (fail) return route.fulfill({ status: 503, json: { detail: 'Temporary failure.' } });
      return route.fulfill({ status: 201, json: { id: 'quick-fixture', name: requests.at(-1).name, registration_number: 'AK 261344', status: 'PAID_CASH', total_paise: requests.at(-1).category === '7k' ? 30000 : 25000 } });
    }
    return route.fulfill({ json: { items: [], total: 0, page_size: 25 } });
  });
  await page.goto('/admin');
  await page.locator('#new-on-spot').click();
  const form = page.locator('#on-spot-form');
  await expect(form.locator('input:not([type="checkbox"]), select')).toHaveCount(4);
  await form.locator('[name="name"]').fill('<b>Quick Runner</b>');
  await form.locator('[name="tshirt_name"]').fill('  Quick Print  ');
  await form.locator('[name="phone"]').fill('9000090000');
  await form.locator('[name="category"]').selectOption('7k');
  await expect(page.locator('#on-spot-total')).toContainText('300');
  await page.locator('#on-spot-save').click();
  expect(requests).toHaveLength(0);
  await form.locator('[name="cash_received"]').check();
  await mkdir('artifacts/admin', { recursive: true });
  await page.screenshot({ path: `artifacts/admin/on-spot-form-${width}.png`, fullPage: true });
  expect(await page.locator('#on-spot-dialog').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await page.locator('#on-spot-save').click();
  await expect(page.locator('#on-spot-save')).toHaveText('Retry same registration');
  await expect(form.locator('[name="name"]')).toBeDisabled();
  await page.locator('#close-on-spot').click();
  await page.locator('#new-on-spot').click();
  await expect(form.locator('[name="name"]')).toHaveValue('<b>Quick Runner</b>');
  fail = false;
  await page.locator('#on-spot-save').click();
  await expect(page.locator('#on-spot-number')).toHaveText('AK 261344');
  await expect(page.locator('#on-spot-player')).toHaveText('<b>Quick Runner</b>');
  await expect(page.locator('#on-spot-player b')).toHaveCount(0);
  expect(requests).toHaveLength(2);
  expect(requests[0]).toEqual(requests[1]);
  expect(requests[0]).toEqual({ request_key: expect.any(String), name: '<b>Quick Runner</b>', tshirt_name: '  Quick Print  ', category: '7k', phone: '+919000090000', cash_received: true });
  await page.screenshot({ path: `artifacts/admin/on-spot-saved-${width}.png`, fullPage: true });
  await page.locator('#on-spot-next').click();
  await expect(form.locator('[name="name"]')).toHaveValue('');
  await expect(form.locator('[name="cash_received"]')).not.toBeChecked();
  await form.locator('[name="name"]').fill('Next'.repeat(30));
  await form.locator('[name="tshirt_name"]').fill('Next');
  await form.locator('[name="phone"]').fill('+919000090001');
  await form.locator('[name="cash_received"]').check();
  await page.locator('#on-spot-save').click();
  await expect(page.locator('#on-spot-result')).toBeVisible();
  await expect(page.locator('#on-spot-player')).toHaveText('Next'.repeat(30));
  expect(await page.locator('#on-spot-dialog').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  expect(requests[2].request_key).not.toBe(requests[0].request_key);
  expect(requests[2].category).toBe('3k');
  await page.locator('#on-spot-next').click();
  await form.locator('[name="name"]').fill('Expired Runner');
  await form.locator('[name="tshirt_name"]').fill('Expired');
  await form.locator('[name="phone"]').fill('9000090000');
  await form.locator('[name="cash_received"]').check();
  expired = true;
  await page.locator('#on-spot-save').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#on-spot-dialog')).not.toBeVisible();
  await expect(form.locator('[name="phone"]')).toHaveValue('');
  await expect(page.locator('#on-spot-player')).toBeEmpty();
});

for (const width of [390, 1440]) test(`organiser mobile lookup shows numbers and both names at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  const participants = Array.from({ length: 3 }, (_, index) => ({ id: `phone-${index}`, registration_number: `AK 26081${index}`, name: `Participant ${index}`, tshirt_name: `  <b>Print ${index}</b>  `, phone: index < 2 ? '+919000090000' : '+919000090001', category: '3k', shirt_size: '36', revision: 0, registration_revision: 1, tshirt_given: false, goodies_given: false, attended: false }));
  let searches = 0;
  let expired = false;
  await page.route('**/api/organiser/**', route => {
    const url = new URL(route.request().url());
    if (expired) return route.fulfill({ status: 401, json: { detail: 'Organiser sign-in required.' } });
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: { csrf: 'phone-fixture', idle_seconds: 900 } });
    searches++;
    const phone = url.searchParams.get('phone');
    expect(phone).not.toBe('');
    const items = participants.filter(item => (!phone || item.phone.slice(-10) === phone.slice(-10)) && url.searchParams.get('tshirt') !== 'given');
    return route.fulfill({ json: { items, total: items.length, page_size: 25, totals: { participants: 3, tshirt_given: 0, goodies_given: 0, attended: 0 }, pending: { tshirt_given: 3, goodies_given: 3, attended: 3 } } });
  });
  await page.goto('/organiser');
  await expect(page.locator('#event-rows tr')).toHaveCount(3);
  const initialSearches = searches;
  await page.getByLabel('Mobile number', { exact: true }).fill('90000');
  await page.locator('#event-find').click();
  expect(searches).toBe(initialSearches);
  await page.locator('#event-phone').fill('9000090000');
  await page.locator('#event-phone').press('Enter');
  await expect(page.locator('#event-rows tr')).toHaveCount(2);
  await expect(page.locator('#event-participant')).toBeHidden();
  for (const [index, participant] of participants.slice(0, 2).entries()) {
    const row = page.locator('#event-rows tr').nth(index);
    for (const text of [participant.registration_number, participant.name, participant.tshirt_name.trim()]) await expect(row).toContainText(text);
    await expect(row.locator('b')).toHaveCount(0);
  }
  await mkdir('artifacts/event-day', { recursive: true });
  await page.screenshot({ path: `artifacts/event-day/phone-${width}.png`, fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole('checkbox', { name: 'T-shirt given for AK 260810', exact: true }).check();
  await expect(page.locator('#event-phone')).toBeDisabled();
  await page.getByRole('button', { name: 'Cancel changes for AK 260810', exact: true }).click();
  await expect(page.locator('#event-phone')).toBeEnabled();
  await page.getByRole('button', { name: 'Open AK 260810', exact: true }).click();
  await expect(page.locator('#event-participant')).toBeVisible();
  await page.locator('#event-phone').fill('+919000090001');
  await expect(page.locator('#event-participant')).toBeHidden();
  await expect(page.locator('#event-rows')).toBeEmpty();
  await page.locator('#event-find').click();
  await expect(page.locator('#event-participant-number')).toHaveText('AK 260812');
  await expect(page.locator('#event-participant-details')).toContainText('Participant 2');
  await expect(page.locator('#event-participant-details')).toContainText('<b>Print 2</b>');
  await page.locator('[name="tshirt"]').selectOption('given');
  await expect(page.locator('#event-empty')).toBeVisible();
  await page.locator('#event-next').click();
  await expect(page.locator('#event-phone')).toHaveValue('');
  await expect(page.locator('#event-rows tr')).toHaveCount(3);
  await page.locator('#event-phone').fill('9000099999');
  await page.locator('#event-find').click();
  await expect(page.locator('#event-empty')).toBeVisible();
  expired = true;
  await page.locator('#event-phone').fill('9000090000');
  await page.locator('#event-find').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#event-phone')).toHaveValue('');
  await expect(page.locator('#event-rows')).toBeEmpty();
});

for (const width of [390, 1440]) test(`organiser event day filters independent statuses and clears private data at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  let expired = false; let conflict = false; let saves = 0; let searches = 0;
  let releaseSave;
  const session = { csrf: 'event-day-fixture', idle_seconds: 900 };
  let participant = { id: '00000000-0000-4000-8000-000000000001', registration_number: 'AK 260813', registration_revision: 1, revision: 0, name: '<img src=x onerror=alert(1)>', tshirt_name: '  PRINT NAME  ', phone: '+919000090000', category: '3k', shirt_size: '36', tshirt_given: false, goodies_given: false, attended: false, tshirt_given_at: null, goodies_given_at: null, attended_at: null };
  await page.route('**/api/organiser/**', async route => {
    const request = route.request(); const url = new URL(request.url());
    if (expired) return route.fulfill({ status: 401, json: { detail: 'Administrator sign-in required.' } });
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: session });
    if (request.method() === 'PATCH') {
      saves++;
      if (saves === 1) await new Promise(resolve => { releaseSave = resolve; });
      expect(request.headers()['x-organiser-csrf']).toBe(session.csrf);
      expect(request.headers()['x-admin-csrf']).toBeUndefined();
      expect(url.pathname).toBe(`/api/organiser/event-day/${participant.id}`);
      if (conflict) return route.fulfill({ status: 409, json: { detail: 'This participant changed. Search again before saving.' } });
      const payload = request.postDataJSON();
      expect(payload.revision).toBe(participant.revision);
      expect(payload.registration_revision).toBe(1);
      participant = { ...participant, ...payload, revision: participant.revision + 1 };
      for (const field of ['tshirt_given', 'goodies_given', 'attended']) participant[`${field}_at`] = participant[field] ? '2026-12-27T00:30:00Z' : null;
      return route.fulfill({ json: participant });
    }
    if (url.pathname.endsWith('/event-day')) {
      if (url.searchParams.has('number')) searches++;
      const match = (!url.searchParams.has('number') || url.searchParams.get('number') === '0813') && (url.searchParams.get('tshirt') !== 'given' || participant.tshirt_given) && (url.searchParams.get('tshirt') !== 'pending' || !participant.tshirt_given);
      return route.fulfill({ json: { items: match ? [participant] : [], total: Number(match), page_size: 25, pending: { tshirt_given: Number(!participant.tshirt_given), goodies_given: Number(!participant.goodies_given), attended: Number(!participant.attended) }, totals: { participants: 1, tshirt_given: Number(participant.tshirt_given), goodies_given: Number(participant.goodies_given), attended: Number(participant.attended) } } });
    }
    return route.fulfill({ json: { items: [], total: 0 } });
  });
  await page.goto('/organiser');
  await expect(page.locator('#export, #new-cash, #delete-selected')).toHaveCount(0);
  await expect(page.locator('#event-total-participants')).toHaveText('1');
  await expect(page.locator('#event-pending-tshirt_given')).toHaveText('1');
  await page.locator('[name="tshirt"]').selectOption('given');
  await expect(page.locator('#event-empty')).toBeVisible();
  await page.locator('[name="tshirt"]').selectOption('pending');
  await expect(page.locator('#event-rows tr')).toHaveCount(1);
  await page.locator('#event-number').fill('813');
  await page.locator('#event-find').click();
  expect(searches).toBe(0);
  await page.locator('#event-number').fill('0813');
  await page.locator('#event-number').press('Enter');
  await expect(page.locator('#event-participant')).toBeVisible();
  await expect(page.locator('#event-participant-details')).toContainText(participant.name);
  await expect(page.locator('#event-participant-details img')).toHaveCount(0);
  expect(await page.locator('#event-participant-details dd').nth(1).textContent()).toBe('  PRINT NAME  ');
  await expect(page.locator('#event-save')).toBeDisabled();
  await page.locator('#event-status-form [name="tshirt_given"]').check();
  await expect(page.locator('#event-status-form [name="attended"]')).not.toBeChecked();
  await expect(page.locator('#event-status-form [name="goodies_given"]')).not.toBeChecked();
  await page.locator('#event-save').click();
  await expect(page.locator('#event-number')).toBeDisabled();
  await expect(page.locator('#event-next')).toBeDisabled();
  await expect(page.locator('#event-status-form [name="attended"]')).toBeDisabled();
  await expect(page.locator('#event-save')).toBeDisabled();
  await expect.poll(() => typeof releaseSave).toBe('function');
  releaseSave();
  await expect(page.locator('#event-notice')).toHaveText('Saved for AK 260813.');
  await expect(page.locator('#event-total-tshirt_given')).toHaveText('1');
  await expect(page.locator('#event-pending-tshirt_given')).toHaveText('0');
  await expect(page.locator('#event-rows tr')).toHaveCount(0);
  await expect(page.locator('#event-time-tshirt_given')).toContainText('6:00 am IST');
  await expect(page.locator('#event-save')).toBeDisabled();
  await page.locator('[name="tshirt"]').selectOption('all');
  await expect(page.locator('#event-rows tr')).toHaveCount(1);
  await page.locator('#event-find').click();
  await expect(page.locator('#event-status-form [name="tshirt_given"]')).toBeChecked();
  await mkdir('artifacts/event-day', { recursive: true });
  await page.screenshot({ path: `artifacts/event-day/${width}.png`, fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.locator('#event-status-form [name="tshirt_given"]').uncheck();
  await page.locator('#event-status-form [name="goodies_given"]').check();
  await page.locator('#event-status-form [name="attended"]').check();
  await page.locator('#event-save').click();
  await expect(page.locator('#event-notice')).toHaveText('Saved for AK 260813.');
  await expect(page.locator('#event-total-tshirt_given')).toHaveText('0');
  await expect(page.locator('#event-total-attended')).toHaveText('1');
  conflict = true;
  await page.locator('#event-status-form [name="tshirt_given"]').check();
  await page.locator('#event-save').click();
  await expect(page.locator('#event-notice')).toContainText('Search again');
  await expect(page.locator('#event-participant')).toBeHidden();
  expect(saves).toBe(3);
  await page.locator('#event-next').click();
  await expect(page.locator('#event-number')).toHaveValue('');
  await page.locator('#event-number').fill('9999');
  await page.locator('#event-find').click();
  await expect(page.locator('#event-notice')).toContainText('No confirmed participant');
  await page.locator('#event-number').fill('0813');
  await page.locator('#event-find').click();
  await expect(page.locator('#event-participant')).toBeVisible();
  expired = true;
  await page.locator('#event-status-form [name="tshirt_given"]').check();
  await page.locator('#event-save').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#event-participant-details')).toBeEmpty();
  await expect(page.locator('#event-number')).toHaveValue('');
  await expect(page.locator('#event-total-attended')).toHaveText('-');
});

for (const width of [390, 1440]) test(`organiser saves statuses directly in paginated list at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  const fields = ['tshirt_given', 'goodies_given', 'attended'];
  const participants = Array.from({ length: 26 }, (_, index) => ({ id: `inline-${index + 1}`, registration_number: `AK 26${String(index + 1).padStart(4, '0')}`, registration_revision: 1, revision: 0, name: `Participant ${index + 1}`, category: '3k', shirt_size: '36', tshirt_given: false, goodies_given: false, attended: false }));
  let saves = 0; let failure = ''; let releaseSave;
  await page.route('**/api/organiser/**', async route => {
    const request = route.request(); const url = new URL(request.url());
    if (failure === 'expired') return route.fulfill({ status: 401, json: { detail: 'Organiser sign-in required.' } });
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: { csrf: 'inline-fixture', idle_seconds: 900 } });
    if (request.method() === 'PATCH') {
      saves++;
      if (saves === 1) await new Promise(resolve => { releaseSave = resolve; });
      if (failure === 'conflict') return route.fulfill({ status: 409, json: { detail: 'This participant changed. Search again before saving.' } });
      if (failure === 'network') return route.abort();
      const participant = participants.find(item => url.pathname.endsWith(`/${item.id}`));
      const payload = request.postDataJSON();
      expect(request.headers()['x-organiser-csrf']).toBe('inline-fixture');
      expect(payload.revision).toBe(participant.revision);
      expect(payload.registration_revision).toBe(1);
      Object.assign(participant, payload, { revision: participant.revision + 1 });
      return route.fulfill({ json: participant });
    }
    const totals = { participants: participants.length };
    const pending = {};
    for (const field of fields) { totals[field] = participants.filter(item => item[field]).length; pending[field] = participants.length - totals[field]; }
    const filtered = participants.filter(item => url.searchParams.get('tshirt') !== 'pending' || !item.tshirt_given);
    const current = Number(url.searchParams.get('page'));
    return route.fulfill({ json: { items: filtered.slice((current - 1) * 25, current * 25), total: filtered.length, page_size: 25, totals, pending } });
  });
  await page.goto('/organiser');
  const first = page.locator('#event-rows tr').first();
  await page.locator('[name="tshirt"]').selectOption('pending');
  const tshirt = first.getByRole('checkbox', { name: 'T-shirt given for AK 260001', exact: true });
  await expect(first.getByRole('button', { name: 'Save changes for AK 260001' })).toBeDisabled();
  await tshirt.check();
  await expect(page.locator('#event-rows tr').nth(1).getByRole('checkbox').first()).toBeDisabled();
  await expect(page.locator('#event-search select').first()).toBeDisabled();
  await expect(page.locator('#event-next-page')).toBeDisabled();
  await first.getByRole('button', { name: 'Cancel changes for AK 260001' }).click();
  await expect(tshirt).not.toBeChecked(); expect(saves).toBe(0);
  await tshirt.check();
  await first.getByRole('button', { name: 'Save changes for AK 260001' }).click();
  await expect(tshirt).toBeDisabled();
  await expect(first.getByRole('button', { name: 'Cancel changes for AK 260001' })).toBeDisabled();
  await expect.poll(() => typeof releaseSave).toBe('function'); releaseSave();
  await expect(page.locator('#event-notice')).toHaveText('Saved for AK 260001.');
  await expect(page.locator('#event-result-count')).toHaveText('25 matching participants');
  await expect(page.locator('#event-rows')).not.toContainText('AK 260001');
  await page.locator('[name="tshirt"]').selectOption('all');
  await expect(tshirt).toBeChecked();
  await expect(first.getByRole('checkbox', { name: 'Goodies given for AK 260001' })).not.toBeChecked();
  await expect(first.getByRole('checkbox', { name: 'Attended for AK 260001' })).not.toBeChecked();
  await expect(page.locator('#event-total-tshirt_given')).toHaveText('1');
  await expect(page.locator('#event-pending-tshirt_given')).toHaveText('25');
  await expect(page.locator('#event-participant')).toBeHidden();
  await mkdir('artifacts/event-day', { recursive: true });
  await first.scrollIntoViewIfNeeded();
  await page.screenshot({ path: `artifacts/event-day/inline-${width}.png` });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (width === 390) expect(await page.locator('.table-region').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await page.locator('[name="tshirt"]').selectOption('pending');
  await expect(page.locator('#event-rows')).not.toContainText('AK 260001');
  await page.locator('#event-next').click();
  await expect(tshirt).toBeChecked();
  await tshirt.uncheck();
  await first.getByRole('checkbox', { name: 'Attended for AK 260001' }).check();
  await first.getByRole('button', { name: 'Save changes for AK 260001' }).click();
  await expect(page.locator('#event-total-tshirt_given')).toHaveText('0');
  await expect(page.locator('#event-total-attended')).toHaveText('1');
  await page.locator('#event-next-page').click();
  await expect(page.locator('#event-page')).toHaveText('Page 2 of 2');
  const last = page.locator('#event-rows tr').first();
  await last.getByRole('checkbox', { name: 'Goodies given for AK 260026' }).check();
  await last.getByRole('button', { name: 'Save changes for AK 260026' }).click();
  await expect(page.locator('#event-notice')).toHaveText('Saved for AK 260026.');
  await expect(page.locator('#event-page')).toHaveText('Page 2 of 2');
  for (const error of ['conflict', 'network']) {
    failure = error;
    await last.getByRole('checkbox', { name: 'Attended for AK 260026' }).check();
    await last.getByRole('button', { name: 'Save changes for AK 260026' }).click();
    await expect(page.locator('#event-notice')).toContainText('Search again');
    await expect(page.locator('#event-rows')).toBeEmpty();
    failure = ''; await page.locator('#event-find').click();
    await page.locator('#event-next-page').click();
    await expect(last.getByRole('checkbox', { name: 'Goodies given for AK 260026' })).toBeChecked();
  }
  failure = 'expired';
  await last.getByRole('checkbox', { name: 'Attended for AK 260026' }).check();
  await last.getByRole('button', { name: 'Save changes for AK 260026' }).click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#event-rows')).toBeEmpty();
  await expect(page.locator('#event-total-tshirt_given')).toHaveText('-');
});

test('organiser sign-in uses only organiser APIs and removes data on sign-out', async ({ page }) => {
  let signedIn = false;
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname;
    expect(path.startsWith('/api/organiser/')).toBe(true);
    if (path.endsWith('/login')) signedIn = route.request().postDataJSON().password === 'fixture-passphrase';
    if (!signedIn) return route.fulfill({ status: 401, json: { detail: 'Invalid organiser credentials.' } });
    if (path.endsWith('/logout')) { signedIn = false; return route.fulfill({ status: 204 }); }
    if (path.endsWith('/session') || path.endsWith('/login')) return route.fulfill({ json: { csrf: 'organiser-only-fixture', idle_seconds: 900 } });
    return route.fulfill({ json: { items: [], total: 0, page_size: 25, totals: { participants: 0, tshirt_given: 0, goodies_given: 0, attended: 0 }, pending: { tshirt_given: 0, goodies_given: 0, attended: 0 } } });
  });
  await page.goto('/organiser');
  await expect(page.locator('#login-view')).toBeVisible();
  await page.locator('#organiser-password').fill('incorrect');
  await page.locator('#login-submit').click();
  await expect(page.locator('#notice')).toContainText('Invalid organiser credentials');
  await page.locator('#organiser-password').fill('fixture-passphrase');
  await page.locator('#login-submit').click();
  await expect(page.locator('#workspace')).toBeVisible();
  await expect(page.locator('#event-total-participants')).toHaveText('0');
  await page.locator('#logout').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#event-rows')).toBeEmpty();
  await expect(page.locator('#organiser-password')).toHaveValue('');
});

for (const width of [390, 1440]) test(`admin selected deletion is confirmed, page-scoped and session-safe at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  const session = { csrf: 'deletion-fixture-only', idle_seconds: 900 };
  const unpaid = { id: '00000000-0000-4000-8000-000000000001', source: 'razorpay', name: '<img src=x onerror=alert(1)>', email: 'duplicate@example.com', phone: '+919000090000', category: '3k', shirt_size: '36', amount_paise: 25000, currency: 'INR', status: 'FAILED', revision: 1, created_at: '2026-12-18T00:00:00Z', can_delete: true };
  const duplicate = { ...unpaid, id: '00000000-0000-4000-8000-000000000002', name: 'Duplicate entry', order_id: 'order_failed_duplicate', payment_mode: 'live' };
  const paid = { ...unpaid, id: '00000000-0000-4000-8000-000000000003', name: 'Protected runner', status: 'CONFIRMED', bib: 'AK 260754', can_delete: false, deletion_blocked_reason: 'An issued registration number or BIB protects this entry.' };
  let items = [unpaid, duplicate, paid]; let requests = 0; let reject = true; let expired = false;
  await page.route('**/api/admin/**', route => {
    const path = new URL(route.request().url()).pathname;
    if (expired) return route.fulfill({ status: 401, json: { detail: 'Administrator sign-in required.' } });
    if (path.endsWith('/session')) return route.fulfill({ json: session });
    if (path.endsWith('/delete')) {
      requests++;
      expect(route.request().method()).toBe('POST');
      expect(route.request().headers()['x-admin-csrf']).toBe(session.csrf);
      expect(route.request().postDataJSON()).toEqual({ confirmation: 'DELETE', entries: [unpaid, duplicate].map(({ id, source, revision, status }) => ({ id, source, revision, status })) });
      if (reject) return route.fulfill({ status: 409, json: { detail: 'A selected registration changed. Nothing was deleted.' } });
      items = [paid]; return route.fulfill({ json: { deleted: 2 } });
    }
    return route.fulfill({ json: { items, total: items.length, page: 1, page_size: 25 } });
  });
  await page.goto('/admin');
  await expect(page.locator('#registration-rows tr')).toHaveCount(3);
  await expect(page.locator('#delete-selected')).toBeDisabled();
  await expect(page.locator('[data-delete-index="2"]')).toBeDisabled();
  await page.locator('[data-delete-index="0"]').check();
  await expect(page.locator('#select-page')).toHaveJSProperty('indeterminate', true);
  await page.locator('#filters [name="status"]').selectOption('FAILED');
  await expect(page.locator('#delete-selected')).toBeDisabled();
  await page.locator('#select-page').check();
  await expect(page.locator('#delete-selected')).toHaveText('Delete selected (2)');
  await page.locator('#delete-selected').click();
  await expect(page.locator('#delete-entries')).toContainText(unpaid.name);
  await expect(page.locator('#delete-warning')).toContainText('Deleting does not cancel a Razorpay order.');
  await expect(page.locator('#delete-entries img')).toHaveCount(0);
  await expect(page.locator('#confirm-delete')).toBeDisabled();
  await page.locator('#cancel-delete').click();
  expect(requests).toBe(0);
  await page.locator('#delete-selected').click();
  await page.locator('#delete-confirmation').fill('delete');
  await expect(page.locator('#confirm-delete')).toBeDisabled();
  await page.locator('#delete-confirmation').fill('DELETE');
  await mkdir('artifacts/admin', { recursive: true });
  await page.screenshot({ path: `artifacts/admin/delete-confirmation-${width}.png` });
  expect(await page.locator('#delete-dialog').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await page.locator('#confirm-delete').click();
  await expect(page.locator('#notice')).toContainText('Nothing was deleted');
  await expect(page.locator('#delete-selected')).toBeDisabled();
  await expect(page.locator('#registration-rows tr')).toHaveCount(3);
  reject = false;
  await page.locator('#select-page').check();
  await page.locator('#delete-selected').click();
  await page.locator('#delete-confirmation').fill('DELETE');
  await page.locator('#confirm-delete').click();
  await expect(page.locator('#notice')).toHaveText('2 registrations permanently deleted.');
  await expect(page.locator('#registration-rows tr')).toHaveCount(1);
  await expect(page.locator('#registration-rows')).toContainText('AK 260754');
  expect(requests).toBe(2);
  items = [unpaid, duplicate, paid];
  await page.locator('#refresh').click();
  await page.locator('#select-page').check();
  await page.locator('#delete-selected').click();
  await page.locator('#delete-confirmation').fill('DELETE');
  expired = true;
  await page.locator('#confirm-delete').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#delete-dialog')).not.toBeVisible();
  await expect(page.locator('#delete-entries')).toBeEmpty();
  await expect(page.locator('#registration-rows')).toBeEmpty();
  await expect(page.locator('#delete-confirmation')).toHaveValue('');
});

for (const width of [390, 1440]) test(`admin district and state counts follow filters at ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  let expired = false;
  let fail = false;
  let lastParams;
  const district = { value: 'salem', label: 'Salem', count: 30 };
  const state = { value: 'tamil nadu', label: 'Tamil Nadu', count: 30 };
  const unknown = { value: '__unknown__', label: 'Unknown', count: 2 };
  const unsafe = { value: '<img src=x>', label: '<img src=x>', count: 1 };
  await page.route('**/api/admin/**', route => {
    const url = new URL(route.request().url());
    if (expired) return route.fulfill({ status: 401, json: { detail: 'Sign in required.' } });
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: { csrf: 'location-fixture', idle_seconds: 900 } });
    if (fail) return route.fulfill({ status: 503, json: { detail: 'Unavailable.' } });
    lastParams = url.searchParams;
    const narrowed = !!lastParams.get('district') || !!lastParams.get('state');
    const empty = lastParams.get('state') === 'karnataka' && lastParams.get('district') === 'salem';
    const total = empty ? 0 : narrowed ? 2 : 33;
    return route.fulfill({ json: { items: [], total, page_size: 25, locations: { districts: empty ? [] : narrowed ? [{ ...district, count: 2 }] : [district, unknown, unsafe], states: empty ? [] : narrowed ? [{ ...state, count: 2 }] : [state, { value: 'karnataka', label: 'Karnataka', count: 1 }, unknown] }, location_options: { districts: [district, unknown, unsafe], states: [state, { value: 'karnataka', label: 'Karnataka', count: 1 }, unknown] } } });
  });
  await page.goto('/admin');
  await expect(page.locator('#location-summary')).toBeVisible();
  await expect(page.locator('#location-district-count')).toHaveText('2');
  await expect(page.locator('#location-state-count')).toHaveText('2');
  await expect(page.locator('#location-registration-count')).toHaveText('33');
  await expect(page.locator('#location-state-unknown')).toContainText('2 registrations');
  await page.locator('#location-summary summary').click();
  await expect(page.locator('#location-district-rows')).toContainText('Salem');
  await expect(page.locator('#location-district-rows')).toContainText('30');
  await expect(page.locator('#location-district-rows')).toContainText('<img src=x>');
  await expect(page.locator('#location-summary img')).toHaveCount(0);
  await mkdir('artifacts/admin', { recursive: true });
  await page.screenshot({ path: `artifacts/admin/locations-${width}.png`, fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.locator('#filters [name="district"]').selectOption('salem');
  await expect(page.locator('#location-registration-count')).toHaveText('2');
  expect(lastParams.get('district')).toBe('salem');
  await expect(page.locator('#filters [name="district"]')).toHaveValue('salem');
  await page.locator('#filters [name="state"]').selectOption('karnataka');
  await expect(page.locator('#location-registration-count')).toHaveText('0');
  await expect(page.locator('#location-state-rows')).toContainText('No matching registrations.');
  await page.locator('#filters button[type="reset"]').click();
  await expect(page.locator('#location-registration-count')).toHaveText('33');
  await expect(page.locator('#filters [name="district"]')).toHaveValue('');
  await expect(page.locator('#filters [name="state"]')).toHaveValue('');
  fail = true;
  await page.locator('#refresh').click();
  await expect(page.locator('#notice')).toHaveText('Unavailable.');
  await expect(page.locator('#location-summary')).toBeHidden();
  await expect(page.locator('#location-district-rows')).toBeEmpty();
  fail = false;
  await page.locator('#refresh').click();
  await expect(page.locator('#location-summary')).toBeVisible();
  expired = true;
  await page.locator('#refresh').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#location-summary')).toBeHidden();
  await expect(page.locator('#location-district-rows')).toBeEmpty();
  await expect(page.locator('#filters [name="state"] option')).toHaveCount(1);
});

test('admin sign-in, filters, details and export keep participant data protected', async ({ page }) => {
  let signedIn = false;
  let exportHeaders;
  let exportType;
  let failExportType;
  const session = { csrf: 'browser-fixture-only', idle_seconds: 900 };
  const participant = { id: 'fixture-registration', source: 'razorpay', name: '<img src=x onerror=alert(1)>', email: 'runner@example.com', phone: '+919000090000', category: '7k', shirt_size: '50', amount_paise: 30000, currency: 'INR', status: 'CONFIRMED', bib: 'TEST-000001', created_at: '2026-11-30T00:00:00Z', order_id: 'order_fixture', payment_id: 'pay_fixture', refunded_paise: 0, email_status: 'disabled', pdf_ready: true };
  await page.route('**/api/admin/**', route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/login')) {
      signedIn = route.request().postDataJSON().password === 'browser-fixture-password';
      return route.fulfill({ status: signedIn ? 200 : 401, json: signedIn ? session : { detail: 'Invalid administrator credentials.' } });
    }
    if (!signedIn) return route.fulfill({ status: 401, json: { detail: 'Administrator sign-in required.' } });
    if (url.pathname.endsWith('/logout')) { signedIn = false; return route.fulfill({ status: 204 }); }
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: session });
    if (url.pathname.endsWith('/export')) {
      exportHeaders = route.request().headers();
      exportType = url.searchParams.get('export_type');
      expect(url.searchParams.get('category')).toBe('7k');
      expect(url.searchParams.has('page')).toBe(false);
      expect(exportHeaders['x-demo-request']).toBe('1');
      expect(route.request().method()).toBe('POST');
      if (exportType === failExportType) return route.fulfill({ status: 500, json: { detail: 'Unable to prepare export.' } });
      return route.fulfill({ contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', body: 'workbook-fixture' });
    }
    const found = url.searchParams.get('query') !== 'missing';
    return route.fulfill({ json: { items: found ? [participant] : [], total: found ? 1 : 0, page: 1, page_size: 25 } });
  });
  await page.goto('/admin');
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#workspace')).toBeHidden();
  await page.locator('#admin-password').fill('incorrect');
  await page.locator('#login-submit').click();
  await expect(page.locator('#notice')).toContainText('Invalid administrator credentials');
  await page.locator('#admin-password').fill('browser-fixture-password');
  await page.locator('#login-submit').click();
  await expect(page.locator('#workspace')).toBeVisible();
  await expect(page.locator('#registration-rows')).toContainText(participant.name);
  await expect.poll(() => page.locator('#workspace img, #logout img').evaluateAll(images => images.every(image => image.complete && image.naturalWidth > 0))).toBe(true);
  expect(await page.locator('#registration-rows img[src="x"]').count()).toBe(0);
  await page.locator('[name="query"]').fill('missing');
  await expect(page.locator('#empty')).toBeVisible();
  await page.locator('[name="query"]').fill('');
  await page.locator('#filters [name="category"]').selectOption('7k');
  await expect(page.locator('#registration-rows')).toContainText('TEST-000001');
  await page.getByRole('button', { name: `Details for ${participant.name}`, exact: true }).click();
  await expect(page.locator('#detail-values')).toContainText('order_fixture');
  await page.locator('#close-details').click();
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await mkdir('artifacts/admin', { recursive: true });
    await page.screenshot({ path: `artifacts/admin/${width}.png`, fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  const pending = page.waitForEvent('download');
  await page.locator('#export').click();
  expect((await pending).suggestedFilename()).toBe('registrations.xlsx');
  expect(exportHeaders['x-admin-csrf']).toBe(session.csrf);
  expect(exportType).toBe('registrations');
  const vendorDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export T-shirt list', exact: true }).click();
  expect((await vendorDownload).suggestedFilename()).toBe('tshirt-printing.xlsx');
  expect(exportType).toBe('tshirts');
  expect(exportHeaders['x-admin-csrf']).toBe(session.csrf);
  await expect(page.locator('#notice')).toHaveText('T-shirt list downloaded.');
  const contactDownload = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export contacts', exact: true }).click();
  expect((await contactDownload).suggestedFilename()).toBe('paid-contacts.xlsx');
  expect(exportType).toBe('contacts');
  expect(exportHeaders['x-admin-csrf']).toBe(session.csrf);
  await expect(page.locator('#notice')).toHaveText('Contact list downloaded.');
  for (const kind of ['tshirts', 'contacts']) {
    failExportType = kind;
    await page.locator(`#export-${kind}`).click();
    await expect(page.locator('#notice')).toContainText('Unable to prepare export.');
    await expect(page.locator(`#export-${kind}`)).toBeEnabled();
  }
  await page.locator('#logout').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#registration-rows')).toBeEmpty();
  await expect(page.locator('#detail-values')).toBeEmpty();
  await expect(page.locator('#admin-password')).toHaveValue('');
  await page.locator('#admin-password').fill('browser-fixture-password');
  await page.locator('#login-submit').click();
  await expect(page.locator('#registration-rows')).toContainText(participant.name);
  signedIn = false;
  await page.locator('#export-contacts').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#registration-rows')).toBeEmpty();
});

test('admin records single and school cash entries and edits player details', async ({ page }) => {
  let signedIn = true;
  const records = [];
  const requests = [];
  const player = { name: 'Cash Runner', email: null, phone: '+919000090000', category: '3k', shirt_size: '28', area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109', tshirt_name: '  Cash PRINT  ', date_of_birth: '2000-01-01', prize_division: 'boys', rules_acknowledged: true, no_refund_acknowledged: true, instagram_confirmed: true, whatsapp_confirmed: true, guardian_consent: false };
  const school = Array.from({ length: 50 }, (_, index) => ({ ...player, name: `School Player ${index + 1}` }));
  player.is_differently_abled = true;
  await page.route('**/api/admin/**', route => {
    const request = route.request(); const path = new URL(request.url()).pathname;
    if (!signedIn) return route.fulfill({ status: 401, json: { detail: 'Administrator sign-in required.' } });
    if (path.endsWith('/session')) return route.fulfill({ json: { csrf: 'cash-fixture-token', idle_seconds: 900 } });
    if (request.method() !== 'GET') expect(request.headers()['x-admin-csrf']).toBe('cash-fixture-token');
    if (path.endsWith('/cash-preview')) return route.fulfill({ json: { participants: school, total_paise: 1250000 } });
    if (path.endsWith('/cash-registrations')) {
      const payload = request.postDataJSON(); requests.push(payload);
      const added = payload.participants.map(participant => {
        const index = records.length + 1;
        const record = { ...participant, policy_version: '2026-12-22-r3', id: `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`, registration_number: `AK 26${String(index).padStart(4, '0')}`, revision: 1, group_name: payload.group_name, receipt_reference: payload.receipt_reference, source: 'cash', amount_paise: 25000, currency: 'INR', status: 'PAID_CASH', bib: null, created_at: '2026-12-01T00:00:00Z', refunded_paise: 0, email_status: 'not_applicable', pdf_ready: false };
        records.push(record); return record;
      });
      return route.fulfill({ status: 201, json: { participants: added, total_paise: added.length * 25000, status: 'PAID_CASH' } });
    }
    if (request.method() === 'PATCH') {
      const payload = request.postDataJSON(); expect(payload.revision).toBe(1);
      Object.assign(records.find(record => path.endsWith(record.id)), payload, { revision: 2 });
      return route.fulfill({ json: { revision: 2 } });
    }
    return route.fulfill({ json: { items: records.slice(0, 25), total: records.length, differently_abled_paid_count: records.filter(record => record.is_differently_abled === true).length } });
  });
  await page.goto('/admin');
  await page.locator('#new-cash').click();
  await page.locator('#cash-form [name="group_name"]').fill('School One');
  await page.locator('#cash-form [name="receipt_reference"]').fill('RECEIPT-001');
  for (const [field, value] of Object.entries(player)) {
    if (value === null) continue;
    const input = page.locator(`#cash-form [name="${field}"]`);
    if (['category', 'shirt_size', 'prize_division'].includes(field)) await input.selectOption(value);
    else if (typeof value === 'boolean') await input.setChecked(value);
    else await input.fill(value);
  }
  await page.locator('#cash-save').click();
  expect(requests).toHaveLength(0);
  await page.locator('#cash-form [name="cash_received"]').check();
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.locator('#cash-dialog').evaluate(element => { element.scrollTop = 0; });
    await mkdir('artifacts/admin', { recursive: true });
    await page.screenshot({ path: `artifacts/admin/cash-${width}.png` });
    expect(await page.locator('#cash-dialog').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.locator('#cash-save').click();
  await expect(page.locator('#cash-results')).toContainText('AK 260001');
  expect(requests[0]).toMatchObject({ cash_received: true, participants: [player] });
  await page.locator('#close-cash').click();
  await expect(page.locator('#registration-rows')).toContainText('PAID BY CASH');
  await expect(page.locator('#differently-abled-count')).toContainText(': 1');
  await expect(page.locator('#registration-rows tr').first().locator('td').nth(7)).toHaveText('AK 260001');
  await page.getByRole('button', { name: 'Details for Cash Runner', exact: true }).click();
  await expect(page.locator('#detail-values dt').filter({ hasText: /^Bib$/ }).locator('xpath=following-sibling::dd[1]')).toHaveText('AK 260001');
  expect(await page.locator('#detail-values .printing-name').textContent()).toBe(player.tshirt_name);
  await page.locator('#edit-participant').click();
  await expect(page.locator('#edit-form [name="category"]')).toBeEnabled();
  await expect(page.locator('#upgrade-settlement')).toBeHidden();
  await expect(page.locator('#edit-form [name="is_differently_abled"]')).toBeChecked();
  await page.locator('#edit-form [name="is_differently_abled"]').uncheck();
  await page.locator('#edit-form [name="name"]').fill('Corrected Cash Runner');
  await expect(page.locator('#edit-form [name="tshirt_name"]')).toHaveValue(player.tshirt_name);
  await page.locator('#edit-form button[type="submit"]').click();
  await expect(page.locator('#registration-rows')).toContainText('Corrected Cash Runner');
  await expect(page.locator('#differently-abled-count')).toContainText(': 0');
  expect(records[0].is_differently_abled).toBe(false);
  await expect(page.locator('#registration-rows')).toContainText('AK 260001');
  await page.reload();
  await expect(page.locator('#registration-rows tr').first().locator('td').nth(7)).toHaveText('AK 260001');
  await page.screenshot({ path: 'artifacts/admin/cash-bib-numbers.png', fullPage: true });
  await page.locator('#new-cash').click();
  await page.locator('#cash-form [name="group_name"]').fill('School Two');
  await page.locator('#cash-form [name="receipt_reference"]').fill('RECEIPT-002');
  await page.locator('#cash-form [value="csv"]').check();
  await page.locator('#cash-file').setInputFiles({ name: 'school.csv', mimeType: 'text/csv', buffer: Buffer.from('name,email,phone,category,shirt_size,area_name,post,taluk,district,pincode\n') });
  await expect(page.locator('#cash-preview tr')).toHaveCount(50);
  expect(await page.locator('#cash-preview .printing-name').first().textContent()).toBe(player.tshirt_name);
  await expect(page.locator('#cash-total')).toContainText('50 players');
  await expect(page.locator('#cash-total')).toContainText('12,500.00');
  await page.locator('#cash-form [name="cash_received"]').check();
  await page.locator('#cash-save').click();
  await expect(page.locator('#cash-results li')).toHaveCount(50);
  expect(requests[1].participants).toHaveLength(50);
  expect(requests[1].request_key).not.toBe(requests[0].request_key);
  await page.locator('#close-cash').click();
  await expect(page.locator('#registration-rows tr').nth(1).locator('td').nth(7)).toHaveText('AK 260002');
  signedIn = false;
  await page.locator('#refresh').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#cash-preview')).toBeEmpty();
  await expect(page.locator('#cash-results')).toBeEmpty();
  await expect(page.locator('#cash-form [name="group_name"]')).toHaveValue('');
});

test('admin BIB fallback is limited to paid cash and preserves existing bibs', async ({ page }) => {
  const cases = [
    { source: 'cash', status: 'PAID_CASH', bib: null, registration_number: 'AK 260010', expected: 'AK 260010' },
    { source: 'cash', status: 'PAID_CASH', bib: null, registration_number: null, expected: '-' },
    { source: 'cash', status: 'PAID_CASH', bib: 'LEGACY-001', registration_number: 'AK 260011', expected: 'LEGACY-001' },
    { source: 'razorpay', status: 'PENDING', bib: null, registration_number: 'AK 260012', expected: '-' },
    { source: 'razorpay', status: 'FAILED', bib: null, registration_number: 'AK 260013', expected: '-' },
    { source: 'razorpay', status: 'CONFIRMED', bib: 'AK 260014', registration_number: 'AK 260014', expected: 'AK 260014' },
    { source: 'razorpay', status: 'CONFIRMED', bib: 'TEST-000015', registration_number: 'AK 260015', expected: 'TEST-000015' },
    { source: 'demo', status: 'success', bib: 'DEMO-000016', registration_number: null, expected: 'DEMO-000016' }
  ];
  const items = cases.map((entry, index) => ({ id: `bib-fixture-${index}`, name: `Fixture ${index}`, category: '3k', shirt_size: '36', amount_paise: 25000, currency: 'INR', email: '', created_at: '2026-12-04T00:00:00Z', refunded_paise: 0, ...entry }));
  await page.route('**/api/admin/**', route => route.fulfill({ json: new URL(route.request().url()).pathname.endsWith('/session')
    ? { csrf: 'bib-fixture-token', idle_seconds: 900 }
    : { items, total: items.length } }));
  await page.goto('/admin');
  await expect(page.locator('#registration-rows tr')).toHaveCount(cases.length);
  for (const [index, entry] of cases.entries()) {
    await expect(page.locator('#registration-rows tr').nth(index).locator('td').nth(7)).toHaveText(entry.expected);
    await page.getByRole('button', { name: `Details for Fixture ${index}`, exact: true }).click();
    await expect(page.locator('#detail-values dt').filter({ hasText: /^Bib$/ }).locator('xpath=following-sibling::dd[1]')).toHaveText(entry.expected);
    await page.locator('#close-details').click();
  }
});

test('admin paid cash WhatsApp drafts exclude private responses and opt-in filters show paid counts', async ({ page }) => {
  const printingNotice = 'Due to the limited production time, registrations received from 23 December will include a T-shirt without personalised name printing. Thank you for your understanding.';
  const base = { source: 'cash', status: 'PAID_CASH', phone: '+919000090000', category: '3k', shirt_size: '36', amount_paise: 25000, currency: 'INR', email: 'private@example.com', date_of_birth: '2000-01-01', area_name: 'PRIVATE AREA', created_at: '2026-12-08T00:00:00Z', refunded_paise: 0 };
  const items = [
    { ...base, id: 'cash-opt-in', name: 'Fictional & Runner', registration_number: 'AK 260010', is_differently_abled: true, created_at: '2026-12-23T07:30:00Z', tshirt_printing_notice: printingNotice },
    { ...base, id: 'legacy-cash', name: 'Legacy Runner', registration_number: 'AK 260011', is_differently_abled: null },
    { ...base, id: 'online', name: 'Online Runner', registration_number: 'AK 260012', source: 'razorpay', payment_mode: 'live', status: 'CONFIRMED', is_differently_abled: true },
    { ...base, id: 'pending', name: 'Pending Runner', registration_number: 'AK 260013', status: 'PENDING' },
    { ...base, id: 'invalid-phone', name: 'Invalid Phone', registration_number: 'AK 260014', phone: 'javascript:alert(1)' },
    { ...base, id: 'missing-number', name: 'Missing Number', registration_number: null }
  ];
  let selectedFilter;
  await page.route('**/api/admin/**', route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/session')) return route.fulfill({ json: { csrf: 'whatsapp-fixture-only', idle_seconds: 900 } });
    selectedFilter = url.searchParams.get('differently_abled');
    const filtered = selectedFilter === 'yes' ? items.filter(item => item.is_differently_abled === true) : items;
    return route.fulfill({ json: { items: filtered, total: filtered.length, differently_abled_paid_count: 2 } });
  });
  await page.context().route('https://wa.me/**', route => route.fulfill({ contentType: 'text/html', body: '<title>Intercepted WhatsApp draft</title>' }));
  await page.goto('/admin');
  await expect(page.locator('#registration-rows tr')).toHaveCount(6);
  await expect(page.locator('#registration-rows .cash-whatsapp')).toHaveCount(2);
  await expect(page.locator('#differently-abled-count')).toHaveText('Differently-abled opt-ins (paid, matching filters): 2');
  const link = page.locator('#registration-rows .cash-whatsapp').first();
  const destination = new URL(await link.getAttribute('href'));
  expect(destination.origin + destination.pathname).toBe('https://wa.me/919000090000');
  const draft = destination.searchParams.get('text');
  expect(draft).toContain(printingNotice);
  expect(new URL(await page.locator('#registration-rows .cash-whatsapp').nth(1).getAttribute('href')).searchParams.get('text')).not.toContain(printingNotice);
  for (const text of ['Fictional & Runner', 'AK 260010', '3K', '250.00', '27 December 2026', '6:00 AM IST', 'Govt. Higher Secondary School']) expect(draft).toContain(text);
  expect(draft).not.toMatch(/differently|disabled|private@example|PRIVATE AREA|2000-01-01|csrf/i);
  await expect(link).toHaveAttribute('target', '_blank');
  await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  const opening = page.waitForEvent('popup');
  await link.click();
  const popup = await opening;
  await popup.waitForLoadState('domcontentloaded');
  expect(popup.url()).toBe(destination.href);
  await popup.close();
  for (const item of [items[0], items[1], items[2]]) {
    await page.getByRole('button', { name: `Details for ${item.name}`, exact: true }).click();
    await expect(page.locator('#detail-whatsapp a')).toHaveCount(item.source === 'cash' ? 1 : 0);
    await expect(page.locator('#detail-values dt').filter({ hasText: /^Differently abled/ }).locator('xpath=following-sibling::dd[1]')).toHaveText(item.is_differently_abled === true ? 'Yes' : 'Not recorded');
    await page.locator('#close-details').click();
  }
  await page.locator('#filters [name="differently_abled"]').selectOption('yes');
  await expect(page.locator('#registration-rows tr')).toHaveCount(2);
  expect(selectedFilter).toBe('yes');
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await mkdir('artifacts/admin', { recursive: true });
    await page.screenshot({ path: `artifacts/admin/whatsapp-opt-in-${width}.png`, fullPage: true });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

for (const source of ['cash', 'razorpay']) {
  test(`admin upgrades paid ${source} 3K entry only after cash settlement`, async ({ page }) => {
    const record = {
      id: '00000000-0000-4000-8000-000000000101', name: 'Upgrade Preview Runner', tshirt_name: 'UPGRADE PREVIEW',
      source, payment_mode: 'live', status: source === 'cash' ? 'PAID_CASH' : 'CONFIRMED', category: '3k',
      registration_number: 'AK 260101', bib: source === 'cash' ? null : 'AK 260101', amount_paise: 25000,
      upgrade_cash_paise: 0, currency: 'INR', revision: 1, date_of_birth: '2000-01-01', prize_division: 'boys',
      email: 'preview@example.com', phone: '+919000090000', shirt_size: '36', area_name: 'Kalpaganur',
      post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109', policy_version: '2026-12-22-r3',
      rules_acknowledged: true, no_refund_acknowledged: true, instagram_confirmed: true, whatsapp_confirmed: true,
      guardian_consent: false, created_at: '2026-12-11T00:00:00Z', refunded_paise: 0
    };
    const requests = [];
    await page.route('**/api/admin/**', route => {
      const request = route.request();
      if (new URL(request.url()).pathname.endsWith('/session')) return route.fulfill({ json: { csrf: 'upgrade-fixture', idle_seconds: 900 } });
      if (request.method() === 'PATCH') {
        const payload = request.postDataJSON(); requests.push(payload);
        expect(request.headers()['x-admin-csrf']).toBe('upgrade-fixture');
        expect(payload).toMatchObject({ category: '7k', revision: 1, upgrade_cash_received: true, upgrade_receipt_reference: 'UPGRADE-PREVIEW-001' });
        expect(payload).not.toHaveProperty('amount_paise');
        expect(payload).not.toHaveProperty('upgrade_cash_paise');
        Object.assign(record, payload, { revision: 2, upgrade_cash_paise: 5000, upgraded_at: '2026-12-11T01:00:00Z' });
        return route.fulfill({ json: { id: record.id, revision: 2 } });
      }
      return route.fulfill({ json: { items: [record], total: 1, differently_abled_paid_count: 0 } });
    });
    await page.goto('/admin');
    await page.getByRole('button', { name: `Details for ${record.name}`, exact: true }).click();
    await page.locator('#edit-participant').click();
    const category = page.locator('#edit-form [name=category]');
    await expect(category).toBeEnabled();
    await expect(page.locator('#upgrade-settlement')).toBeHidden();
    await category.selectOption('7k');
    await expect(page.locator('#upgrade-amount')).toContainText('50.00');
    await page.locator('#edit-form button[type=submit]').click();
    expect(requests).toHaveLength(0);
    await page.locator('#edit-form [name=upgrade_receipt_reference]').fill('UPGRADE-PREVIEW-001');
    await page.locator('#edit-form button[type=submit]').click();
    expect(requests).toHaveLength(0);
    await page.locator('#edit-form [name=upgrade_cash_received]').check();
    await category.selectOption('3k');
    await expect(page.locator('#upgrade-settlement')).toBeHidden();
    await category.selectOption('7k');
    await expect(page.locator('#edit-form [name=upgrade_cash_received]')).not.toBeChecked();
    await expect(page.locator('#edit-form [name=upgrade_receipt_reference]')).toHaveValue('');
    await page.locator('#edit-form [name=date_of_birth]').fill('2011-12-28');
    await page.locator('#edit-form [name=guardian_consent]').check();
    await page.locator('#edit-form [name=upgrade_receipt_reference]').fill('UPGRADE-PREVIEW-001');
    await page.locator('#edit-form [name=upgrade_cash_received]').check();
    await page.locator('#edit-form button[type=submit]').click();
    expect(requests).toHaveLength(0);
    await page.locator('#edit-form [name=date_of_birth]').fill('2000-01-01');
    for (const width of [390, 1440]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.locator('#upgrade-settlement').scrollIntoViewIfNeeded();
      await mkdir('artifacts/admin', { recursive: true });
      await page.screenshot({ path: `artifacts/admin/upgrade-${source}-${width}.png` });
      expect(await page.locator('#edit-dialog').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
    }
    await page.locator('#edit-form button[type=submit]').click();
    await expect(page.locator('#edit-dialog')).not.toBeVisible();
    expect(requests).toHaveLength(1);
    await expect(page.locator('#registration-rows tr').first().locator('td').nth(3)).toHaveText('7K');
    await expect(page.locator('#registration-rows tr').first().locator('td').nth(5)).toContainText('300.00');
    await expect(page.locator('#registration-rows tr').first().locator('td').nth(7)).toHaveText('AK 260101');
    if (source === 'cash') {
      const draft = new URL(await page.locator('#registration-rows .cash-whatsapp').getAttribute('href')).searchParams.get('text');
      expect(draft).toContain('300.00'); expect(draft).toContain('7K');
    }
    await page.reload();
    await page.getByRole('button', { name: `Details for ${record.name}`, exact: true }).click();
    await expect(page.locator('#detail-values')).toContainText('UPGRADE-PREVIEW-001');
    await page.locator('#edit-participant').click();
    await expect(category).toHaveValue('7k');
    await expect(category).toBeDisabled();
    await expect(page.locator('#upgrade-settlement')).toBeHidden();
  });
}

test('admin category selection stays locked for unpaid refunded test and 7K entries', async ({ page }) => {
  const cases = [
    { source: 'razorpay', payment_mode: 'live', status: 'PENDING', category: '3k' },
    { source: 'razorpay', payment_mode: 'live', status: 'FAILED', category: '3k' },
    { source: 'razorpay', payment_mode: 'live', status: 'REFUNDED', category: '3k' },
    { source: 'razorpay', payment_mode: 'live', status: 'PARTIALLY_REFUNDED', category: '3k' },
    { source: 'razorpay', payment_mode: 'test', status: 'CONFIRMED', category: '3k' },
    { source: 'cash', status: 'PAID_CASH', category: '7k' }
  ];
  const items = cases.map((entry, index) => ({ id: `locked-${index}`, name: `Locked Preview ${index}`, registration_number: `AK 26010${index}`, tshirt_name: 'PREVIEW', date_of_birth: '2000-01-01', prize_division: 'boys', shirt_size: '36', currency: 'INR', amount_paise: entry.category === '7k' ? 30000 : 25000, created_at: '2026-12-11T00:00:00Z', ...entry }));
  await page.route('**/api/admin/**', route => route.fulfill({ json: new URL(route.request().url()).pathname.endsWith('/session') ? { csrf: 'locked-upgrade-fixture', idle_seconds: 900 } : { items, total: items.length } }));
  await page.goto('/admin');
  for (const item of items) {
    await page.getByRole('button', { name: `Details for ${item.name}`, exact: true }).click();
    await page.locator('#edit-participant').click();
    await expect(page.locator('#edit-form [name=category]')).toBeDisabled();
    await expect(page.locator('#upgrade-settlement')).toBeHidden();
    await page.locator('#close-edit').click();
  }
});