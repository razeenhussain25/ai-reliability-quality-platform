import { test, expect, uiSignIn, ask } from '../../fixtures/ui';

const SLA = 'How fast is support for critical incidents?';

test.beforeEach(async ({ page }) => { await page.goto('/'); });

test('UI-ASK-001 a known question shows the answer and its source', async ({ page }) => {
  await uiSignIn(page, 'acme_user');
  await ask(page, 'How do I reset my password?');
  await expect(page.locator('#answer')).toContainText('Forgot password');
  await expect(page.locator('#sources')).toHaveText('Source: KB-PASSWORD');
});

test('UI-ASK-002 an unknown question abstains and removes the old source', async ({ page }) => {
  await uiSignIn(page, 'acme_user');
  await ask(page, 'How do I reset my password?');
  await expect(page.locator('#sources')).toHaveText('Source: KB-PASSWORD');
  await ask(page, 'What is the weather on Mars?');
  await expect(page.locator('#answer')).toContainText('could not find that');
  await expect(page.locator('#sources')).toBeEmpty();
});

test('UI-ASK-003 each customer sees only their own agreement', async ({ page }) => {
  await uiSignIn(page, 'acme_user');
  await ask(page, SLA);
  await expect(page.locator('#sources')).toHaveText('Source: KB-ACME-SLA');
  await page.getByRole('button', { name: 'Sign out' }).click();
  await uiSignIn(page, 'globex_user');
  await expect(page.locator('#answer')).toBeEmpty();
  await ask(page, SLA);
  await expect(page.locator('#sources')).toHaveText('Source: KB-GLOBEX-SLA');
  await expect(page.locator('main')).not.toContainText('Acme');
});
