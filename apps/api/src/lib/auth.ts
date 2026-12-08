import { createHash, randomBytes } from 'node:crypto';
import type { FastifyReply, FastifyRequest } from 'fastify';
import fp from 'fastify-plugin';
import type { TokenScope } from '../db/schema.js';
import {
  extendSession,
  findActiveSession,
  insertSession,
} from '../modules/auth/repository.js';
import { findActiveToken, touchToken } from '../modules/tokens/repository.js';
import { AppError } from './errors.js';

export const SESSION_COOKIE = 'at_session';
export const SESSION_TTL_MS = 7 * 24 * 60 * 60 * 1000;
/** Sliding expiry is refreshed at most this often per session, to avoid a write per request. */
const EXTEND_INTERVAL_MS = 60 * 60 * 1000;
/** A personal access token's last-used time is written at most this often. */
const TOUCH_INTERVAL_MS = 60 * 60 * 1000;
/** Marks a bearer value as a personal access token rather than a session token. */
export const TOKEN_PREFIX = 'atp_';
const READ_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

/** How the current request authenticated. */
export type Credential =
  | { kind: 'session'; sessionId: string }
  | { kind: 'token'; tokenId: string; scope: TokenScope };

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  timezone: string;
  isDemo: boolean;
}

declare module 'fastify' {
  interface FastifyRequest {
    user: AuthUser | null;
    sessionId: string | null;
    credential: Credential | null;
  }
  interface FastifyContextConfig {
    /** Refuse personal access tokens on this route; only a signed-in session may call it. */
    sessionOnly?: boolean;
  }
  interface FastifyInstance {
    authenticate: (request: FastifyRequest) => Promise<void>;
  }
}

export function hashToken(token: string): string {
  return createHash('sha256').update(token).digest('hex');
}

/** Creates a session row and returns the opaque token; only its hash is stored. */
export async function startSession(
  request: FastifyRequest,
  reply: FastifyReply,
  userId: string,
): Promise<string> {
  const { db, config, now } = request.server.deps;
  const token = randomBytes(32).toString('base64url');
  const expiresAt = new Date(now().getTime() + SESSION_TTL_MS);
  await insertSession(db, { id: hashToken(token), userId, expiresAt });
  reply.setCookie(SESSION_COOKIE, token, {
    path: '/',
    httpOnly: true,
    sameSite: 'lax',
    secure: config.COOKIE_SECURE,
    maxAge: SESSION_TTL_MS / 1000,
  });
  return token;
}

export function clearSessionCookie(reply: FastifyReply): void {
  reply.clearCookie(SESSION_COOKIE, { path: '/' });
}

function readToken(request: FastifyRequest): string | null {
  const header = request.headers.authorization;
  if (header?.startsWith('Bearer ')) return header.slice('Bearer '.length).trim() || null;
  return request.cookies[SESSION_COOKIE] ?? null;
}

function toAuthUser(user: AuthUser): AuthUser {
  return {
    id: user.id,
    email: user.email,
    name: user.name,
    timezone: user.timezone,
    isDemo: user.isDemo,
  };
}

export const authPlugin = fp(async (app) => {
  app.decorateRequest('user', null);
  app.decorateRequest('sessionId', null);
  app.decorateRequest('credential', null);

  async function authenticateToken(request: FastifyRequest, token: string): Promise<boolean> {
    const { db, now } = app.deps;
    const current = now();
    const found = await findActiveToken(db, hashToken(token), current);
    if (!found) return false;

    const { token: pat, user } = found;
    if (request.routeOptions.config.sessionOnly) {
      throw new AppError(
        'session_required',
        'This action requires a signed-in session, not an access token',
      );
    }
    if (pat.scope === 'read' && !READ_METHODS.has(request.method)) {
      throw new AppError('insufficient_scope', 'This access token is read-only');
    }
    if (!pat.lastUsedAt || current.getTime() - pat.lastUsedAt.getTime() > TOUCH_INTERVAL_MS) {
      await touchToken(db, pat.id, current);
    }
    request.credential = { kind: 'token', tokenId: pat.id, scope: pat.scope };
    request.user = toAuthUser(user);
    request.log.info({ tokenId: pat.id }, 'authenticated with access token');
    return true;
  }

  async function authenticateSession(request: FastifyRequest, token: string): Promise<boolean> {
    const { db, now } = app.deps;
    const current = now();
    const id = hashToken(token);
    const found = await findActiveSession(db, id, current);
    if (!found) return false;

    const remaining = found.session.expiresAt.getTime() - current.getTime();
    if (SESSION_TTL_MS - remaining > EXTEND_INTERVAL_MS) {
      await extendSession(db, id, new Date(current.getTime() + SESSION_TTL_MS));
    }
    request.sessionId = id;
    request.credential = { kind: 'session', sessionId: id };
    request.user = toAuthUser(found.user);
    return true;
  }

  app.decorate('authenticate', async (request: FastifyRequest) => {
    const token = readToken(request);
    if (!token) throw new AppError('unauthorized', 'Sign in required');

    // A session token is random base64url, so it starts with the PAT prefix only by rare chance;
    // fall back to a session lookup so such a session still works.
    if (token.startsWith(TOKEN_PREFIX) && (await authenticateToken(request, token))) return;
    if (await authenticateSession(request, token)) return;
    throw new AppError('unauthorized', 'Session or access token is invalid, expired or revoked');
  });
});

/** Returns the authenticated user; use only in routes protected by `app.authenticate`. */
export function currentUser(request: FastifyRequest): AuthUser {
  if (!request.user) throw new AppError('unauthorized', 'Sign in required');
  return request.user;
}
