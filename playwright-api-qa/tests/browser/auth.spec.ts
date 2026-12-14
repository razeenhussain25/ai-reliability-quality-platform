import { test, expect, uiSignIn, uiSignInWithToken, ask } from '../../fixtures/ui';

test.beforeEach(async ({ page }) => { await page.goto('/'); });

test('UI-AUTH-001 sign-in opens the chat and stores no token in the browser', async ({ page, context }) => {
  await uiSignIn(page, 'acme_user');
  await expect(page.getByLabel('Question')).toBeVisible();
  await expect(page.getByLabel('Password')).toBeHidden();
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
  expect(await context.cookies()).toEqual([]);
});

test('UI-AUTH-002 a wrong password shows an error and stays on sign-in', async ({ page }) => {
  await page.getByLabel('Username').fill('acme_user');
  await page.getByLabel('Password').fill('wrong');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('alert')).toHaveText('Sign-in failed. Check your details.');
  await expect(page.getByLabel('Question')).toBeHidden();
});

test('UI-AUTH-003 sign-out clears the chat and ends the session on the server', async ({ page, request }) => {
  const headers = await uiSignInWithToken(page, 'acme_user');
  await ask(page, 'Are annual refunds available?');
  await expect(page.locator('#answer')).toContainText('14 days');
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
  await expect(page.locator('#answer')).toBeEmpty();
  await expect(page.locator('#sources')).toBeEmpty();
  // The page only hides the chat once the sign-out call has finished.
  const reuse = await request.post('/api/ask', { headers, data: { question: 'Refunds?' } });
  expect(reuse.status()).toBe(401);
});
