import { test, expect, uiSignIn, uiSignInWithToken, ask } from '../../fixtures/ui';

test.beforeEach(async ({ page }) => { await page.goto('/'); });

test('UI-ERR-001 an ended session returns to sign-in', async ({ page, request }) => {
  const headers = await uiSignInWithToken(page, 'acme_user');
  expect((await request.post('/api/logout', { headers })).status()).toBe(204);
  await ask(page, 'Refunds?');
  await expect(page.getByRole('alert')).toHaveText('Your session ended. Sign in again.');
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
});

// Failures the demo server cannot produce on demand are simulated in the browser.
for (const [title, status] of [
  ['UI-ERR-002 a server error shows a safe message', 500],
  ['UI-ERR-003 a rate limit shows a safe message', 429],
] as const) {
  test(title, async ({ page }) => {
    await uiSignIn(page, 'acme_user');
    await page.route('**/api/ask', (route) => route.fulfill({ status, json: { detail: 'internal-marker' } }));
    await ask(page, 'Refunds?');
    await expect(page.getByRole('alert')).toHaveText('Your question could not be processed.');
    await expect(page.locator('main')).not.toContainText('internal-marker');
    await expect(page.getByLabel('Question')).toBeVisible();
  });
}

test('UI-ERR-004 a network failure shows a message and the user can retry', async ({ page }) => {
  await uiSignIn(page, 'acme_user');
  await page.route('**/api/ask', (route) => route.abort(), { times: 1 });
  await ask(page, 'How do I reset my password?');
  await expect(page.getByRole('alert')).toHaveText('The service is unavailable. Try again.');
  await page.getByRole('button', { name: 'Ask' }).click();
  await expect(page.locator('#sources')).toHaveText('Source: KB-PASSWORD');
  await expect(page.getByRole('alert')).toBeEmpty();
});

test('UI-ERR-005 a late answer never reaches the next customer', async ({ page }) => {
  await uiSignIn(page, 'acme_user');
  let release!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  await page.route('**/api/ask', async (route) => {
    const response = await route.fetch();
    await gate;
    await route.fulfill({ response });
  }, { times: 1 });
  const sent = page.waitForRequest('**/api/ask');
  await ask(page, 'How fast is support for critical incidents?');
  await sent;
  await page.getByRole('button', { name: 'Sign out' }).click();
  await uiSignIn(page, 'globex_user');
  const late = page.waitForResponse('**/api/ask');
  release();
  await late;
  // The assertion is that nothing appears, and a discarded reply gives no signal to wait for,
  // so allow the page a short, fixed time to (wrongly) render it.
  await page.waitForTimeout(500);
  await expect(page.locator('#answer')).toBeEmpty();
  await expect(page.locator('#sources')).toBeEmpty();
});

test('UI-ERR-006 sign-out still clears the page when the server is unreachable', async ({ page }) => {
  await uiSignIn(page, 'acme_user');
  await page.route('**/api/logout', (route) => route.abort());
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await expect(page.getByLabel('Question')).toBeHidden();
});
