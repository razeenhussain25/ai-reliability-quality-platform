import { test as base, expect, type APIRequestContext } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { caseId } from './case-id';

export type User = 'acme_user' | 'globex_user';

export function password(user: User): string {
  return process.env[user === 'acme_user' ? 'DEMO_PASSWORD_ACME' : 'DEMO_PASSWORD_GLOBEX']!;
}

export async function signIn(request: APIRequestContext, user: User) {
  const response = await request.post('/api/login', {
    data: { username: user, password: password(user) },
  });
  expect(response.status()).toBe(200);
  const { token } = await response.json();
  return { Authorization: `Bearer ${token}` };
}

type Headers = { Authorization: string };

export const test = base.extend<{ acme: Headers; globex: Headers }>({
  // Ties every request this test sends to the run and the test case.
  extraHTTPHeaders: async ({}, use, testInfo) => {
    await use({
      'X-Execution-Id': process.env.QA_EXECUTION_ID!,
      'X-Test-Case-Id': caseId(testInfo.title),
      traceparent: `00-${randomBytes(16).toString('hex')}-${randomBytes(8).toString('hex')}-01`,
    });
  },
  acme: async ({ request }, use) => use(await signIn(request, 'acme_user')),
  globex: async ({ request }, use) => use(await signIn(request, 'globex_user')),
});

export { expect };
