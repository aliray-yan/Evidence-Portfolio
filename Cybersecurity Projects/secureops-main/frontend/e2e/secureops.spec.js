import { expect, test } from '@playwright/test';

const apiUrl = process.env.SECUREOPS_API_URL || 'http://127.0.0.1:8000/api/v1';
const email = process.env.E2E_EMAIL || 'admin@secureops.local';
const password = process.env.E2E_PASSWORD;
const noPassword = 'Set E2E_PASSWORD to the password you chose for E2E_EMAIL';

test('EDR ingest configuration is reachable', async ({ request }) => {
  const response = await request.get(`${apiUrl}/ingest/edr/config`);
  expect(response.ok()).toBeTruthy();

  const body = await response.json();
  expect(body.header).toBe('X-SecureOps-Ingest-Key');
  expect(body.batch_endpoint).toContain('/api/v1/ingest/edr/alerts/batch');
});

test('analyst can sign in and open the alert queue', async ({ page, request }) => {
  test.skip(!password, noPassword);
  const login = await request.post(`${apiUrl}/auth/login`, { data: { email, password } });
  expect(login.ok()).toBeTruthy();
  const { access_token: token } = await login.json();
  const title = `E2E Browser Smoke Alert ${Date.now()}`;
  const created = await request.post(`${apiUrl}/alerts`, {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      title,
      description: 'Created by the Playwright browser smoke test.',
      severity: 'medium',
      source: 'EDR',
      source_ref: `e2e-${Date.now()}`,
      category: 'Browser Test',
      iocs: []
    }
  });
  expect(created.ok()).toBeTruthy();
  const alert = await created.json();

  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: /sign in/i }).click();

  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible();
  await page.getByRole('link', { name: 'Alerts' }).click();
  await expect(page.getByRole('heading', { name: 'Alerts' })).toBeVisible();
  await expect(page.getByText(title)).toBeVisible();

  await request.delete(`${apiUrl}/alerts/${alert.id}`, {
    headers: { Authorization: `Bearer ${token}` }
  });
});

test.describe('session refresh', () => {
  const stored = (page) => page.evaluate(() => JSON.parse(localStorage.getItem('secureops-session')));
  const expired = { access_token: 'expired', refresh_token: 'expired', user: { full_name: 'Test', role: 'viewer' } };
  const store = async (page, session) => {
    await page.goto('/login');
    await page.evaluate((value) => localStorage.setItem('secureops-session', JSON.stringify(value)), session);
  };
  // A real session whose 30-minute access token has run out. Sign-ins are limited to 5 a minute.
  const agedSession = async (request) => {
    const login = await request.post(`${apiUrl}/auth/login`, { data: { email, password } });
    expect(login.ok()).toBeTruthy();
    return { ...(await login.json()), access_token: 'expired' };
  };
  const dashboard = (page) => page.getByRole('heading', { name: 'Dashboard' });

  test('an expired access token is renewed once, without signing out', async ({ page, request }) => {
    test.skip(!password, noPassword);
    await store(page, await agedSession(request));
    const refreshes = [];
    page.on('request', (sent) => { if (sent.method() === 'POST' && sent.url().endsWith('/auth/refresh')) refreshes.push(sent); });
    await page.goto('/');
    await expect(dashboard(page)).toBeVisible();
    await expect.poll(async () => (await stored(page))?.access_token).not.toBe('expired');
    await page.waitForLoadState('networkidle');
    await expect(dashboard(page)).toBeVisible();
    expect(refreshes).toHaveLength(1);
  });

  test('two tabs can renew at the same time', async ({ page, context, request }) => {
    test.skip(!password, noPassword);
    await store(page, await agedSession(request));
    const second = await context.newPage();
    await Promise.all([page.goto('/'), second.goto('/')]);
    await expect.poll(async () => (await stored(page))?.access_token).not.toBe('expired');
    await Promise.all([page.waitForLoadState('networkidle'), second.waitForLoadState('networkidle')]);
    await expect(dashboard(page)).toBeVisible();
    await expect(dashboard(second)).toBeVisible();
  });

  test('an expired refresh token returns to sign-in', async ({ page }) => {
    await store(page, expired);
    await page.goto('/');
    await expect(page.getByRole('button', { name: /sign in/i })).toBeVisible();
    expect(await stored(page)).toBeNull();
  });

  test('a server error while renewing does not sign out', async ({ page }) => {
    await store(page, expired);
    await page.route('**/auth/refresh', (route) => route.fulfill({ status: 503, body: '{}' }));
    const failed = page.waitForResponse('**/auth/refresh');
    await page.goto('/');
    await failed;
    await expect(dashboard(page)).toBeVisible();
    expect(await stored(page)).not.toBeNull();
  });

  test('a request that is still refused after renewing signs out instead of looping', async ({ page }) => {
    let refreshes = 0;
    await page.route('**/api/v1/**', (route) => {
      if (!route.request().url().endsWith('/auth/refresh')) return route.fulfill({ status: 401, body: '{}' });
      refreshes += 1;
      return route.fulfill({ json: { ...expired, access_token: `new-${refreshes}`, refresh_token: `new-${refreshes}` } });
    });
    await store(page, expired);
    await page.goto('/');
    await expect(page.getByRole('button', { name: /sign in/i })).toBeVisible();
    expect(refreshes).toBeLessThan(4);
  });
});

test.describe('dashboard figures', () => {
  const signIn = async (page) => {
    await page.goto('/login');
    await page.evaluate(() => localStorage.setItem('secureops-session', JSON.stringify({
      access_token: 'test', refresh_token: 'test', user: { full_name: 'Test', role: 'viewer' }
    })));
  };
  const empty = {
    alerts: { total_24h: 0, total_7d: 0, severity_breakdown: {} },
    cases: { open: 0, closed: 0, sla_breached: 0 },
    mttr_minutes: null, mttc_hours: null, sla_compliance_rate: null, alert_to_case_conversion_rate: null
  };
  const risk = { false_positive_rate: null, edr_alert_share: null, critical_unassigned: 0 };

  test('an empty SIEM shows no invented figures', async ({ page }) => {
    await page.route('**/api/v1/**', (route) => {
      const url = route.request().url();
      if (url.endsWith('/dashboard/stats')) return route.fulfill({ json: empty });
      if (url.includes('/deep-analytics')) return route.fulfill({ json: { window_days: 30, risk_indicators: risk } });
      return route.fulfill({ json: [] });
    });
    await signIn(page);
    await page.goto('/');
    await expect(page.getByText('Not enough data')).toHaveCount(5);
    await expect(page.getByText(/^\d+(%|m|h)$/)).toHaveCount(0);
  });

  test('a failed request is shown as an error, not as zero or an empty list', async ({ page }) => {
    await page.route('**/api/v1/**', (route) => route.fulfill({ status: 500, body: '{}' }));
    await signIn(page);
    await page.goto('/');
    await expect(page.getByText('Could not load the dashboard figures')).toBeVisible();
    await expect(page.getByText('Could not load recent alerts')).toBeVisible();
    await expect(page.getByText('Open cases')).toHaveCount(0);
    await page.goto('/alerts');
    await expect(page.getByText('Could not load alerts')).toBeVisible();
    await page.goto('/cases');
    await expect(page.getByText('Could not load cases')).toBeVisible();
  });
});
