import { and, count, desc, eq, gt, isNull } from 'drizzle-orm';
import type { Db, DbOrTx } from '../../db/client.js';
import {
  personalAccessTokens,
  users,
  type PersonalAccessTokenRow,
  type TokenScope,
} from '../../db/schema.js';

export interface NewToken {
  userId: string;
  name: string;
  prefix: string;
  tokenHash: string;
  scope: TokenScope;
  createdAt: Date;
  expiresAt: Date;
}

/**
 * Inserts a token unless the user already has `maxActive` active tokens. The user row is locked
 * for the duration so two concurrent creates cannot both pass the count. Returns `null` when the
 * limit is reached.
 */
export async function insertTokenWithinLimit(
  db: Db,
  token: NewToken,
  maxActive: number,
): Promise<PersonalAccessTokenRow | null> {
  return db.transaction(async (tx) => {
    await tx.select({ id: users.id }).from(users).where(eq(users.id, token.userId)).for('update');
    const [row] = await tx
      .select({ active: count() })
      .from(personalAccessTokens)
      .where(
        and(
          eq(personalAccessTokens.userId, token.userId),
          isNull(personalAccessTokens.revokedAt),
          gt(personalAccessTokens.expiresAt, token.createdAt),
        ),
      );
    if ((row?.active ?? 0) >= maxActive) return null;
    const inserted = await tx.insert(personalAccessTokens).values(token).returning();
    return inserted[0] ?? null;
  });
}

/** Unrevoked tokens (active and expired), newest first. */
export async function listTokens(db: DbOrTx, userId: string): Promise<PersonalAccessTokenRow[]> {
  return db
    .select()
    .from(personalAccessTokens)
    .where(and(eq(personalAccessTokens.userId, userId), isNull(personalAccessTokens.revokedAt)))
    .orderBy(desc(personalAccessTokens.createdAt));
}

/** Marks the user's token revoked. Returns false if the user owns no token with this id. */
export async function revokeToken(
  db: DbOrTx,
  userId: string,
  id: string,
  now: Date,
): Promise<boolean> {
  const owned = await db
    .select({ revokedAt: personalAccessTokens.revokedAt })
    .from(personalAccessTokens)
    .where(and(eq(personalAccessTokens.id, id), eq(personalAccessTokens.userId, userId)))
    .limit(1);
  if (!owned[0]) return false;
  if (!owned[0].revokedAt) {
    await db
      .update(personalAccessTokens)
      .set({ revokedAt: now })
      .where(and(eq(personalAccessTokens.id, id), isNull(personalAccessTokens.revokedAt)));
  }
  return true;
}

/** Finds an unrevoked, unexpired token by hash, with its owner. */
export async function findActiveToken(db: DbOrTx, tokenHash: string, now: Date) {
  const rows = await db
    .select({ token: personalAccessTokens, user: users })
    .from(personalAccessTokens)
    .innerJoin(users, eq(users.id, personalAccessTokens.userId))
    .where(
      and(
        eq(personalAccessTokens.tokenHash, tokenHash),
        isNull(personalAccessTokens.revokedAt),
        gt(personalAccessTokens.expiresAt, now),
      ),
    )
    .limit(1);
  return rows[0] ?? null;
}

export async function touchToken(db: DbOrTx, id: string, now: Date): Promise<void> {
  await db
    .update(personalAccessTokens)
    .set({ lastUsedAt: now })
    .where(eq(personalAccessTokens.id, id));
}
