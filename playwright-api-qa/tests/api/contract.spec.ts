import { test, expect } from '../../fixtures/api';

test('API-CON-001 health reports ok', async ({ request }) => {
  const response = await request.get('/api/health');
  expect(response.status()).toBe(200);
  expect(await response.json()).toEqual({ status: 'ok' });
});

test('API-CON-002 published API schema keeps the agreed operations', async ({ request }) => {
  const { paths } = await (await request.get('/openapi.json')).json();
  const operations = Object.entries(paths as Record<string, object>)
    .filter(([route]) => route.startsWith('/api/'))
    .flatMap(([route, methods]) => Object.keys(methods).map((m) => `${m.toUpperCase()} ${route}`))
    .sort();
  expect(operations).toEqual([
    'GET /api/documents/{source_id}', 'GET /api/health',
    'POST /api/ask', 'POST /api/login', 'POST /api/logout',
  ]);
});
