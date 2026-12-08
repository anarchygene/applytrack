import { sql } from 'drizzle-orm';
import { describe, expect, it } from 'vitest';
import { call, createToken, registerUser, useTestApp } from '../helpers/app.js';

const DAY_MS = 24 * 60 * 60 * 1000;

/** US1 / FR-001–FR-004, FR-009, FR-010: personal access token lifecycle. */
describe('personal access tokens', () => {
  const ctx = useTestApp({ now: new Date('2026-12-01T00:00:00Z') });

  it('shows the full token once and only metadata afterwards', async () => {
    const user = await registerUser(ctx.app);
    const created = await call(ctx.app, user, 'POST', '/v1/tokens', {
      name: '  Claude Desktop on laptop  ',
      scope: 'read',
    });
    expect(created.status).toBe(201);
    const { token, ...meta } = created.body;
    expect(token).toMatch(/^atp_[\w-]{43}$/);
    expect(meta).toEqual({
      id: expect.any(String),
      name: 'Claude Desktop on laptop',
      prefix: token.slice(0, 12),
      scope: 'read',
      createdAt: '2026-12-01T00:00:00.000Z',
      lastUsedAt: null,
      expiresAt: new Date(ctx.clock.now.getTime() + 90 * DAY_MS).toISOString(),
    });

    const list = await call(ctx.app, user, 'GET', '/v1/tokens');
    expect(list.status).toBe(200);
    expect(list.body.items).toEqual([meta]);
    expect(JSON.stringify(list.body)).not.toContain(token);

    // Only the hash is stored.
    const rows = await ctx.database.db.execute<{ token_hash: string }>(
      sql`SELECT token_hash FROM personal_access_tokens`,
    );
    expect(rows.rows[0]?.token_hash).toMatch(/^[0-9a-f]{64}$/);
    expect(JSON.stringify(rows.rows)).not.toContain(token);
  });

  it('accepts 30, 90 and 365 day lifetimes and validates input', async () => {
    const user = await registerUser(ctx.app);
    for (const days of [30, 365]) {
      const res = await call(ctx.app, user, 'POST', '/v1/tokens', {
        name: `${days}d`,
        scope: 'write',
        expiresInDays: days,
      });
      expect(res.status).toBe(201);
      expect(new Date(res.body.expiresAt).getTime() - ctx.clock.now.getTime()).toBe(days * DAY_MS);
    }

    const invalid: unknown[] = [
      { name: 'x', scope: 'read', expiresInDays: 7 },
      { name: 'x', scope: 'read', expiresInDays: 0 },
      { name: 'x', scope: 'admin' },
      { name: '   ', scope: 'read' },
      { name: 'x'.repeat(101), scope: 'read' },
      { scope: 'read' },
      { name: 'x', scope: 'read', extra: true },
    ];
    for (const body of invalid) {
      const res = await call(ctx.app, user, 'POST', '/v1/tokens', body);
      expect(res.status, JSON.stringify(body)).toBe(400);
      expect(res.body.code).toBe('validation_failed');
    }
  });

  it('allows duplicate names; the prefix tells them apart', async () => {
    const user = await registerUser(ctx.app);
    const a = await createToken(ctx.app, user, { name: 'Laptop' });
    const b = await createToken(ctx.app, user, { name: 'Laptop' });
    expect(a.prefix).not.toBe(b.prefix);
    const list = await call(ctx.app, user, 'GET', '/v1/tokens');
    expect(list.body.items).toHaveLength(2);
  });

  it('limits a user to 10 active tokens; revoked and expired tokens do not count', async () => {
    const user = await registerUser(ctx.app);
    const tokens = [];
    for (let i = 0; i < 10; i += 1)
      tokens.push(await createToken(ctx.app, user, { name: `t${i}` }));

    const eleventh = await call(ctx.app, user, 'POST', '/v1/tokens', {
      name: 't10',
      scope: 'read',
    });
    expect(eleventh.status).toBe(409);
    expect(eleventh.body.code).toBe('token_limit_reached');

    // Another user is unaffected.
    const other = await registerUser(ctx.app);
    expect(
      (await call(ctx.app, other, 'POST', '/v1/tokens', { name: 'x', scope: 'read' })).status,
    ).toBe(201);

    expect((await call(ctx.app, user, 'DELETE', `/v1/tokens/${tokens[0]!.tokenId}`)).status).toBe(
      204,
    );
    expect(
      (await call(ctx.app, user, 'POST', '/v1/tokens', { name: 't10', scope: 'read' })).status,
    ).toBe(201);

    // Once the 90-day tokens expire, they no longer count against the limit. The 7-day session
    // has expired too, so sign in again.
    ctx.clock.now = new Date(ctx.clock.now.getTime() + 91 * DAY_MS);
    const login = await call(ctx.app, null, 'POST', '/v1/auth/login', {
      email: user.email,
      password: 'correct horse battery',
    });
    const fresh = { ...user, headers: { authorization: `Bearer ${login.body.token}` } };
    expect(
      (await call(ctx.app, fresh, 'POST', '/v1/tokens', { name: 'new', scope: 'read' })).status,
    ).toBe(201);
    // Expired tokens stay listed (so the user can see they expired) until revoked.
    expect((await call(ctx.app, fresh, 'GET', '/v1/tokens')).body.items).toHaveLength(11);
  });

  it('revokes immediately, idempotently, and only the owner can revoke', async () => {
    const alice = await registerUser(ctx.app);
    const bob = await registerUser(ctx.app);
    const token = await createToken(ctx.app, alice);
    expect((await call(ctx.app, token, 'GET', '/v1/applications')).status).toBe(200);

    const bobRevoke = await call(ctx.app, bob, 'DELETE', `/v1/tokens/${token.tokenId}`);
    expect(bobRevoke.status).toBe(404);
    expect(bobRevoke.body.code).toBe('not_found');
    expect((await call(ctx.app, token, 'GET', '/v1/applications')).status).toBe(200);

    expect((await call(ctx.app, alice, 'DELETE', `/v1/tokens/${token.tokenId}`)).status).toBe(204);
    expect((await call(ctx.app, alice, 'DELETE', `/v1/tokens/${token.tokenId}`)).status).toBe(204);
    expect((await call(ctx.app, alice, 'GET', '/v1/tokens')).body.items).toEqual([]);

    const after = await call(ctx.app, token, 'GET', '/v1/applications');
    expect(after.status).toBe(401);
    expect(after.body.code).toBe('unauthorized');

    const unknown = await call(
      ctx.app,
      alice,
      'DELETE',
      '/v1/tokens/00000000-0000-4000-8000-000000000000',
    );
    expect(unknown.status).toBe(404);
  });

  it('invalidates every token when the account is deleted', async () => {
    const user = await registerUser(ctx.app);
    const read = await createToken(ctx.app, user, { scope: 'read' });
    const write = await createToken(ctx.app, user, { scope: 'write' });
    expect((await call(ctx.app, user, 'DELETE', '/v1/me')).status).toBe(204);
    for (const token of [read, write]) {
      expect((await call(ctx.app, token, 'GET', '/v1/applications')).status).toBe(401);
    }
    const left = await ctx.database.db.execute(
      sql`SELECT count(*)::int AS n FROM personal_access_tokens`,
    );
    expect(left.rows[0]).toEqual({ n: 0 });
  });
});

describe('personal access token creation rate limit', () => {
  const ctx = useTestApp({ rateLimit: true });

  it('limits token creation like other auth actions (FR-009)', async () => {
    const user = await registerUser(ctx.app);
    const statuses: number[] = [];
    for (let i = 0; i < 11; i += 1) {
      statuses.push(
        (await call(ctx.app, user, 'POST', '/v1/tokens', { name: `t${i}`, scope: 'read' })).status,
      );
    }
    expect(statuses.slice(0, 10).every((s) => s === 201 || s === 409)).toBe(true);
    expect(statuses[10]).toBe(429);
  });
});
