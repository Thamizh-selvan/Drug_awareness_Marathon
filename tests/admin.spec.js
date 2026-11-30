import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

test('admin sign-in, filters, details and export keep participant data protected', async ({ page }) => {
  let signedIn = false;
  let exportHeaders;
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
      expect(url.searchParams.get('category')).toBe('7k');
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
  await page.locator('[name="category"]').selectOption('7k');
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
  await page.locator('#logout').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#registration-rows')).toBeEmpty();
  await expect(page.locator('#detail-values')).toBeEmpty();
  await expect(page.locator('#admin-password')).toHaveValue('');
  await page.locator('#admin-password').fill('browser-fixture-password');
  await page.locator('#login-submit').click();
  await expect(page.locator('#registration-rows')).toContainText(participant.name);
  signedIn = false;
  await page.locator('#refresh').click();
  await expect(page.locator('#login-view')).toBeVisible();
  await expect(page.locator('#registration-rows')).toBeEmpty();
});