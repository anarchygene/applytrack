import type { AppDeps } from '../../app.js';
import type { AuthUser } from '../../lib/auth.js';
import { embedPending, embeddingBudgetLeft, rebuildChunks } from './indexing.js';
import * as repo from './repository.js';
import type { ChunkHit } from './repository.js';

/** Reciprocal rank fusion constant (research R6). */
const RRF_K = 60;
/** Cosine similarity a passage needs to count as a meaning-based match. */
export const SEMANTIC_MIN_SIMILARITY = 0.5;
/** Applications indexed (and passages embedded) on demand per request. */
const LAZY_INDEX_APPLICATIONS = 20;
const LAZY_EMBED_CHUNKS = 100;
const MAX_PASSAGES = 3;

type Matcher = 'keyword' | 'semantic';

/** Builds passages for applications that predate the search tables (no migration back-fill). */
async function indexMissing(deps: AppDeps, userId: string): Promise<void> {
  for (const row of await repo.findUnindexed(deps.db, userId, LAZY_INDEX_APPLICATIONS)) {
    await deps.db.transaction(async (tx) => {
      const present = await repo.indexedFields(tx, row.id);
      const texts: Parameters<typeof rebuildChunks>[3] = {};
      if (!present.has('job_description') && row.jobDescription?.trim()) {
        texts.jobDescription = row.jobDescription;
      }
      if (!present.has('notes') && row.notes?.trim()) texts.notes = row.notes;
      await rebuildChunks(tx, userId, row.id, texts);
    });
  }
}

/** Query vector, or the reason meaning-based matching is being skipped. */
async function embedQuery(
  deps: AppDeps,
  userId: string,
  query: string,
): Promise<{ vector: number[] } | { skipped: string }> {
  if ((await embeddingBudgetLeft(deps, userId)) < 1) return { skipped: 'embedding limit reached' };
  try {
    const [vector] = await deps.embedder!.embed([query]);
    if (!vector) return { skipped: 'embedding service unavailable' };
    await repo.recordEmbeddings(deps.db, userId, 1, deps.now());
    return { vector };
  } catch {
    return { skipped: 'embedding service unavailable' };
  }
}

interface Scored {
  hit: ChunkHit;
  score: number;
  matchedBy: Set<Matcher>;
}

function fuse(keyword: ChunkHit[], semantic: ChunkHit[]) {
  const byChunk = new Map<number, Scored>();
  const add = (hits: ChunkHit[], matcher: Matcher) =>
    hits.forEach((hit, rank) => {
      const entry = byChunk.get(hit.id) ?? { hit, score: 0, matchedBy: new Set<Matcher>() };
      entry.score += 1 / (RRF_K + rank + 1);
      entry.matchedBy.add(matcher);
      byChunk.set(hit.id, entry);
    });
  add(keyword, 'keyword');
  add(semantic, 'semantic');

  const byApplication = new Map<string, Scored[]>();
  for (const scored of byChunk.values()) {
    const list = byApplication.get(scored.hit.applicationId) ?? [];
    list.push(scored);
    byApplication.set(scored.hit.applicationId, list);
  }
  return [...byApplication.entries()]
    .map(([applicationId, chunks]) => {
      chunks.sort((a, b) => b.score - a.score || a.hit.startOffset - b.hit.startOffset);
      return { applicationId, score: chunks[0]!.score, chunks: chunks.slice(0, MAX_PASSAGES) };
    })
    .sort((a, b) => b.score - a.score || a.applicationId.localeCompare(b.applicationId));
}

export async function search(deps: AppDeps, user: AuthUser, input: { q: string; limit: number }) {
  const { db } = deps;
  await indexMissing(deps, user.id);

  const keyword = await repo.keywordHits(db, user.id, input.q);
  const modes: Matcher[] = ['keyword'];
  let semantic: ChunkHit[] = [];
  let semanticSkipped: string | null = null;

  if (deps.embedder) {
    const embedded = await embedQuery(deps, user.id, input.q);
    if ('skipped' in embedded) {
      semanticSkipped = embedded.skipped;
    } else {
      try {
        await embedPending(deps, user.id, { maxChunks: LAZY_EMBED_CHUNKS });
      } catch {
        // Partly embedded is fine: meaning search runs over the passages that have a vector.
      }
      semantic = await repo.semanticHits(db, user.id, embedded.vector, SEMANTIC_MIN_SIMILARITY);
      modes.push('semantic');
    }
  }

  const ranked = fuse(keyword, semantic).slice(0, input.limit);
  const summaries = new Map(
    (
      await repo.applicationSummaries(
        db,
        user.id,
        ranked.map((r) => r.applicationId),
      )
    ).map((s) => [s.id, s]),
  );

  return {
    query: input.q,
    modes,
    semanticSkipped,
    results: ranked.flatMap((r) => {
      const summary = summaries.get(r.applicationId);
      if (!summary) return [];
      return [
        {
          applicationId: r.applicationId,
          company: summary.company,
          role: summary.role,
          stage: summary.stage,
          score: Number(r.score.toFixed(4)),
          passages: r.chunks.map(({ hit, matchedBy }) => ({
            field: hit.field,
            start: hit.startOffset,
            end: hit.endOffset,
            text: hit.content,
            matchedBy: (['keyword', 'semantic'] as const).filter((m) => matchedBy.has(m)),
          })),
        },
      ];
    }),
  };
}
