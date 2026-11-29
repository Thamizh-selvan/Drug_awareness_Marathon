import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';

test('all public pages use the configured brand and named contacts', async ({ page, request }) => {
  const config = await (await request.get('/api/event')).json();
  for (const path of ['/', '/about', '/contact', '/terms', '/privacy', '/refund', '/pricing']) {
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
    const directory = `artifacts/rebrand/${width}`;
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
      await page.locator('#route').screenshot({ path: `${directory}/routes-${route}.png`, style: '.track { visibility: hidden; }' });
      await page.locator('#route-profile').screenshot({ path: `${directory}/elevation-${route}.png`, style: '.track { visibility: hidden; }' });
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.goto('/contact');
    await page.locator('#contact').screenshot({ path: `${directory}/contact.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});