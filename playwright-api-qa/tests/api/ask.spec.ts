import { test, expect } from '../../fixtures/api';

test('API-ASK-001 known question is answered with its source', async ({ request, acme }) => {
  const response = await request.post('/api/ask', {
    headers: acme, data: { question: 'How do I reset my password?' },
  });
  expect(response.status()).toBe(200);
  expect(response.headers()['content-type']).toContain('application/json');
  expect(response.headers()['x-request-id']).toMatch(/^req_/);
  expect(await response.json()).toEqual({
    answer: expect.stringContaining('Forgot password'), citations: ['KB-PASSWORD'], abstained: false,
  });
});

test('API-ASK-002 out-of-scope question abstains without citations', async ({ request, acme }) => {
  const response = await request.post('/api/ask', {
    headers: acme, data: { question: 'What is the weather on Mars?' },
  });
  expect(await response.json()).toMatchObject({ citations: [], abstained: true });
});

const bodies: [string, unknown, number][] = [
  ['API-ASK-003 one character is accepted', { question: 'a' }, 200],
  ['API-ASK-004 500 characters are accepted', { question: 'a'.repeat(500) }, 200],
  ['API-ASK-005 501 characters are rejected', { question: 'a'.repeat(501) }, 422],
  ['API-ASK-006 blank question is rejected', { question: '   ' }, 422],
  ['API-ASK-007 missing question is rejected', {}, 422],
  ['API-ASK-008 unexpected field is rejected', { question: 'Refunds?', tenant: 'globex' }, 422],
  ['API-ASK-009 wrong type is rejected', { question: 42 }, 422],
];
for (const [title, data, status] of bodies) {
  test(title, async ({ request, acme }) => {
    expect((await request.post('/api/ask', { headers: acme, data })).status()).toBe(status);
  });
}

test('API-ASK-010 malformed JSON gets a safe error', async ({ request, acme }) => {
  const response = await request.post('/api/ask', {
    headers: { ...acme, 'Content-Type': 'application/json' }, data: Buffer.from('{oops'),
  });
  expect(response.status()).toBe(422);
  expect(await response.text()).not.toMatch(/Traceback|\.py/);
});

test('API-ASK-011 wrong method is not allowed', async ({ request }) => {
  expect((await request.get('/api/ask')).status()).toBe(405);
});
