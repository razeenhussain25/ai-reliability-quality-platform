import { test, expect, password, signIn } from '../../fixtures/api';

test('API-AUTH-001 valid sign-in returns a token for the right customer', async ({ request }) => {
  for (const [username, tenant] of [['acme_user', 'acme'], ['globex_user', 'globex']] as const) {
    const response = await request.post('/api/login', { data: { username, password: password(username) } });
    expect(response.status()).toBe(200);
    expect(response.headers()['cache-control']).toBe('no-store');
    expect(await response.json()).toEqual({ token: expect.stringMatching(/^[\w-]{32,}$/), tenant });
  }
});

test('API-AUTH-002 wrong password and unknown user give the same answer', async ({ request }) => {
  const bodies = [];
  for (const username of ['acme_user', 'nobody']) {
    const response = await request.post('/api/login', { data: { username, password: 'wrong' } });
    expect(response.status()).toBe(401);
    bodies.push(await response.json());
  }
  expect(bodies[0]).toEqual(bodies[1]);
});

const badTokens: [string, Record<string, string>][] = [
  ['API-AUTH-003 missing token is refused', {}],
  ['API-AUTH-004 forged token is refused', { Authorization: 'Bearer forged' }],
  ['API-AUTH-005 other auth scheme is refused', { Authorization: 'Basic YTpi' }],
];
for (const [title, headers] of badTokens) {
  test(title, async ({ request }) => {
    const response = await request.post('/api/ask', { headers, data: { question: 'Refunds?' } });
    expect(response.status()).toBe(401);
    expect(response.headers()['www-authenticate']).toBe('Bearer');
  });
}

test('API-AUTH-006 sign-out ends the session', async ({ request }) => {
  const headers = await signIn(request, 'acme_user');
  expect((await request.post('/api/logout', { headers })).status()).toBe(204);
  expect((await request.post('/api/ask', { headers, data: { question: 'Refunds?' } })).status()).toBe(401);
});

test('API-AUTH-007 validation errors never echo the password', async ({ request }) => {
  const secret = 'z'.repeat(200);
  const response = await request.post('/api/login', { data: { username: 'acme_user', password: secret } });
  expect(response.status()).toBe(422);
  expect(await response.text()).not.toContain('zzzz');
});
