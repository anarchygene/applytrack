import { sql } from 'drizzle-orm';
import type { FastifyInstance } from 'fastify';
import { describe, expect, it } from 'vitest';
import { FakeTailoringProvider } from '../../src/modules/tailoring/provider.js';
import {
  call,
  createApplication,
  createToken,
  registerUser,
  useTestApp,
  type TestUser,
} from '../helpers/app.js';

const MINUTE_MS = 60 * 1000;
const DAY_MS = 24 * 60 * MINUTE_MS;

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
type Attempt = [Method, string, unknown?];

/** Seeds one application with a reminder and a resume; returns ids for building URLs. */
async function seed(app: FastifyInstance, user: TestUser) {
  await call(app, user, 'PUT', '/v1/me/resume', { text: 'Resume text' });
  const application = await createApplication(app, user, { jobDescription: 'Build APIs' });
  const reminder = (
    await call(app, user, 'POST', `/v1/applications/${application.id}/reminders`, {
      title: 'Follow up',
      dueOn: '2030-01-01',
    })
  ).body as { id: string };
  return { appId: application.id, reminderId: reminder.id };
}

/** SC-002 / FR-005–FR-008: what a personal access token may and may not do. */
describe('personal access token access control', () => {
  const ctx = useTestApp({
    tailoring: new FakeTailoringProvider(),
    now: new Date('2026-12-01T00:00:00Z'),
  });

  it('lets a read token call every read endpoint', async () => {
    const user = await registerUser(ctx.app);
    const { appId } = await seed(ctx.app, user);
    const token = await createToken(ctx.app, user, { scope: 'read' });

    const reads = [
      '/v1/me',
      '/v1/me/resume',
      '/v1/applications',
      `/v1/applications/${appId}`,
      `/v1/applications/${appId}/timeline`,
      '/v1/reminders',
      '/v1/stats',
      '/v1/ai/status',
      `/v1/applications/${appId}/tailorings`,
    ];
    for (const url of reads) {
      const res = await call(ctx.app, token, 'GET', url);
      expect(res.status, url).toBe(200);
    }
    expect((await call(ctx.app, token, 'GET', '/v1/applications')).body.total).toBe(1);
  });

  it('refuses every change from a read token as forbidden and changes nothing', async () => {
    const user = await registerUser(ctx.app);
    const { appId, reminderId } = await seed(ctx.app, user);
    const token = await createToken(ctx.app, user, { scope: 'read' });

    const writes: Attempt[] = [
      ['POST', '/v1/applications', { company: 'X', role: 'Y' }],
      ['PATCH', `/v1/applications/${appId}`, { notes: 'changed' }],
      ['POST', `/v1/applications/${appId}/stage`, { stage: 'applied' }],
      ['DELETE', `/v1/applications/${appId}`],
      ['POST', `/v1/applications/${appId}/reminders`, { title: 'x', dueOn: '2030-01-01' }],
      ['PATCH', `/v1/reminders/${reminderId}`, { completed: true }],
      ['DELETE', `/v1/reminders/${reminderId}`],
      ['PUT', '/v1/me/resume', { text: 'changed' }],
    ];
    for (const [method, url, payload] of writes) {
      const res = await call(ctx.app, token, method, url, payload);
      expect(res.status, `${method} ${url}`).toBe(403);
      expect(res.body.code, `${method} ${url}`).toBe('insufficient_scope');
    }

    const app = await call(ctx.app, user, 'GET', `/v1/applications/${appId}`);
    expect(app.status).toBe(200);
    expect(app.body.notes).toBeNull();
    expect(app.body.stage).toBe('wishlist');
    expect((await call(ctx.app, user, 'GET', '/v1/applications')).body.total).toBe(1);
    expect((await call(ctx.app, user, 'GET', '/v1/me/resume')).body.text).toBe('Resume text');
    const reminders = await call(ctx.app, user, 'GET', '/v1/reminders');
    expect(JSON.stringify(reminders.body)).toContain(reminderId);
  });

  it('lets a write token change data exactly as the dashboard would', async () => {
    const user = await registerUser(ctx.app);
    const { appId, reminderId } = await seed(ctx.app, user);
    const token = await createToken(ctx.app, user, { scope: 'write' });

    const moved = await call(ctx.app, token, 'POST', `/v1/applications/${appId}/stage`, {
      stage: 'applied',
      note: 'Moved by assistant',
    });
    expect(moved.status).toBe(200);
    expect(moved.body.stage).toBe('applied');
    const timeline = await call(ctx.app, user, 'GET', `/v1/applications/${appId}/timeline`);
    expect(JSON.stringify(timeline.body)).toContain('Moved by assistant');

    expect(
      (await call(ctx.app, token, 'PATCH', `/v1/applications/${appId}`, { notes: 'n' })).status,
    ).toBe(200);
    expect(
      (await call(ctx.app, token, 'PATCH', `/v1/reminders/${reminderId}`, { completed: true }))
        .status,
    ).toBe(200);
    expect((await call(ctx.app, token, 'PUT', '/v1/me/resume', { text: 'New' })).status).toBe(200);
    expect(
      (await call(ctx.app, token, 'POST', '/v1/applications', { company: 'A', role: 'B' })).status,
    ).toBe(201);
    expect((await call(ctx.app, token, 'DELETE', `/v1/applications/${appId}`)).status).toBe(204);
  });

  it('keeps token management, sign-out, account changes and AI tailoring session-only', async () => {
    const user = await registerUser(ctx.app);
    const { appId } = await seed(ctx.app, user);
    const read = await createToken(ctx.app, user, { scope: 'read' });
    const write = await createToken(ctx.app, user, { scope: 'write' });

    const sessionOnly: Attempt[] = [
      ['GET', '/v1/tokens'],
      ['POST', '/v1/tokens', { name: 'Escalate', scope: 'write' }],
      ['DELETE', `/v1/tokens/${read.tokenId}`],
      ['POST', '/v1/auth/logout'],
      ['PATCH', '/v1/me', { name: 'Changed' }],
      ['DELETE', '/v1/me'],
      ['POST', `/v1/applications/${appId}/tailorings`],
    ];
    for (const token of [read, write]) {
      for (const [method, url, payload] of sessionOnly) {
        const res = await call(ctx.app, token, method, url, payload);
        expect(res.status, `${method} ${url}`).toBe(403);
        expect(res.body.code, `${method} ${url}`).toBe('session_required');
      }
    }

    // Nothing changed: both tokens still work, the account and profile are intact, no new token.
    expect((await call(ctx.app, read, 'GET', '/v1/me')).body.name).not.toBe('Changed');
    expect((await call(ctx.app, user, 'GET', '/v1/tokens')).body.items).toHaveLength(2);
    expect((await call(ctx.app, user, 'GET', `/v1/applications/${appId}/tailorings`)).body).toEqual(
      [],
    );
  });

  it("treats another user's data as not found", async () => {
    const alice = await registerUser(ctx.app);
    const bob = await registerUser(ctx.app);
    const { appId, reminderId } = await seed(ctx.app, alice);
    const bobToken = await createToken(ctx.app, bob, { scope: 'write' });

    const attempts: Attempt[] = [
      ['GET', `/v1/applications/${appId}`],
      ['GET', `/v1/applications/${appId}/timeline`],
      ['PATCH', `/v1/applications/${appId}`, { notes: 'hacked' }],
      ['POST', `/v1/applications/${appId}/stage`, { stage: 'applied' }],
      ['DELETE', `/v1/applications/${appId}`],
      ['PATCH', `/v1/reminders/${reminderId}`, { completed: true }],
      ['DELETE', `/v1/reminders/${reminderId}`],
    ];
    for (const [method, url, payload] of attempts) {
      const res = await call(ctx.app, bobToken, method, url, payload);
      expect(res.status, `${method} ${url}`).toBe(404);
    }
    expect((await call(ctx.app, bobToken, 'GET', '/v1/applications')).body.total).toBe(0);
    expect((await call(ctx.app, bobToken, 'GET', '/v1/me/resume')).body.text).toBeNull();
  });

  it('rejects missing, malformed, unknown, revoked and expired tokens as unauthenticated', async () => {
    const user = await registerUser(ctx.app);
    const token = await createToken(ctx.app, user, { scope: 'read', expiresInDays: 30 });
    const revoked = await createToken(ctx.app, user, { scope: 'write' });
    await call(ctx.app, user, 'DELETE', `/v1/tokens/${revoked.tokenId}`);

    const headers = [
      {},
      { authorization: 'Bearer ' },
      { authorization: 'Bearer atp_' },
      { authorization: `Bearer ${token.token.slice(0, -1)}x` },
      { authorization: 'Bearer atp_notarealtokenatallnotarealtokenatallnotareal' },
      { authorization: `Basic ${token.token}` },
      revoked.headers,
    ];
    for (const h of headers) {
      const res = await ctx.app.inject({ method: 'GET', url: '/v1/applications', headers: h });
      expect(res.statusCode, JSON.stringify(h)).toBe(401);
      expect(res.json().code).toBe('unauthorized');
    }

    // Expiry is exact: valid one second before, rejected at the expiry instant.
    const expiresAt = ctx.clock.now.getTime() + 30 * DAY_MS;
    ctx.clock.now = new Date(expiresAt - 1000);
    expect((await call(ctx.app, token, 'GET', '/v1/applications')).status).toBe(200);
    ctx.clock.now = new Date(expiresAt);
    expect((await call(ctx.app, token, 'GET', '/v1/applications')).status).toBe(401);
  });

  it('records last use at most once per hour', async () => {
    const user = await registerUser(ctx.app);
    const token = await createToken(ctx.app, user);
    const lastUsed = async () => {
      const res = await ctx.database.db.execute<{ last_used_at: Date | null }>(
        sql`SELECT last_used_at FROM personal_access_tokens WHERE id = ${token.tokenId}`,
      );
      return res.rows[0]?.last_used_at ? new Date(res.rows[0].last_used_at).toISOString() : null;
    };
    const start = ctx.clock.now.getTime();

    expect(await lastUsed()).toBeNull();
    await call(ctx.app, token, 'GET', '/v1/stats');
    expect(await lastUsed()).toBe(new Date(start).toISOString());

    ctx.clock.now = new Date(start + 30 * MINUTE_MS);
    await call(ctx.app, token, 'GET', '/v1/stats');
    expect(await lastUsed()).toBe(new Date(start).toISOString());

    ctx.clock.now = new Date(start + 61 * MINUTE_MS);
    await call(ctx.app, token, 'GET', '/v1/stats');
    expect(await lastUsed()).toBe(new Date(start + 61 * MINUTE_MS).toISOString());
  });

  it('still accepts session tokens as bearer credentials', async () => {
    const user = await registerUser(ctx.app);
    expect((await call(ctx.app, user, 'GET', '/v1/tokens')).status).toBe(200);
    expect(
      (await call(ctx.app, user, 'POST', '/v1/applications', { company: 'A', role: 'B' })).status,
    ).toBe(201);
  });
});
