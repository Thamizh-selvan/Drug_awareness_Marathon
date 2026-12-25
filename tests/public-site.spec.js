import { test, expect } from '@playwright/test';
import { mkdir, writeFile } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';

let livePages;
async function useLivePages(page) {
  if (!livePages) livePages = JSON.parse(execFileSync(process.platform === 'win32' ? '.venv/Scripts/python.exe' : 'python', ['-c', `
import json
from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from demo.app import create_app
with TemporaryDirectory() as folder:
    with patch('demo.razorpay_payments.datetime', wraps=datetime) as clock, TestClient(create_app(Path(folder) / 'live-preview.sqlite3')) as client:
        clock.now.return_value = datetime(2026, 12, 19, tzinfo=timezone.utc)
        print(json.dumps({path: client.get(path).text for path in ['/', '/about', '/contact', '/terms', '/privacy', '/refund', '/pricing', '/volunteer']}))
`], { encoding: 'utf8', maxBuffer: 4 * 1024 * 1024, env: { ...process.env, RAZORPAY_MODE: 'live', RAZORPAY_LIVE_ENABLED: 'false', RAZORPAY_KEY_ID: '', RAZORPAY_KEY_SECRET: '', RAZORPAY_WEBHOOK_SECRET: '' } }));
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    return route.request().isNavigationRequest() && livePages[path] ? route.fulfill({ contentType: 'text/html', body: livePages[path] }) : route.continue();
  });
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: false, test_only: false, mode: 'live', amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR' } }));
}

async function acceptParticipantTerms(page) {
  if (!await page.locator('#registration-terms').evaluate(element => element.open)) await page.locator('#terms-open').click();
  await page.locator('[name="test-consent"]').check();
  await page.locator('#terms-accept').click();
}

for (const width of [360, 1440]) test(`Public phone search validates input and renders only matching details at ${width}px`, async ({ page }) => {
  await useLivePages(page);
  await page.setViewportSize({ width, height: 900 });
  let requests = 0;
  let outcome = 'found';
  await page.route('**/api/registrations/search', route => {
    requests++;
    expect(route.request().method()).toBe('POST');
    expect(route.request().url()).not.toContain('9000090000');
    expect(route.request().postDataJSON()).toEqual({ phone: '9000090000' });
    return route.fulfill({ status: outcome === 'limited' ? 429 : 200, json: {
      items: outcome === 'found' ? [
        { name: '<img src=x onerror=alert(1)>', tshirt_name: '  Print Name  ', phone: '+919000090000', registration_number: 'AK 260813' },
        { name: 'Second Runner', tshirt_name: 'A'.repeat(120), phone: '+919000090000', registration_number: null }
      ] : []
    } });
  });
  await page.goto('/');
  await page.locator('.search-registration-link').click();
  const input = page.locator('#phone-search-input');
  const submit = page.locator('#phone-search-submit');
  const results = page.locator('#phone-search-results');
  for (const value of ['AK260813', '90000', 'Runner name', '1234567890']) {
    await input.fill(value);
    await submit.click();
    expect(await input.evaluate(element => element.checkValidity())).toBe(false);
  }
  expect(requests).toBe(0);
  await input.fill('9000090000');
  await input.press('Enter');
  await expect(results.locator('li')).toHaveCount(2);
  await expect(results.locator('dd').first()).toHaveText('<img src=x onerror=alert(1)>');
  await expect(results.locator('img')).toHaveCount(0);
  expect(await results.locator('dd').nth(1).textContent()).toBe('  Print Name  ');
  await expect(results.locator('dd')).toHaveCount(8);
  await expect(results.locator('dt').filter({ hasText: /^T-shirt number$/ })).toHaveCount(2);
  await expect(results.locator('dd').nth(2)).toHaveText('AK 260813');
  await expect(results.locator('dd').nth(6)).toHaveText('-');
  expect(await page.locator('#registration-search .inner').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  expect(await page.locator('#registration-search .inner').evaluate(element => element.getBoundingClientRect().right)).toBeLessThan(width * (width <= 800 ? 0.64 : 0.51));
  await mkdir('artifacts/phone-search', { recursive: true });
  await page.locator('#registration-search').scrollIntoViewIfNeeded();
  await page.screenshot({ path: `artifacts/phone-search/results-${width}.png` });
  await page.locator('#language-toggle').click();
  await expect(results.locator('dt').filter({ hasText: 'டி-சர்ட் எண்' })).toHaveCount(2);
  await expect(results.locator('dd').nth(2)).toHaveText('AK 260813');
  expect(await page.locator('#registration-search .inner').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
  await results.screenshot({ path: `artifacts/phone-search/results-${width}-ta.png` });
  await page.locator('#language-toggle').click();
  await input.fill('9000090001');
  await expect(results).toBeHidden();
  await input.fill('9000090000');
  outcome = 'empty';
  await submit.click();
  await expect(page.locator('#phone-search-status')).toHaveText('No confirmed registration found for this mobile number.');
  outcome = 'limited';
  await submit.click();
  await expect(page.locator('#phone-search-status')).toHaveText('Too many searches. Please try again in a minute.');
  await page.locator('#language-toggle').click();
  await expect(page.locator('#phone-search-heading')).toHaveText('எனது பதிவைத் தேடுங்கள்');
  await page.locator('#phone-search-clear').click();
  await expect(input).toHaveValue('');
  await expect(results).toBeHidden();
  await expect(page.locator('#phone-search-status')).toBeEmpty();
});

async function fillParticipantRules(page) {
  await page.locator('[name="test-tshirt_name"]').fill('  Tamil Runner  ');
  await page.locator('[name="test-date_of_birth"]').fill('2000-01-01');
  await page.locator('[name="test-prize_division"]').selectOption('girls');
  await acceptParticipantTerms(page);
}

test('Official channels and new branding are prominent across viewports and languages', async ({ page }) => {
  test.setTimeout(90000);
  await useLivePages(page);
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  for (const width of [360, 390, 800, 801, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const language of ['en', 'ta']) {
      if (await page.locator('html').getAttribute('lang') !== language) await page.locator('#language-toggle').click();
      const channels = page.locator('.event-updates');
      await expect(channels).toBeInViewport();
      await expect(channels).toHaveCSS('background-color', 'rgb(255, 194, 14)');
      const bannerBounds = await channels.boundingBox();
      expect(bannerBounds.height).toBeLessThan(width > 1150 ? 380 : 520);
      expect(bannerBounds.x + bannerBounds.width).toBeLessThanOrEqual(width * (width <= 800 ? 0.64 : 0.51) - 8);
      await expect(channels.locator('.updates-mascot')).toHaveJSProperty('complete', true);
      expect(await channels.locator('.updates-mascot').evaluate(image => image.naturalWidth)).toBeGreaterThan(0);
      await expect(channels.locator('nav a')).toHaveCount(2);
      await expect(channels.locator('nav a').nth(0)).toHaveAttribute('href', 'https://whatsapp.com/channel/0029VbEFGYQ1XqubJbDyAC21');
      await expect(channels.locator('nav a').nth(1)).toHaveAttribute('href', 'https://www.instagram.com/ak_aura26/');
      for (const link of await channels.locator('a').all()) {
        await expect(link).toHaveAttribute('target', '_blank');
        await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      }
      await expect(page.locator('.brand img')).toHaveJSProperty('complete', true);
      expect(await page.locator('.brand img').evaluate(image => image.naturalWidth)).toBeGreaterThan(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      expect(await channels.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
      await expect(page.locator('.hero [data-copy="tagline"]')).toHaveText(language === 'ta' ? 'போதைப்பொருள் ஒழிப்புக்கான ஓட்டம்' : 'Fight Against Drugs');
      await expect(page.locator('.hero [data-copy="taglineTamil"]')).toHaveText('போதைப்பொருள் ஒழிப்புக்கான ஓட்டம்');
      await expect(page.locator('.hero-slogan [lang="ta"]')).toHaveText('போதையற்ற சமூகத்திற்காக ஓடுவோம்!');
      await expect(page.locator('.hero-slogan [lang="en"]')).toHaveText("Let's Run for a Drug-Free Society!");
      for (const text of await page.locator('.hero-copy, .hero-slogan').all()) {
        expect(await text.evaluate(element => element.getBoundingClientRect().right)).toBeLessThan(width * (width <= 800 ? 0.64 : 0.51) - 8);
        expect(await text.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
      }
      if (width <= 600) {
        expect(await page.locator('.hero-copy').evaluate(element => element.getBoundingClientRect().right)).toBeLessThan(width * 0.64 - 8);
      }
      if (language === 'ta' && width <= 600) {
        expect(await page.locator('.hero h1').evaluate(element => element.getBoundingClientRect().right)).toBeLessThan(width * 0.64 - 8);
      }
      await mkdir(`artifacts/channels/${width}`, { recursive: true });
      await page.screenshot({ path: `artifacts/channels/${width}/${language}.png` });
    }
  }
  expect(await page.locator('a[href*="adhithakarikaln_aura"]').count()).toBe(0);
  await page.goto('/contact', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#contact a[href="https://whatsapp.com/channel/0029VbEFGYQ1XqubJbDyAC21"]')).toBeVisible();
});

for (const reducedMotion of ['no-preference', 'reduce']) test(`Registration ticker loops without hover or focus pauses with ${reducedMotion}`, async ({ page }) => {
  await useLivePages(page);
  await page.emulateMedia({ reducedMotion });
  await page.goto('/');
  const track = page.locator('.ticker-track');
  const toggle = page.locator('#ticker-toggle');
  if (reducedMotion === 'reduce') {
    await expect(track).toHaveCSS('animation-name', 'none');
    await expect(toggle).toBeVisible();
    await toggle.click();
  } else {
    await toggle.click();
    await expect(track).toHaveCSS('animation-play-state', 'paused');
    await toggle.click();
  }
  await expect(track).toHaveCSS('animation-name', 'registration-news');
  await expect(track).toHaveCSS('animation-play-state', 'running');
  await page.locator('#registration-ticker').hover();
  await expect(track).toHaveCSS('animation-play-state', 'running');
  const firstTime = await track.evaluate(element => element.getAnimations()[0].currentTime);
  await expect.poll(() => track.evaluate(element => element.getAnimations()[0].currentTime)).toBeGreaterThan(firstTime + 100);
  await track.evaluate(element => { element.getAnimations()[0].currentTime = 37900; });
  await expect.poll(() => track.evaluate(element => element.getAnimations()[0].currentTime)).toBeGreaterThan(38100);
  const timing = await track.evaluate(element => {
    const timing = element.getAnimations()[0].effect.getComputedTiming();
    return { iteration: timing.currentIteration, progress: timing.progress };
  });
  expect(timing.iteration).toBeGreaterThanOrEqual(1);
  expect(timing.progress).toBeLessThan(0.2);
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
});

for (const width of [360, 1440]) test(`Registration reopening and printing notice at ${width}px`, async ({ page }) => {
  await useLivePages(page);
  await page.setViewportSize({ width, height: 1000 });
  await page.clock.install();
  let opened = false;
  let requests = 0;
  const notice = 'Due to the limited production time, registrations received from 23 December will include a T-shirt without personalised name printing. Thank you for your understanding.';
  await page.route('**/api/payments/config', route => {
    requests++;
    return route.fulfill({ json: { enabled: true, test_only: false, mode: 'live', amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR', registration_open: opened, opens_at: '2026-12-23T13:00:00+05:30', closes_at: '2026-12-23T19:00:00+05:30', server_now: opened ? '2026-12-23T07:30:00Z' : '2026-12-23T07:29:00Z' } });
  });
  await page.goto('/');
  await expect(page.locator('#test-registration')).toBeHidden();
  await expect(page.locator('#registration-closed [data-registration-scheduled]')).toBeVisible();
  await expect(page.locator('.ticker-copy').first()).toContainText(notice);
  await page.locator('#official-updates').scrollIntoViewIfNeeded();
  await mkdir('artifacts/reopening', { recursive: true });
  await page.screenshot({ path: `artifacts/reopening/scheduled-${width}.png` });
  opened = true;
  await page.clock.fastForward(60200);
  await expect(page.locator('#test-registration')).toBeVisible();
  await expect(page.locator('#test-pay')).toBeEnabled();
  expect(requests).toBeGreaterThan(1);
  await expect(page.locator('#registration-closed')).toBeHidden();
  await expect(page.locator('#registration-printing-notice')).toHaveText(notice);
  await page.locator('#test-checkout').scrollIntoViewIfNeeded();
  await page.screenshot({ path: `artifacts/reopening/open-${width}.png` });
  await page.clock.fastForward(6 * 60 * 60 * 1000);
  await expect(page.locator('#test-registration')).toBeHidden();
  await expect(page.locator('#test-pay')).toBeDisabled();
  await expect(page.locator('#registration-closed [data-registration-ended]')).toBeVisible();
  await page.evaluate(() => localStorage.setItem('live-registration-id', 'reopened-paid-fixture'));
  await page.route('**/api/registrations/reopened-paid-fixture', route => route.fulfill({ json: { id: 'reopened-paid-fixture', test_only: false, status: 'CONFIRMED', registration_number: 'AK 261500', bib: 'AK 261500', pdf_ready: true, email_status: 'disabled', tshirt_printing_notice: notice } }));
  await page.reload();
  await expect(page.locator('#success-printing-notice')).toBeVisible();
  await expect(page.locator('#success-printing-notice')).toHaveText(notice);
  await page.locator('#language-toggle').click();
  await expect(page.locator('#success-printing-notice')).toContainText('தனிப்பட்ட பெயரை அச்சிட இயலாது');
  await page.locator('#test-confirmation').scrollIntoViewIfNeeded();
  await page.screenshot({ path: `artifacts/reopening/success-${width}-ta.png` });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const width of [360, 1440]) test(`Registration cutoff closes an open page and displays organiser contacts at ${width}px`, async ({ page }) => {
  await useLivePages(page);
  await page.setViewportSize({ width, height: 1000 });
  await page.clock.install();
  let closed = false;
  let writes = 0;
  await page.route('**/api/payments/config', route => route.fulfill({ json: {
    enabled: true, test_only: false, mode: 'live', amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR',
    registration_open: !closed, closes_at: '2026-12-21T19:22:00+05:30', server_now: closed ? '2026-12-21T13:52:00Z' : '2026-12-21T13:51:00Z'
  } }));
  await page.route('**/api/registrations', route => { writes++; return route.fulfill({ status: 403, json: { detail: { code: 'registration_closed', message: 'Registration is closed. Please contact the organisers directly.' } } }); });
  await page.goto('/');
  await expect(page.locator('#test-pay')).toBeEnabled();
  await expect(page.locator('#registration-closed')).toBeHidden();
  await expect(page.locator('.ticker-copy').first()).toContainText('Wednesday, 23 December 2026 at 7:00 PM IST');
  await expect(page.locator('.ticker-copy').first().locator('a')).toHaveAttribute('href', 'https://whatsapp.com/channel/0029VbEFGYQ1XqubJbDyAC21');
  await page.locator('#ticker-toggle').click();
  await expect(page.locator('.ticker-track')).toHaveCSS('animation-play-state', 'paused');
  await page.locator('#ticker-toggle').click();
  await page.clock.fastForward(60001);
  await expect(page.locator('#test-registration')).toBeHidden();
  await expect(page.locator('#test-new')).toBeHidden();
  await expect(page.locator('#test-pay')).toBeDisabled();
  await expect(page.locator('#registration-closed')).toBeVisible();
  await expect(page.locator('#test-payment-status')).toBeHidden();
  expect(await page.locator('#registration-closed').evaluate(element => element.getBoundingClientRect().right)).toBeLessThan(width * (width <= 800 ? 0.64 : 0.51) - 8);
  await expect(page.locator('#registration-closed a[href^="tel:"]')).toHaveCount(3);
  await expect(page.locator('#registration-closed')).toContainText('+91 91595 40139');
  await expect(page.locator('#registration-closed')).toContainText('+91 86105 72296');
  await expect(page.locator('#registration-closed')).toContainText('+91 80568 51146');
  await page.locator('#test-registration').dispatchEvent('submit');
  expect(writes).toBe(0);
  await page.locator('#registration-closed').scrollIntoViewIfNeeded();
  await mkdir('artifacts/cutoff', { recursive: true });
  await page.screenshot({ path: `artifacts/cutoff/closed-${width}-en.png` });
  await page.locator('#language-toggle').click();
  await expect(page.locator('#registration-closed')).toContainText('ஏற்பாட்டாளர்களை நேரடியாகத் தொடர்புகொள்ளவும்');
  await page.locator('#registration-closed').scrollIntoViewIfNeeded();
  await page.screenshot({ path: `artifacts/cutoff/closed-${width}-ta.png` });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  closed = true;
  await page.evaluate(() => localStorage.setItem('live-registration-id', 'closed-paid-fixture'));
  await page.route('**/api/registrations/closed-paid-fixture', route => route.fulfill({ json: {
    id: 'closed-paid-fixture', test_only: false, status: 'CONFIRMED', registration_number: 'AK 260754', bib: 'AK 260754', pdf_ready: true, email_status: 'disabled'
  } }));
  await page.reload();
  await expect(page.locator('#test-registration')).toBeHidden();
  await expect(page.locator('#registration-closed')).toBeVisible();
  await expect(page.locator('#test-confirmation')).toBeVisible();
  await expect(page.locator('#test-bib-download')).toHaveAttribute('href', '/api/registrations/closed-paid-fixture/bib.pdf');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await expect(page.locator('.ticker-track')).toHaveCSS('animation-name', 'none');
  await expect(page.locator('#ticker-toggle')).toBeVisible();
  await page.locator('#official-updates').scrollIntoViewIfNeeded();
  await page.screenshot({ path: `artifacts/cutoff/reduced-motion-${width}.png` });
  expect(await page.locator('#official-updates').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
});

test('Registration terms open in a compact dialog and require explicit acceptance', async ({ page }) => {
  await useLivePages(page);
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#registration-terms')).not.toBeVisible();
  await expect(page.locator('[name="test-consent"]')).not.toBeChecked();
  await page.locator('#terms-open').click();
  await expect(page.locator('#registration-terms')).toBeVisible();
  await expect(page.locator('#registration-rules')).toContainText('no-refund');
  await page.keyboard.press('Escape');
  await expect(page.locator('[name="test-consent"]')).not.toBeChecked();
  await expect(page.locator('#terms-open')).toBeFocused();
  await page.locator('#terms-open').click();
  await page.locator('[name="test-consent"]').check();
  await page.locator('#terms-accept').click();
  await expect(page.locator('#registration-terms')).not.toBeVisible();
  await expect(page.locator('#consent-state')).toHaveText('Accepted');
  await page.locator('#test-new').click();
  await expect(page.locator('[name="test-consent"]')).not.toBeChecked();
  await expect(page.locator('#consent-state')).toHaveText('Not yet accepted');
  await page.locator('[name="test-date_of_birth"]').fill('2015-01-01');
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const language of ['en', 'ta']) {
      if (await page.locator('html').getAttribute('lang') !== language) await page.locator('#language-toggle').click();
      await page.locator('#terms-open').click();
      await expect(page.locator('#registration-guardian-declaration')).toBeVisible();
      expect(await page.locator('.terms-body').evaluate(element => element.scrollTop)).toBe(0);
      expect(await page.locator('#registration-terms').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
      await mkdir(`artifacts/usability/${width}`, { recursive: true });
      await page.locator('#registration-terms').screenshot({ path: `artifacts/usability/${width}/terms-${language}.png` });
      await page.locator('#terms-close').click();
      await expect(page.locator('#terms-open')).toBeFocused();
      await page.locator('#test-registration').screenshot({ path: `artifacts/usability/${width}/compact-form-${language}.png`, style: '.track { visibility: hidden; }' });
    }
  }
});

test('Rules leave the track visible beside the text on mobile and desktop', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const language of ['en', 'ta']) {
      if (await page.locator('html').getAttribute('lang') !== language) await page.locator('#language-toggle').click();
      await page.locator('#rules').evaluate(element => element.scrollIntoView({ block: 'start' }));
      await expect(page.locator('#rules')).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
      await expect(page.locator('#rules .inner')).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)');
      const clearTrackMargin = await page.locator('#rules .inner').evaluate(element => {
        const style = getComputedStyle(element);
        const trackLeft = innerWidth * (innerWidth <= 800 ? 0.64 : 0.51) - 8;
        return trackLeft - (element.getBoundingClientRect().right - parseFloat(style.paddingRight));
      });
      expect(clearTrackMargin).toBeGreaterThanOrEqual(0);
      const headingFits = await page.locator('#rules h2').evaluate(async element => {
        await document.fonts.ready;
        const style = getComputedStyle(element);
        const context = document.createElement('canvas').getContext('2d');
        context.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
        return element.textContent.trim().split(/\s+/).every(word => context.measureText(word).width <= element.clientWidth);
      });
      expect(headingFits).toBe(true);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await mkdir(`artifacts/rules-track/${width}`, { recursive: true });
      await page.screenshot({ path: `artifacts/rules-track/${width}/${language}.png` });
    }
  }
});

test('Map expansion fills the viewport and keeps both routes interactive', async ({ page }) => {
  await useLivePages(page);
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.locator('#route').scrollIntoViewIfNeeded();
    await expect(page.locator('#route-expand')).toBeEnabled();
    const normal = await page.locator('#route-map').boundingBox();
    await page.locator('#route-expand').click();
    await expect(page.locator('#route-expanded')).toBeVisible();
    await expect(page.locator('#route-expand')).toHaveAttribute('aria-expanded', 'true');
    await expect.poll(async () => (await page.locator('#route-map').boundingBox()).height).toBeGreaterThan(normal.height);
    for (const category of ['3k', '7k']) {
      await page.locator(`input[name="route-distance"][value="${category}"]`).check();
      await expect(page.locator('#route-map')).toHaveAttribute('data-route', category);
      await expect(page.locator('#route-map .leaflet-overlay-pane path')).toHaveCount(2);
      await page.locator('#route-map .leaflet-control-zoom-in').click();
      await expect(page.locator('#route-map')).not.toHaveClass(/leaflet-zoom-anim/);
      await page.locator('#route-fit').click();
      await expect.poll(() => page.locator('#route-map').evaluate(element => {
        const bounds = element.getBoundingClientRect();
        return [...element.querySelectorAll('.leaflet-overlay-pane path')].every(path => {
          const route = path.getBoundingClientRect();
          return route.left >= bounds.left && route.right <= bounds.right && route.top >= bounds.top && route.bottom <= bounds.bottom;
        });
      })).toBe(true);
      await mkdir(`artifacts/usability/${width}`, { recursive: true });
      await page.screenshot({ path: `artifacts/usability/${width}/expanded-map-${category}.png` });
    }
    await page.keyboard.press('Escape');
    await expect(page.locator('#route-expanded')).not.toBeVisible();
    await expect(page.locator('#route-map-home #route-view')).toHaveCount(1);
    await expect(page.locator('#route-expand')).toBeFocused();
    await page.locator('#route-expand').click();
    await page.locator('#route-expand').click();
    await expect(page.locator('#route-expand')).toHaveAttribute('aria-expanded', 'false');
    await expect(page.locator('#route-map')).toHaveAttribute('data-route', '7k');
  }
});

test('Mascot starts on the stripe, runs forward and celebrates through the finish ribbon', async ({ page }) => {
  test.setTimeout(90000);
  await useLivePages(page);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  for (const [width, language] of [[360, 'en'], [360, 'ta'], [1440, 'en'], [1440, 'ta']]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    if (await page.locator('html').getAttribute('lang') !== language) await page.locator('#language-toggle').click();
    await expect(page.locator('html')).toHaveAttribute('lang', language);
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    const canvas = page.locator('#course-scene');
    await expect(canvas).toHaveAttribute('data-mascot-loaded', 'true');
    await expect.poll(() => canvas.evaluate(element => Math.abs(Number(element.dataset.runnerWorld) - Number(element.dataset.startLine)))).toBeLessThan(1);
    const start = await canvas.evaluate(element => ({ world: Number(element.dataset.runnerWorld), horizontal: Number(element.dataset.runnerX), vertical: Number(element.dataset.runnerY) }));
    expect(start.horizontal).toBeGreaterThan(0);
    expect(start.horizontal).toBeLessThan(width);
    expect(start.vertical).toBeGreaterThan(100);
    expect(start.vertical).toBeLessThan(850);
    const facePixels = await canvas.evaluate(element => {
      const scale = (innerWidth <= 800 ? 68 : 88) / 240;
      const density = element.width / document.documentElement.clientWidth;
      const left = Number(element.dataset.runnerX) - 120 * scale + 75 * scale;
      const top = Number(element.dataset.runnerY) - 275 * scale + 108 * scale;
      const pixels = element.getContext('2d').getImageData(Math.round(left * density), Math.round(top * density), Math.round(70 * scale * density), Math.round(40 * scale * density)).data;
      let light = 0;
      let dark = 0;
      for (let offset = 0; offset < pixels.length; offset += 4) {
        if (pixels[offset] > 230 && pixels[offset + 1] > 230 && pixels[offset + 2] > 200) light++;
        if (pixels[offset] < 50 && pixels[offset + 1] < 75 && pixels[offset + 2] < 70) dark++;
      }
      return { light, dark };
    });
    expect(facePixels.light).toBeGreaterThan(3);
    expect(facePixels.dark).toBeGreaterThan(3);
    await mkdir(`artifacts/usability/${width}`, { recursive: true });
    await page.screenshot({ path: `artifacts/usability/${width}/mascot-start.png` });
    await writeFile(`artifacts/usability/${width}/track-start.png`, Buffer.from(await canvas.evaluate(element => element.toDataURL('image/png').split(',')[1]), 'base64'));
    await page.evaluate(() => window.scrollTo({ top: (document.documentElement.scrollHeight - innerHeight) * 0.45, behavior: 'instant' }));
    await expect.poll(() => canvas.evaluate(element => Number(element.dataset.runnerWorld))).toBeGreaterThan(start.world + 100);
    await expect(canvas).toHaveAttribute('data-finish-reached', 'false');
    await page.screenshot({ path: `artifacts/usability/${width}/mascot-running.png` });
    await page.locator('.track a[href="#contact"]').click();
    await expect(canvas).toHaveAttribute('data-finish-reached', 'true');
    await expect(page.locator('#course-percent')).toHaveText('100%');
    const contactBounds = await page.locator('#contact .inner').boundingBox();
    expect(contactBounds.x + contactBounds.width).toBeLessThanOrEqual(width * (width <= 800 ? 0.64 : 0.51) - 8);
    expect(await page.locator('#contact').evaluate(section => [...section.querySelectorAll('.contact-card')].every(card => card.scrollWidth <= card.clientWidth))).toBe(true);
    await page.screenshot({ path: `artifacts/usability/${width}/mascot-finish-link-${language}.png` });
    await expect.poll(() => canvas.evaluate(element => Math.abs(Number(element.dataset.runnerWorld) - Number(element.dataset.finishLine)))).toBeLessThan(1);
    await expect(page.locator('#course-percent')).toHaveText('100%');
    await page.screenshot({ path: `artifacts/usability/${width}/mascot-finish.png` });
    await writeFile(`artifacts/usability/${width}/track-finish.png`, Buffer.from(await canvas.evaluate(element => element.toDataURL('image/png').split(',')[1]), 'base64'));
    const finish = await canvas.evaluate(element => ({ horizontal: Number(element.dataset.runnerX), vertical: Number(element.dataset.runnerY) }));
    expect(finish.horizontal).toBeGreaterThan(0);
    expect(finish.horizontal).toBeLessThan(width);
    expect(finish.vertical).toBeGreaterThan(100);
    expect(finish.vertical).toBeLessThan(850);
    await page.evaluate(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' }));
    await expect(canvas).toHaveAttribute('data-finish-reached', 'true');
    await expect(page.locator('#course-percent')).toHaveText('100%');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await expect(canvas).toHaveAttribute('data-runner-visible', 'true');
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    await expect.poll(() => canvas.evaluate(element => Math.abs(Number(element.dataset.runnerWorld) - Number(element.dataset.startLine)))).toBeLessThan(1);
    const reducedStart = await canvas.evaluate(element => Number(element.dataset.runnerWorld));
    await page.evaluate(() => window.scrollTo({ top: 700, behavior: 'instant' }));
    await expect.poll(() => canvas.evaluate(element => Number(element.dataset.runnerWorld))).toBeGreaterThan(reducedStart + 100);
    await page.screenshot({ path: `artifacts/usability/${width}/track-reduced-motion.png` });
    await page.emulateMedia({ reducedMotion: 'no-preference' });
  }
  expect(errors).toEqual([]);
});

test('Tamil language switch translates rules and checkout without changing participant input', async ({ page }) => {
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: false, test_only: true, amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR' } }));
  await page.goto('/');
  await page.locator('[name="test-name"]').fill('Rules');
  await page.locator('[name="test-tshirt_name"]').fill('  Distance  ');
  await page.locator('#language-toggle').click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'ta');
  await expect(page.locator('#registration-rules h2')).toHaveText('விதிமுறைகள் மற்றும் நெறிமுறைகள்');
  await expect(page.getByLabel('பிறந்த தேதி', { exact: true })).toBeVisible();
  await expect(page.locator('#test-payment-status')).toHaveText('Razorpay சோதனைக் கட்டண வசதி இன்னும் அமைக்கப்படவில்லை.');
  await page.locator('#route').scrollIntoViewIfNeeded();
  await expect(page.locator('#route-map')).toHaveAttribute('data-route', '3k');
  await expect(page.locator('#route-title')).toHaveText('3K: 3.4 கி.மீ. சுற்றுப்பாதை');
  await expect(page.locator('#route-gpx, #route-geojson')).toHaveCount(0);
  await expect(page.locator('#printing-name-preview')).toHaveText('  Distance  ', { useInnerText: false });
  await page.locator('#language-toggle').click();
  await expect(page.locator('#registration-rules h2')).toHaveText('Rules & Regulations');
  await expect(page.locator('[name="test-name"]')).toHaveValue('Rules');
  await expect(page.locator('[name="test-tshirt_name"]')).toHaveValue('  Distance  ');
  await expect(page.locator('#route-title')).toHaveText('3K: 3.4 km loop');
});

async function checkTamilPages(page) {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await page.locator('#language-toggle').click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'ta');
  const missingPages = [];
  for (const path of ['/', '/about', '/contact', '/terms', '/privacy', '/refund', '/pricing', '/volunteer']) {
    await page.goto(path, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('html')).toHaveAttribute('lang', 'ta');
    if (path === '/') {
      await page.locator('#route').scrollIntoViewIfNeeded();
      await expect(page.locator('#route-map')).toHaveAttribute('data-route', '3k');
      await expect(page.locator('#route-points')).toContainText('குடிநீர் நிலையம்');
    }
    const untranslated = await page.evaluate(() => {
      const ignored = /^(English|Razorpay|WhatsApp|Instagram|OpenStreetMap|Leaflet|@?ak_aura26|[1-7]K|AK 260000|runner@example\.com)$/;
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      const missing = new Set();
      while (walker.nextNode()) {
        const node = walker.currentNode;
        if (node.parentElement.closest('script,style,noscript,textarea,#language-toggle,.leaflet-control-attribution,[data-i18n-skip],.printing-name,#demo-history strong')) continue;
        const text = node.textContent.trim();
        if (/[a-z]/i.test(text) && !/[\u0b80-\u0bff]/.test(text) && !ignored.test(text) && !/^\d+\s*\/\s*\dK$/.test(text)) missing.add(text);
      }
      return [...missing];
    });
    if (untranslated.length) missingPages.push({ path, untranslated });
  }
  expect(missingPages).toEqual([]);
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', 'ta');
  await page.locator('#language-toggle').click();
  await page.goto('/privacy');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.locator('#legal')).toContainText('Participant data');
}

test('Tamil persists across public pages with no untranslated site text', async ({ page }) => {
  await checkTamilPages(page);
});

test('Live public pages preserve full Tamil localization', async ({ page }) => {
  test.setTimeout(90000);
  await useLivePages(page);
  await checkTamilPages(page);
});

test('Live checkout separates test history and confirms only from server state', async ({ page }) => {
  await useLivePages(page);
  const identifier = '00000000-0000-4000-8000-000000000009';
  let submitted;
  let state = 'PENDING';
  let oldTestRequested = false;
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: true, test_only: false, mode: 'live', amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR' } }));
  await page.route('**/api/registrations/old-test', route => { oldTestRequested = true; return route.fulfill({ status: 404, json: { detail: 'Registration not found.' } }); });
  await page.route('**/api/registrations', route => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { id: identifier, test_only: false, registration_number: null, status: 'PENDING', checkout: { order_id: 'order_live_fixture', amount: 25000 } } });
  });
  await page.route(`**/api/registrations/${identifier}`, route => route.fulfill({ json: { id: identifier, test_only: false, registration_number: state === 'PENDING' ? null : 'AK 260001', status: state, bib: state === 'CONFIRMED' ? 'AK 260001' : null, pdf_ready: state === 'CONFIRMED', email_status: 'disabled' } }));
  await page.addInitScript(() => {
    localStorage.setItem('test-registration-id', 'old-test');
    localStorage.setItem('event-language', 'ta');
    window.Razorpay = class {
      constructor(options) { this.options = options; window.checkoutLanguage = options.config.display.language; window.checkoutDisplay = options.config.display; }
      on() {}
      open() { this.options.handler({}); }
    };
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#registration')).toBeHidden();
  await expect(page.locator('#test-pay')).toHaveText('பதிவுக் கட்டணத்தைச் செலுத்தவும்');
  await page.locator('[name="test-name"]').fill('Rules');
  await page.locator('[name="test-email"]').fill('runner@example.com');
  await fillParticipantRules(page);
  await page.locator('[name="test-tshirt_name"]').fill('  தமிழ் Runner  ');
  await page.locator('[name="test-phone"]').fill('9000090000');
  await page.locator('[name="test-shirt"]').selectOption('36');
  for (const [field, value] of Object.entries({ area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109' })) await page.locator(`[name="test-${field}"]`).fill(value);
  await page.locator('#terms-open').click();
  await page.locator('#test-registration').evaluate(form => form.requestSubmit());
  await expect(page.locator('#registration-terms')).not.toBeVisible();
  await expect(page.locator('#test-payment-status')).toContainText('நிலுவையில் உள்ளது');
  await expect(page.locator('#test-confirmation')).toBeHidden();
  await expect(page.locator('#test-registration-number')).toHaveText(`பதிவு குறிப்பு: ${identifier}`);
  await page.locator('#language-toggle').click();
  await expect(page.locator('#test-registration-number')).toHaveText(`Registration reference: ${identifier}`);
  await page.locator('#language-toggle').click();
  await page.setViewportSize({ width: 360, height: 900 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(submitted).toMatchObject({ test_only: false, name: 'Rules', tshirt_name: '  தமிழ் Runner  ', rules_acknowledged: true });
  expect(submitted).not.toHaveProperty('amount_paise');
  expect(oldTestRequested).toBe(false);
  expect(await page.evaluate(() => window.checkoutLanguage)).toBe('tam');
  expect(await page.evaluate(() => window.checkoutDisplay)).toMatchObject({
    blocks: { preferred_apps: {
      name: 'PhonePe / Google Pay / CRED',
      instruments: [
        { method: 'upi', flows: ['intent'], apps: ['phonepe', 'google_pay', 'cred'] }
      ]
    } },
    sequence: ['block.preferred_apps', 'upi'],
    preferences: { show_default_blocks: true }
  });
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#test-registration-number')).toHaveText(`பதிவு குறிப்பு: ${identifier}`);
  state = 'CONFIRMED';
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-bib-number')).toHaveText('AK 260001');
  await expect(page.locator('#test-registration-number')).toHaveText('பதிவு எண்: AK 260001');
  await expect(page.locator('#test-confirmation')).not.toContainText('TEST');
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await mkdir(`artifacts/live/${width}`, { recursive: true });
    await page.locator('#test-registration').screenshot({ path: `artifacts/live/${width}/registration-ta.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.locator('#language-toggle').click();
  await expect(page.locator('#test-payment-status')).toHaveText('CONFIRMED / PAYMENT');
  await expect(page.locator('#test-pay')).toHaveText('Pay registration fee');
  await expect(page.locator('#test-confirmation h3')).toHaveText('Payment successful. You are in!');
  await expect(page.locator('#success-shirt-number')).toHaveText('AK 260001');
  await expect(page.locator('#success-quote')).not.toBeEmpty();
  await expect(page.locator('#success-countdown .clock')).toHaveAttribute('data-start', '2026-12-27T06:00:00+05:30');
  state = 'REFUNDED';
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-confirmation')).toBeHidden();
  await expect(page.locator('#test-payment-status')).toHaveText('REFUNDED / PAYMENT');
  await expect(page.locator('#test-registration-number')).toHaveText('Registration number: AK 260001');
  await page.locator('#test-new').click();
  await expect(page.locator('#test-registration-number')).toBeHidden();
});

for (const reducedMotion of ['no-preference', 'reduce']) test(`Verified success quotes, countdown and celebration respect ${reducedMotion}`, async ({ page }) => {
  test.setTimeout(90000);
  await useLivePages(page);
  await page.emulateMedia({ reducedMotion });
  let state = 'CONFIRMED';
  let pdfReady = false;
  const errors = [];
  const writes = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (new URL(request.url()).pathname.startsWith('/api/registrations') && request.method() !== 'GET') writes.push(request.method());
  });
  await page.route('**/api/registrations/success-quote-*', route => route.fulfill({ json: {
    id: route.request().url().split('/').pop(), test_only: false, status: state,
    registration_number: 'AK 260139', bib: 'AK 260139', pdf_ready: pdfReady, email_status: 'disabled'
  } }));
  await page.addInitScript(() => {
    const index = Number(localStorage.getItem('success-test-index') || 0);
    localStorage.setItem('live-registration-id', `success-quote-${index}`);
    Math.random = () => (index + 0.5) / 10;
    window.confettiBursts = 0;
    new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node.nodeType === 1 && node.matches('.success-confetti')) window.confettiBursts++;
      }
    }).observe(document, { subtree: true, childList: true });
  });
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.locator('#test-confirmation')).toBeVisible();
  await expect(page.locator('#success-shirt-number')).toHaveText('AK 260139');
  await expect(page.locator('#test-bib-download')).toBeHidden();
  await expect.poll(() => page.evaluate(() => window.confettiBursts)).toBe(reducedMotion === 'reduce' ? 0 : 1);
  await expect(page.locator('.success-confetti')).toHaveCount(0);
  const firstQuote = await page.locator('#success-quote').innerText();
  pdfReady = true;
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-bib-download')).toBeVisible();
  await expect(page.locator('#success-quote')).toHaveText(firstQuote);
  expect(await page.evaluate(() => window.confettiBursts)).toBe(reducedMotion === 'reduce' ? 0 : 1);
  await page.reload({ waitUntil: 'domcontentloaded' });
  await expect(page.locator('#success-quote')).toHaveText(firstQuote);
  expect(await page.evaluate(() => window.confettiBursts)).toBe(0);
  for (const width of [320, 360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    for (const language of ['en', 'ta']) {
      if (await page.locator('html').getAttribute('lang') !== language) await page.locator('#language-toggle').click();
      await expect(page.locator('#success-heading')).toHaveText(language === 'en' ? 'Payment successful. You are in!' : 'கட்டணம் வெற்றிகரமாகச் செலுத்தப்பட்டது. உங்கள் இடம் உறுதி!');
      await expect(page.locator('#success-quote')).toHaveText(language === 'en' ? firstQuote : 'உங்கள் அடுத்த அடியே அடுத்த வெற்றி.');
      await expect(page.locator('#success-shirt-number')).toHaveText('AK 260139');
      expect(await page.locator('#success-countdown .clock strong').allTextContents()).toEqual(await page.locator('#start .clock strong').allTextContents());
      expect(await page.locator('#test-confirmation').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
      if (width >= 360) expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await mkdir(`artifacts/payment-success/${width}`, { recursive: true });
      await page.locator('#test-confirmation').screenshot({ path: `artifacts/payment-success/${width}/${language}-${reducedMotion}.png`, style: '.track, .skip { visibility: hidden; }' });
    }
  }
  await page.locator('#language-toggle').click();
  const quotes = new Set([firstQuote]);
  if (reducedMotion === 'no-preference') for (let index = 1; index < 10; index++) {
    await page.evaluate(value => localStorage.setItem('success-test-index', String(value)), index);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(page.locator('#success-quote')).not.toBeEmpty();
    const quote = await page.locator('#success-quote').innerText();
    quotes.add(quote);
    await page.locator('#language-toggle').click();
    await expect(page.locator('#success-quote')).toHaveText(/[\u0b80-\u0bff]/);
    await page.locator('#language-toggle').click();
    await expect(page.locator('#success-quote')).toHaveText(quote);
  }
  expect(quotes.size).toBe(reducedMotion === 'reduce' ? 1 : 10);
  for (const nextState of ['PENDING', 'FAILED', 'REFUNDED', 'PARTIALLY_REFUNDED']) {
    state = nextState;
    await page.locator('#test-refresh').click();
    await expect(page.locator('#test-confirmation')).toBeHidden();
  }
  await page.locator('#test-new').click();
  await expect(page.locator('#test-confirmation')).toBeHidden();
  expect(errors).toEqual([]);
  expect(writes).toEqual([]);
});

for (const mode of ['test', 'live']) for (const failure of ['gateway', 'network', 'validation']) test(`Checkout corrects details after ${failure} error in ${mode} mode without a second order`, async ({ page }) => {
  if (mode === 'live') await useLivePages(page);
  const identifier = '00000000-0000-4000-8000-000000000003';
  const submitted = [];
  let corrected;
  const order = { id: identifier, registration_number: failure === 'gateway' ? 'AK 260005' : null, status: 'PENDING', checkout: { order_id: 'order_correction_fixture', amount: 25000 } };
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: true, test_only: mode !== 'live', mode, amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR' } }));
  await page.route('**/api/registrations', route => {
    submitted.push(route.request().postDataJSON());
    if (submitted.length === 1 && failure === 'network') return route.abort('failed');
    if (submitted.length === 1 && failure === 'validation') return route.fulfill({ status: 422, json: { detail: 'Check the participant details and consent.' } });
    return submitted.length === 1 || failure === 'validation' ? route.fulfill({ status: 201, json: order }) : route.fulfill({ status: 409, json: { detail: {
      code: 'registration_details_changed', message: 'Request key already used with different details.', registration_id: identifier
    } } });
  });
  await page.route(`**/api/registrations/${identifier}`, route => {
    if (route.request().method() === 'PATCH') {
      corrected = route.request().postDataJSON();
      return route.fulfill({ json: { ...order, checkout: { ...order.checkout, prefill: { contact: corrected.phone } } } });
    }
    return route.fulfill({ json: order });
  });
  await page.addInitScript(failure => {
    window.checkoutAttempts = [];
    window.Razorpay = class {
      constructor(options) { this.options = options; }
      on() {}
      open() {
        window.checkoutAttempts.push(this.options);
        if (failure === 'gateway' && window.checkoutAttempts.length === 1) throw new Error('Correct the phone number.');
      }
    };
  }, failure);
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  for (const [field, value] of Object.entries({ name: 'Correction Test', email: 'runner@example.com', phone: '9000090000', area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109' })) await page.locator(`[name="test-${field}"]`).fill(value);
  await fillParticipantRules(page);
  await page.locator('[name="test-shirt"]').selectOption('36');
  await page.locator('#test-pay').click();
  await expect(page.locator('#test-payment-status')).toHaveText(failure === 'gateway' ? 'Correct the phone number.' : failure === 'network' ? 'The server could not be reached. Check your connection and retry.' : 'Check the participant details and consent.');
  await page.locator('[name="test-phone"]').fill('9000090001');
  await page.locator('#test-pay').click();
  await expect.poll(() => page.evaluate(() => window.checkoutAttempts.length)).toBe(failure === 'gateway' ? 2 : 1);
  expect(submitted).toHaveLength(2);
  expect(submitted[1].request_key).toBe(submitted[0].request_key);
  expect(submitted[1].test_only).toBe(mode !== 'live');
  expect(corrected).toEqual(failure === 'validation' ? undefined : submitted[1]);
  expect(await page.evaluate(() => window.checkoutAttempts.map(options => options.order_id))).toEqual(failure === 'gateway' ? ['order_correction_fixture', 'order_correction_fixture'] : ['order_correction_fixture']);
  if (failure !== 'validation') expect(await page.evaluate(() => window.checkoutAttempts.at(-1).prefill.contact)).toBe('+919000090001');
  await expect(page.locator('#test-registration-number')).toHaveText(failure === 'gateway' ? 'Registration number: AK 260005' : `Registration reference: ${identifier}`);
  await expect(page.locator('[name="test-tshirt_name"]')).toHaveValue('  Tamil Runner  ');
  await expect(page.locator('#test-payment-status')).not.toContainText('Request key already used');
  if (mode === 'live' && failure === 'gateway') {
    const warning = 'This registration already has a payment. Refresh its status and contact the organiser to correct details. Do not pay again.';
    await page.route(`**/api/registrations/${identifier}`, route => route.fulfill({ status: 409, json: { detail: warning } }));
    await page.locator('[name="test-phone"]').fill('9000090002');
    await page.locator('#test-pay').click();
    await expect(page.locator('#test-payment-status')).toHaveText(warning);
    expect(await page.evaluate(() => window.checkoutAttempts.length)).toBe(2);
    await expect(page.locator('#test-refresh')).toBeVisible();
    await page.locator('#language-toggle').click();
    await expect(page.locator('#test-payment-status')).toContainText('மீண்டும் கட்டணம் செலுத்த வேண்டாம்.');
  }
});

test('Tamil checkout translates validation and payment states without altering submitted data', async ({ page }) => {
  const identifier = '00000000-0000-4000-8000-000000000002';
  let submitted;
  let confirmed = false;
  let failed = false;
  let offline = false;
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: true, test_only: true, amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR' } }));
  await page.route('**/api/registrations', route => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { id: identifier, registration_number: 'AK 260002', status: 'PENDING', checkout: { order_id: 'order_tamil_fixture', amount: 30000 } } });
  });
  await page.route(`**/api/registrations/${identifier}`, route => offline ? route.abort('failed') : failed
    ? route.fulfill({ status: 404, json: { detail: 'Registration not found.' } })
    : route.fulfill({ json: { id: identifier, registration_number: 'AK 260002', status: confirmed ? 'CONFIRMED' : 'PENDING', bib: confirmed ? 'TEST-000002' : null, pdf_ready: confirmed, email_status: 'disabled' } }));
  await page.addInitScript(() => {
    localStorage.setItem('event-language', 'ta');
    window.Razorpay = class {
      constructor(options) { this.options = options; window.checkoutLanguage = options.config.display.language; }
      on() {}
      open() { this.options.handler({}); }
    };
  });
  await page.goto('/');
  await page.locator('[name="test-email"]').evaluate(field => field.checkValidity());
  expect(await page.locator('[name="test-email"]').evaluate(field => field.validationMessage)).toBe('இந்த விவரத்தை நிரப்பவும்.');
  await page.locator('[name="test-name"]').fill('Rules');
  await page.locator('[name="test-email"]').fill('runner@example.com');
  await fillParticipantRules(page);
  await page.locator('[name="test-tshirt_name"]').fill('  Privacy  ');
  await page.locator('[name="test-category"]').selectOption('7k');
  await page.locator('[name="test-date_of_birth"]').fill('2011-12-28');
  await page.locator('[name="test-date_of_birth"]').evaluate(field => field.checkValidity());
  expect(await page.locator('[name="test-date_of_birth"]').evaluate(field => field.validationMessage)).toContain('2011-12-27 அல்லது அதற்கு முந்தைய');
  await page.locator('[name="test-category"]').selectOption('3k');
  expect(await page.locator('[name="test-date_of_birth"]').evaluate(field => field.checkValidity())).toBe(true);
  await page.locator('[name="test-category"]').selectOption('7k');
  await page.locator('[name="test-date_of_birth"]').fill('2000-01-01');
  await page.locator('[name="test-phone"]').fill('9000090000');
  await page.locator('[name="test-shirt"]').selectOption('36');
  for (const [field, value] of Object.entries({ area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109' })) await page.locator(`[name="test-${field}"]`).fill(value);
  await page.locator('#test-pay').click();
  await expect(page.locator('#test-payment-status')).toContainText('நிலுவையில் உள்ளது');
  await expect(page.locator('#test-registration-number')).toHaveText('பதிவு எண்: AK 260002');
  expect(await page.evaluate(() => window.checkoutLanguage)).toBe('tam');
  expect(submitted).toMatchObject({ name: 'Rules', tshirt_name: '  Privacy  ', category: '7k', prize_division: 'girls', rules_acknowledged: true, guardian_consent: false });
  confirmed = true;
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-payment-status')).toContainText('உறுதிப்படுத்தப்பட்டது');
  await expect(page.locator('#test-email-state')).toContainText('முடக்கப்பட்டுள்ளது');
  await expect(page.locator('#test-bib-number')).toHaveText('TEST-000002');
  await page.locator('#language-toggle').click();
  await expect(page.locator('#test-payment-status')).toHaveText('CONFIRMED / TEST MODE');
  await expect(page.locator('[name="test-tshirt_name"]')).toHaveValue('  Privacy  ');
  await page.locator('#language-toggle').click();
  failed = true;
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-payment-status')).toHaveText('பதிவு கிடைக்கவில்லை.');
  offline = true;
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-payment-status')).toHaveText('சேவையகத்தைத் தொடர்புகொள்ள முடியவில்லை. இணைய இணைப்பைச் சரிபார்த்து மீண்டும் முயற்சிக்கவும்.');
});

test('Tamil simulator keeps participant names unchanged in the bib, history and receipt', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('event-language', 'ta'));
  await page.goto('/');
  await page.locator('#runner-name').fill('Distance');
  await page.locator('#runner-phone').fill('9000090000');
  await page.locator('#shirt-size').selectOption('36');
  await page.locator('#demo-consent').check();
  await page.locator('#demo-start').click();
  await expect(page.locator('#checkout-summary')).toHaveText('Distance / 3K / டி-சர்ட் அளவு: 36');
  await page.locator('[data-outcome="success"]').click();
  await expect(page.locator('#checkout-status')).toHaveText('கட்டண ஒத்திகை வெற்றி. பணம் வசூலிக்கப்படவில்லை.');
  await expect(page.locator('#bib-name')).toHaveText('Distance');
  await page.locator('#checkout-close').click();
  await expect(page.locator('#demo-history strong')).toHaveText('Distance');
  await page.locator('#language-toggle').click();
  await expect(page.locator('#demo-history')).toContainText('Demo payment successful');
  await expect(page.locator('#demo-history strong')).toHaveText('Distance');
  await page.locator('#demo-clear').click();
});

test('Tamil layouts fit mobile and desktop and translate both map routes', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('event-language', 'ta'));
  for (const width of [360, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    await mkdir(`artifacts/i18n/${width}`, { recursive: true });
    await page.locator('#start').screenshot({ path: `artifacts/i18n/${width}/hero-ta.png` });
    await page.locator('#route').scrollIntoViewIfNeeded();
    for (const category of ['3k', '7k']) {
      await page.locator(`input[name="route-distance"][value="${category}"]`).check();
      await expect(page.locator('#route-map')).toHaveAttribute('data-route', category);
      await expect(page.locator('#route-map .leaflet-overlay-pane path')).toHaveCount(2);
      await expect(page.locator('#route-points')).not.toContainText('Water station');
      await expect(page.locator('#route-points')).toContainText('குடிநீர் நிலையம்');
      await expect(page.locator('#route-profile figcaption')).toContainText('உயர விவரம்');
      await expect(page.locator('#route-map [title="ஓடும் திசை"]')).toBeVisible();
      await page.locator('#route').screenshot({ path: `artifacts/i18n/${width}/route-${category}-ta.png`, style: '.track { visibility: hidden; }' });
    }
    await page.locator('#test-checkout').scrollIntoViewIfNeeded();
    await page.screenshot({ path: `artifacts/i18n/${width}/checkout-ta.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    for (const selector of ['#registration-rules', '#prizes', '#test-registration', '#start .clock']) {
      expect(await page.locator(selector).evaluate(element => element.scrollWidth <= element.clientWidth), selector).toBe(true);
    }
    await page.goto('/privacy');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
});

test('race countdown ticks to the confirmed IST start and never becomes negative', async ({ page }) => {
  await useLivePages(page);
  await page.clock.install({ time: new Date('2026-12-27T00:29:55Z') });
  await page.clock.pauseAt(new Date('2026-12-27T00:29:58Z'));
  await page.goto('/');
  await expect(page.locator('.clock strong')).toHaveText(['00', '00', '00', '02', '00', '00', '00', '02']);
  await page.clock.runFor(1000);
  await expect(page.locator('.clock strong')).toHaveText(['00', '00', '00', '01', '00', '00', '00', '01']);
  await page.clock.runFor(3000);
  await expect(page.locator('.clock strong')).toHaveText(['00', '00', '00', '00', '00', '00', '00', '00']);
  await expect(page.locator('.clock-note')).toHaveText(['The race has started', 'The race has started']);
  await expect(page.locator('.success-countdown-label')).toHaveText('Race day is here. See you on the course!');
});

test('Production pages hide development content and keep the 6 AM course experience', async ({ page }) => {
  test.setTimeout(90000);
  await useLivePages(page);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  for (const width of [360, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    if (await page.locator('html').getAttribute('lang') === 'ta') await page.locator('#language-toggle').click();
    await expect(page.locator('.hero-meta')).toContainText('Start: 6:00 AM IST');
    await expect(page.locator('#start .clock')).toHaveAttribute('data-start', '2026-12-27T06:00:00+05:30');
    expect(await page.locator('script[type="application/ld+json"]').evaluate(element => JSON.parse(element.textContent).startDate)).toBe('2026-12-27T06:00:00+05:30');
    await expect(page.locator('a[href$="design.md"], a[href$="research.md"], #route-gpx, #route-geojson')).toHaveCount(0);
    expect(await page.locator('body').innerText()).not.toMatch(/Design specification|Research notes|Association profile pending|Pledge count: awaiting launch|event-copy fixture|7:00 AM/);
    await page.locator('#route').scrollIntoViewIfNeeded();
    for (const category of ['3k', '7k']) {
      await page.locator(`input[name="route-distance"][value="${category}"]`).check();
      await expect(page.locator('#route-map')).toHaveAttribute('data-route', category);
      await expect(page.locator('#route-map .leaflet-overlay-pane path')).toHaveCount(2);
      await expect(page.locator('#route-profile svg')).toBeVisible();
    }
    await page.locator('#language-toggle').click();
    await expect(page.locator('.hero-meta')).toContainText('காலை 6:00');
    await expect(page.locator('#rules')).toContainText('காலை 6:00');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await mkdir(`artifacts/public-cleanup/${width}`, { recursive: true });
    await page.locator('#start').screenshot({ path: `artifacts/public-cleanup/${width}/hero-ta.png` });
    await page.locator('footer').screenshot({ path: `artifacts/public-cleanup/${width}/footer-ta.png` });
  }
  expect(errors).toEqual([]);
});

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
  await page.locator('#runner-phone').fill('9000090000');
  await page.locator('#shirt-size').selectOption('28');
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
    await expect(page.locator('#bib-number')).toHaveText('AK 260000');
    expect(await page.locator('#bib-number').evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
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
    await expect(page.locator('#prizes table')).toHaveCount(2);
    await expect(page.locator('#prizes')).toContainText('INR 3,500');
    await expect(page.locator('#prizes')).toContainText('INR 7,000');
    await expect(page.locator('#rules')).toContainText('Sundaram Hospital');
    await expect(page.locator('#rules')).toContainText('Wednesday, 23 December 2026, from 1:00 PM to 7:00 PM IST');
    await expect(page.locator('#rules')).toContainText('without personalised name printing');
    for (const section of ['prizes', 'rules']) await page.locator(`#${section}`).screenshot({ path: `${directory}/${section}.png`, style: '.track { visibility: hidden; }' });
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
  let submitted;
  await page.route('**/api/payments/config', route => route.fulfill({ json: { enabled: true, test_only: true, amount_paise: 25000, amounts_paise: { '3k': 25000, '7k': 30000 }, currency: 'INR' } }));
  await page.route('**/api/registrations', route => {
    submitted = route.request().postDataJSON();
    return route.fulfill({ json: { id: identifier, registration_number: 'AK 260001', status: 'PENDING', checkout: { order_id: 'order_browser_fixture', name: 'Test organiser', amount: 30000 } } });
  });
  await page.route(`**/api/registrations/${identifier}`, route => route.fulfill({ json: { id: identifier, registration_number: 'AK 260001', status: confirmed ? 'CONFIRMED' : 'PENDING', bib: confirmed ? 'TEST-000001' : null, pdf_ready: confirmed, email_status: 'disabled' } }));
  await page.addInitScript(() => {
    window.Razorpay = class {
      constructor(options) { this.options = options; }
      on() {}
      open() { this.options.handler({}); }
    };
  });
  await page.goto('/');
  await page.locator('[name="test-name"]').fill('Demo Browser Runner');
  await expect(page.locator('#lane-options')).not.toContainText('To be announced');
  for (const [category, fee, age] of [['3k', 250, 0], ['7k', 300, 15]]) {
    const lane = page.locator(`.lane:has(input[value="${category}"])`);
    await expect(lane).toContainText(`Fee: INR ${fee}`);
    await expect(lane).toContainText('Slots: No overall limit');
    await expect(lane).toContainText(age === 0 ? 'All ages welcome / Competitive prizes: U-15 only' : `Minimum age: ${age}+ on race day`);
  }
  await expect(page.locator('#test-registration input[type="checkbox"][required]')).toHaveCount(1);
  const selfDeclaration = page.locator('[name="test-is_differently_abled"]');
  await expect(selfDeclaration).not.toBeChecked();
  await expect(selfDeclaration).not.toHaveAttribute('required');
  await selfDeclaration.check();
  await expect(page.locator('#registration-rules')).toContainText('Payment and no-refund policy');
  await expect(page.locator('#registration-rules')).toContainText('Sundaram Hospital');
  await page.locator('[name="test-email"]').fill('runner@example.com');
  await fillParticipantRules(page);
  for (const [field, value] of Object.entries({ area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109' })) await page.locator(`[name="test-${field}"]`).fill(value);
  await expect(page.locator('[name="test-shirt"] option')).toHaveCount(13);
  await expect(page.locator('#test-amount')).toContainText('250.00');
  await page.locator('[name="test-category"]').selectOption('7k');
  await expect(page.locator('#test-amount')).toContainText('300.00');
  await page.locator('[name="test-shirt"]').selectOption('50');
  await page.locator('[name="test-phone"]').fill('123');
  await page.locator('#test-pay').click();
  expect(submitted).toBeUndefined();
  await page.locator('[name="test-phone"]').fill('9000090000');
  await page.locator('#terms-open').click();
  await page.locator('[name="test-consent"]').uncheck();
  await page.locator('#terms-close').click();
  await page.locator('#test-pay').click();
  expect(submitted).toBeUndefined();
  await expect(page.locator('#registration-terms')).toBeVisible();
  await acceptParticipantTerms(page);
  await page.locator('[name="test-date_of_birth"]').fill('2011-12-28');
  await page.locator('#terms-open').click();
  await expect(page.locator('#registration-guardian-declaration')).toBeVisible();
  await page.locator('#terms-close').click();
  await page.locator('#test-pay').click();
  expect(submitted).toBeUndefined();
  await page.locator('[name="test-date_of_birth"]').fill('2000-01-01');
  await expect(page.locator('#registration-guardian-declaration')).toBeHidden();
  for (const width of [390, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    await mkdir(`artifacts/v2/${width}`, { recursive: true });
    await page.locator('#test-checkout').screenshot({ path: `artifacts/v2/${width}/payment-form.png`, style: '.track { visibility: hidden; }' });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  await page.locator('#test-pay').click();
  expect(submitted).toMatchObject({ phone: '+919000090000', category: '7k', shirt_size: '50', area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109' });
  expect(submitted).toMatchObject({ tshirt_name: '  Tamil Runner  ', date_of_birth: '2000-01-01', prize_division: 'girls', rules_acknowledged: true, no_refund_acknowledged: true, instagram_confirmed: true, whatsapp_confirmed: true, guardian_consent: false });
  expect(Object.keys(submitted).some(field => field.includes('aadhaar'))).toBe(false);
  await expect(page.locator('#test-registration-number')).toHaveText('Registration number: AK 260001');
  expect(submitted).not.toHaveProperty('amount_paise');
  expect(submitted.is_differently_abled).toBe(true);
  await expect(page.locator('#test-payment-status')).toContainText('PENDING');
  await expect(page.locator('#test-confirmation')).toBeHidden();
  confirmed = true;
  await page.locator('#test-refresh').click();
  await expect(page.locator('#test-confirmation')).toBeVisible();
  await expect(page.locator('#test-bib-download')).toHaveAttribute('href', `/api/registrations/${identifier}/bib.pdf`);
  await page.reload();
  await expect(page.locator('#test-bib-number')).toHaveText('TEST-000001');
  await page.locator('#test-new').click();
  await expect(page.locator('#test-amount')).toContainText('250.00');
  await expect(page.locator('[name="test-phone"]')).toHaveValue('');
  await expect(selfDeclaration).not.toBeChecked();
});

test('Razorpay sandbox checkout smoke', async ({ page }) => {
  test.skip(process.env.RAZORPAY_SMOKE !== '1', 'Requires configured local Razorpay test keys');
  test.setTimeout(180000);
  await page.goto('/');
  const config = await (await page.request.get('/api/payments/config')).json();
  expect(config.enabled).toBe(true);
  expect(config.test_only).toBe(true);
  expect(new URL(page.url()).origin).toBe('http://127.0.0.1:8787');
  await mkdir('artifacts/smoke', { recursive: true });
  const evidence = [];
  for (const [category, size, amount] of [['3k', '28', 25000], ['7k', '50', 30000]]) {
    await page.locator('#test-new').click();
    await page.locator('[name="test-name"]').fill(`Smoke Test ${category.toUpperCase()}`);
    await page.locator('[name="test-email"]').fill('runner@example.com');
    await fillParticipantRules(page);
    for (const [field, value] of Object.entries({ area_name: 'Kalpaganur', post: 'Kalpaganur', taluk: 'Attur', district: 'Salem', pincode: '636109' })) await page.locator(`[name="test-${field}"]`).fill(value);
    await page.locator('[name="test-phone"]').fill('9000090000');
    await page.locator('[name="test-category"]').selectOption(category);
    await page.locator('[name="test-shirt"]').selectOption(size);
    await acceptParticipantTerms(page);
    const pending = page.waitForResponse(response => response.url().endsWith('/api/registrations') && response.request().method() === 'POST');
    await page.locator('#test-pay').click();
    const response = await pending;
    expect(response.status()).toBe(201);
    const order = await response.json();
    expect(order.checkout.key).toMatch(/^rzp_test_/);
    expect(order.checkout.amount).toBe(amount);
    expect(order.checkout.prefill.contact).toBe('+919000090000');
    const checkout = page.locator('iframe').first().contentFrame();
    await expect(checkout.getByText('Netbanking', { exact: true })).toBeVisible({ timeout: 30000 });
    await page.screenshot({ path: `artifacts/smoke/razorpay-${category}.png`, fullPage: false });
    await checkout.getByText('Netbanking', { exact: true }).click();
    const bankOpened = page.waitForEvent('popup');
    await checkout.getByText('Bank of Baroda - Retail Banking', { exact: true }).first().click();
    const bank = await bankOpened;
    await expect(bank.getByRole('button', { name: 'Success', exact: true })).toBeVisible();
    expect(new URL(bank.url()).hostname).toBe('api.razorpay.com');
    await bank.getByRole('button', { name: 'Success', exact: true }).click();
    await expect(page.locator('iframe').first()).toBeHidden({ timeout: 20000 });
    await expect(page.locator('#test-payment-status')).toContainText('PENDING');
    await expect(page.locator('#test-confirmation')).toBeHidden();
    const python = process.env.SMOKE_PYTHON || (process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
    const replay = JSON.parse(execFileSync(python, ['scripts/smoke-local-webhook.py', order.id, order.checkout.order_id, String(amount)], { encoding: 'utf8', timeout: 75000 }));
    await page.locator('#test-refresh').click();
    await expect(page.locator('#test-confirmation')).toBeVisible();
    await expect(page.locator('#test-bib-download')).toBeVisible({ timeout: 20000 });
    const first = await (await page.request.get(`/api/registrations/${order.id}`)).json();
    expect(first.status).toBe('CONFIRMED');
    expect(first.bib).toMatch(/^TEST-/);
    expect(first.pdf_ready).toBe(true);
    expect(first.email_status).toBe('disabled');
    const pdf = await page.request.get(`/api/registrations/${order.id}/bib.pdf`);
    expect(pdf.status()).toBe(200);
    const bytes = await pdf.body();
    expect(bytes.subarray(0, 4).toString()).toBe('%PDF');
    await writeFile(`artifacts/smoke/${category}-test-bib.pdf`, bytes);
    await page.reload();
    await expect(page.locator('#test-bib-number')).toHaveText(first.bib);
    await page.locator('#test-confirmation').screenshot({ path: `artifacts/smoke/confirmed-${category}.png`, style: '.track { visibility: hidden; }' });
    evidence.push({ category, size, registration: order.id, order: order.checkout.order_id, bib: first.bib, ...replay });
  }
  await writeFile('artifacts/smoke/results.json', JSON.stringify(evidence, null, 2));
  console.log(JSON.stringify(evidence));
});