import { randomBytes } from 'node:crypto';
import type { Db } from '../../db/client.js';
import type { PersonalAccessTokenRow, TokenScope } from '../../db/schema.js';
import { hashToken, TOKEN_PREFIX } from '../../lib/auth.js';
import { AppError, notFound } from '../../lib/errors.js';
import * as repo from './repository.js';

/** Characters shown to the user to tell tokens apart (`atp_` + 8). */
export const DISPLAY_PREFIX_LENGTH = 12;
export const MAX_ACTIVE_TOKENS = 10;
export const TOKEN_LIFETIMES_DAYS = [30, 90, 365] as const;
export type TokenLifetimeDays = (typeof TOKEN_LIFETIMES_DAYS)[number];

const DAY_MS = 24 * 60 * 60 * 1000;

export interface TokenDto {
  id: string;
  name: string;
  prefix: string;
  scope: TokenScope;
  createdAt: string;
  lastUsedAt: string | null;
  expiresAt: string;
}

export function toTokenDto(row: PersonalAccessTokenRow): TokenDto {
  return {
    id: row.id,
    name: row.name,
    prefix: row.prefix,
    scope: row.scope,
    createdAt: row.createdAt.toISOString(),
    lastUsedAt: row.lastUsedAt?.toISOString() ?? null,
    expiresAt: row.expiresAt.toISOString(),
  };
}

export function generateToken(): string {
  return TOKEN_PREFIX + randomBytes(32).toString('base64url');
}

export async function createToken(
  db: Db,
  userId: string,
  input: { name: string; scope: TokenScope; expiresInDays: TokenLifetimeDays },
  now: Date,
): Promise<{ token: string; row: PersonalAccessTokenRow }> {
  const token = generateToken();
  const row = await repo.insertTokenWithinLimit(
    db,
    {
      userId,
      name: input.name,
      prefix: token.slice(0, DISPLAY_PREFIX_LENGTH),
      tokenHash: hashToken(token),
      scope: input.scope,
      createdAt: now,
      expiresAt: new Date(now.getTime() + input.expiresInDays * DAY_MS),
    },
    MAX_ACTIVE_TOKENS,
  );
  if (!row) {
    throw new AppError(
      'token_limit_reached',
      `You can have at most ${MAX_ACTIVE_TOKENS} active access tokens; revoke one first`,
    );
  }
  return { token, row };
}

export async function listTokens(db: Db, userId: string): Promise<TokenDto[]> {
  return (await repo.listTokens(db, userId)).map(toTokenDto);
}

export async function revokeToken(db: Db, userId: string, id: string, now: Date): Promise<void> {
  if (!(await repo.revokeToken(db, userId, id, now))) throw notFound('Access token');
}
