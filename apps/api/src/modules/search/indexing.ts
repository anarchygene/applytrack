import type { AppDeps } from '../../app.js';
import type { DbOrTx } from '../../db/client.js';
import { chunkText } from './chunker.js';
import * as repo from './repository.js';
import type { FieldTexts } from './repository.js';

const WINDOW_MS = 24 * 60 * 60 * 1000;
const EMBED_BATCH = 32;

/**
 * Rebuilds the stored passages for the given fields of one application. Call it inside the
 * transaction that changes the text, so keyword search is current the moment it commits.
 */
export async function rebuildChunks(
  db: DbOrTx,
  userId: string,
  applicationId: string,
  texts: FieldTexts,
): Promise<void> {
  const byField: Parameters<typeof repo.replaceChunks>[3] = {};
  for (const key of ['jobDescription', 'notes'] as const) {
    if (key in texts) byField[repo.FIELD_OF[key]] = chunkText(texts[key] ?? '');
  }
  await repo.replaceChunks(db, userId, applicationId, byField);
}

/** How many more embeddings this user may trigger in the rolling 24-hour window. */
export async function embeddingBudgetLeft(deps: AppDeps, userId: string): Promise<number> {
  const since = new Date(deps.now().getTime() - WINDOW_MS);
  const used = await repo.embeddingsUsedSince(deps.db, userId, since);
  return Math.max(0, deps.config.EMBED_DAILY_LIMIT - used);
}

/**
 * Embeds passages that have no vector yet, within the user's remaining budget. Throws if the
 * embedder fails; callers decide whether that matters.
 */
export async function embedPending(
  deps: AppDeps,
  userId: string,
  options: { maxChunks: number; applicationId?: string },
): Promise<void> {
  const { embedder, db } = deps;
  if (!embedder) return;
  const budget = Math.min(options.maxChunks, await embeddingBudgetLeft(deps, userId));
  if (budget <= 0) return;

  const pending = await repo.pendingEmbeddings(db, userId, budget, options.applicationId);
  for (let i = 0; i < pending.length; i += EMBED_BATCH) {
    const batch = pending.slice(i, i + EMBED_BATCH);
    const vectors = await embedder.embed(batch.map((p) => p.content));
    await repo.storeEmbeddings(
      db,
      embedder.model,
      batch.map((p, k) => ({ id: p.id, vector: vectors[k]! })),
    );
    await repo.recordEmbeddings(db, userId, batch.length, deps.now());
  }
}

/**
 * Embeds an application's new passages right after its text was saved. A failure never fails the
 * request: the passages stay keyword-searchable and are embedded on a later search (FR-020).
 */
export async function embedAfterSave(
  deps: AppDeps,
  userId: string,
  applicationId: string,
): Promise<void> {
  if (!deps.embedder) return;
  try {
    await embedPending(deps, userId, { maxChunks: 200, applicationId });
  } catch {
    // Left for the lazy back-fill on the next search.
  }
}
