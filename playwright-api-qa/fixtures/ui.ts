import type { Page } from '@playwright/test';
import { test, expect, password, type User } from './api';

export async function uiSignIn(page: Page, user: User) {
  await page.getByLabel('Username').fill(user);
  await page.getByLabel('Password').fill(password(user));
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
}

/** Signs in through the page and returns the header its session uses. */
export async function uiSignInWithToken(page: Page, user: User) {
  const reply = page.waitForResponse('**/api/login');
  await uiSignIn(page, user);
  const { token } = await (await reply).json();
  return { Authorization: `Bearer ${token}` };
}

export async function ask(page: Page, question: string) {
  await page.getByLabel('Question').fill(question);
  await page.getByRole('button', { name: 'Ask' }).click();
}

export { test, expect };
