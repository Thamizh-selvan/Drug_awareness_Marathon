import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

test('all public pages use the configured brand and named contacts', async ({ page, request }) => {
  const config = await (await request.get('/api/event')).json();
  for (const path of ['/', '/about', '/contact', '/terms', '/privacy', '/refund', '/pricing', '/volunteer']) {
    await page.goto(path);
    await expect(page).toHaveTitle(new RegExp(config.event.name_en));
    expect(await page.locator('body').innerText()).not.toMatch(/Kalpaganur Run|கல்பகனூர் நம்பிக்கை/i);
    await expect(page.locator('header .association-logo').first()).toHaveAttribute('alt', config.organiser.logo_alt_en);
    for (const contact of config.contacts) await expect(page.locator(`footer a[href="tel:${contact.phone}"]`)).toContainText(contact.name_en);
  }
  await page.goto('/contact');
  for (const contact of config.contacts) {
    await expect(page.locator(`a[aria-label="WhatsApp ${contact.name_en}"]`)).toHaveAttribute('href', new RegExp(`https://wa.me/${contact.phone.slice(1)}`));
  }
  await page.locator('#language-toggle').click();
  await expect(page.locator('header .association-logo').first()).toHaveAttribute('alt', config.organiser.logo_alt_ta);
});

test('simulated checkout still issues only a demo bib', async ({ page }) => {
  await page.goto('/');
  await page.locator('#runner-name').fill('Demo Rebrand Check');
  await page.locator('#shirt-size').selectOption('M');
  await page.locator('#demo-consent').check();
  await page.locator('#demo-start').click();
  await page.locator('[data-outcome="success"]').click();
  await expect(page.locator('#checkout-status')).toContainText('No money was charged');
  await expect(page.locator('#bib-number')).toContainText('DEMO-');
  await page.locator('#checkout-close').click();
  await page.reload();
  await expect(page.locator('#demo-history')).toContainText('Demo Rebrand Check');
  await page.locator('#demo-clear').click();
});

test('capture branded views and check both routes at mobile and desktop sizes', async ({ page }) => {
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    const directory = `artifacts/v2/${width}`;
    await mkdir(directory, { recursive: true });
    await page.goto('/');
    for (const [name, selector] of [['header', 'body > .shell > header'], ['hero', '#start'], ['footer', 'body > .shell > footer']]) {
      await page.locator(selector).screenshot({ path: `${directory}/${name}.png` });
    }
    await page.locator('#route').scrollIntoViewIfNeeded();
    for (const route of ['3k', '7k']) {
      await page.locator(`input[name="route-distance"][value="${route}"]`).check();
      await expect(page.locator('#route-map')).toHaveAttribute('data-route', route);
      await expect(page.locator('#route-map .leaflet-overlay-pane path')).toHaveCount(2);
      await expect(page.locator('#route-profile svg')).toBeVisible();
      const plotWidth = await page.locator('#route-profile svg').evaluate(svg => svg.viewBox.baseVal.width);
      expect(plotWidth).toBeGreaterThanOrEqual(width === 1440 ? 700 : 280);
      await expect(page.locator('#route-map [title="Running direction"]')).toBeVisible();
      await expect(page.locator('#route-map .leaflet-marker-icon[title*="START / FINISH"]')).toHaveCount(2);
      await expect(page.locator('#route-points')).not.toContainText('Start line');
      await page.locator('#route').screenshot({ path: `${directory}/routes-${route}.png`, style: '.track { visibility: hidden; }' });
      await page.locator('#route-profile').screenshot({ path: `${directory}/elevation-${route}.png`, style: '.track { visibility: hidden; }' });
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.locator('#medal').scrollIntoViewIfNeeded();
    await expect(page.locator('#medal picture img')).toBeVisible();
    expect(await page.locator('#medal picture img').evaluate(image => image.complete && image.naturalWidth > 0)).toBe(true);
    await page.locator('#medal').screenshot({ path: `${directory}/medal.png`, animations: 'disabled', style: '.track { visibility: hidden; }' });
    await page.goto('/contact');
    await page.locator('#contact').screenshot({ path: `${directory}/contact.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

test('test checkout waits for server confirmation, not the SDK callback', async ({ page }) => {
  const identifier = '00000000-0000-4000-8000-000000000001';
  let confirmed = false;
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: true, test_only: true, amount_paise: 25000, currency: 'INR' } }));
  await page.route('**/api/registrations', route => route.fulfill({ json: { id: identifier, status: 'PENDING', checkout: { order_id: 'order_browser_fixture', name: 'Test organiser' } } }));
  await page.route(`**/api/registrations/${identifier}`, route => route.fulfill({ json: { id: identifier, status: confirmed ? 'CONFIRMED' : 'PENDING', bib: confirmed ? 'TEST-000001' : null, pdf_ready: confirmed, email_status: 'disabled' } }));
  await page.addInitScript(() => {
    window.Razorpay = class {
      constructor(options) { this.options = options; }
      on() {}
      open() { this.options.handler({}); }
    };
  });
  await page.goto('/');
  await page.locator('[name="test-name"]').fill('Demo Browser Runner');
  await page.locator('[name="test-email"]').fill('runner@example.com');
  await page.locator('[name="test-shirt"]').selectOption('M');
  await page.locator('[name="test-consent"]').check();
  await page.locator('#test-pay').click();
  await expect(page.locator('#test-payment-status')).toContainText('PENDING');
  await expect(page.locator('#test-confirmation')).toBeHidden();
  confirmed = true;
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-confirmation')).toBeVisible();
  await expect(page.locator('#test-bib-download')).toHaveAttribute('href', `/api/registrations/${identifier}/bib.pdf`);
  await page.reload();
  await expect(page.locator('#test-bib-number')).toHaveText('TEST-000001');
});