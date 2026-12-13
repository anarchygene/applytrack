import { and, eq, gt, inArray, isNull, notExists, or, sql } from 'drizzle-orm';
import type { DbOrTx } from '../../db/client.js';
import { applications, embeddingUsage, searchChunks } from '../../db/schema.js';
import type { Chunk } from './chunker.js';

type Field = 'job_description' | 'notes';

export interface FieldTexts {
  jobDescription?: string | null;
  notes?: string | null;
}

const FIELD_OF: Record<keyof FieldTexts, Field> = {
  jobDescription: 'job_description',
  notes: 'notes',
};

/** Replaces the stored passages of each given field with freshly chunked text. */
export async function replaceChunks(
  db: DbOrTx,
  userId: string,
  applicationId: string,
  chunksByField: Partial<Record<Field, Chunk[]>>,
) {
  for (const [field, chunks] of Object.entries(chunksByField) as [Field, Chunk[]][]) {
    await db
      .delete(searchChunks)
      .where(and(eq(searchChunks.applicationId, applicationId), eq(searchChunks.field, field)));
    if (chunks.length > 0) {
      await db.insert(searchChunks).values(
        chunks.map((c) => ({
          userId,
          applicationId,
          field,
          startOffset: c.start,
          endOffset: c.end,
          content: c.text,
        })),
      );
    }
  }
}

export { FIELD_OF };

/**
 * Applications that have text in a field but no stored passages for it yet (rows from before the
 * search tables existed), oldest first.
 */
export async function findUnindexed(db: DbOrTx, userId: string, limit: number) {
  const hasChunks = (field: Field) =>
    db
      .select({ one: sql`1` })
      .from(searchChunks)
      .where(and(eq(searchChunks.applicationId, applications.id), eq(searchChunks.field, field)));
  return db
    .select({
      id: applications.id,
      jobDescription: applications.jobDescription,
      notes: applications.notes,
    })
    .from(applications)
    .where(
      and(
        eq(applications.userId, userId),
        or(
          and(
            sql`btrim(coalesce(${applications.jobDescription}, '')) <> ''`,
            notExists(hasChunks('job_description')),
          ),
          and(sql`btrim(coalesce(${applications.notes}, '')) <> ''`, notExists(hasChunks('notes'))),
        ),
      ),
    )
    .orderBy(applications.createdAt)
    .limit(limit);
}

/** Fields of an application that already have passages. */
export async function indexedFields(db: DbOrTx, applicationId: string): Promise<Set<Field>> {
  const rows = await db
    .selectDistinct({ field: searchChunks.field })
    .from(searchChunks)
    .where(eq(searchChunks.applicationId, applicationId));
  return new Set(rows.map((r) => r.field));
}

export async function pendingEmbeddings(
  db: DbOrTx,
  userId: string,
  limit: number,
  applicationId?: string,
) {
  return db
    .select({ id: searchChunks.id, content: searchChunks.content })
    .from(searchChunks)
    .where(
      and(
        eq(searchChunks.userId, userId),
        isNull(searchChunks.embedding),
        applicationId ? eq(searchChunks.applicationId, applicationId) : undefined,
      ),
    )
    .orderBy(searchChunks.id)
    .limit(limit);
}

const vectorLiteral = (v: number[]) => `[${v.join(',')}]`;

export async function storeEmbeddings(
  db: DbOrTx,
  model: string,
  items: { id: number; vector: number[] }[],
) {
  for (const { id, vector } of items) {
    await db
      .update(searchChunks)
      .set({ embedding: vector, embeddingModel: model })
      .where(eq(searchChunks.id, id));
  }
}

/** Chunk embeddings charged to the user since `since` (query embeddings count as one each). */
export async function embeddingsUsedSince(db: DbOrTx, userId: string, since: Date) {
  const [row] = await db
    .select({ used: sql<number>`coalesce(sum(${embeddingUsage.chunks}), 0)::int` })
    .from(embeddingUsage)
    .where(and(eq(embeddingUsage.userId, userId), gt(embeddingUsage.createdAt, since)));
  return row?.used ?? 0;
}

export async function recordEmbeddings(db: DbOrTx, userId: string, chunks: number, at: Date) {
  await db.insert(embeddingUsage).values({ userId, chunks, createdAt: at });
}

export type ChunkHit = {
  id: number;
  applicationId: string;
  field: Field;
  startOffset: number;
  endOffset: number;
  content: string;
};

const MAX_CHUNKS_PER_APP = 3;
const MAX_HITS = 100;

const hitColumns = sql`c.id, c.application_id AS "applicationId", c.field, c.start_offset AS "startOffset", c.end_offset AS "endOffset", c.content`;

/** Passages matching the words of `query`, best first, at most 3 per application. */
export async function keywordHits(db: DbOrTx, userId: string, query: string): Promise<ChunkHit[]> {
  const result = await db.execute<ChunkHit>(sql`
    WITH q AS (SELECT websearch_to_tsquery('english', ${query}) AS tsq),
    ranked AS (
      SELECT ${hitColumns},
             ts_rank_cd(c.tsv, q.tsq) AS rank,
             row_number() OVER (
               PARTITION BY c.application_id ORDER BY ts_rank_cd(c.tsv, q.tsq) DESC, c.start_offset
             ) AS rn
      FROM search_chunks c, q
      WHERE c.user_id = ${userId} AND c.tsv @@ q.tsq
    )
    SELECT id, "applicationId", field, "startOffset", "endOffset", content
    FROM ranked WHERE rn <= ${MAX_CHUNKS_PER_APP}
    ORDER BY rank DESC, id LIMIT ${MAX_HITS}`);
  return result.rows;
}

/** Passages whose embedding is at least `minSimilarity` close to `vector` (cosine), best first. */
export async function semanticHits(
  db: DbOrTx,
  userId: string,
  vector: number[],
  minSimilarity: number,
): Promise<ChunkHit[]> {
  const literal = vectorLiteral(vector);
  const result = await db.execute<ChunkHit>(sql`
    WITH ranked AS (
      SELECT ${hitColumns},
             1 - (c.embedding <=> ${literal}::vector) AS similarity,
             row_number() OVER (
               PARTITION BY c.application_id ORDER BY c.embedding <=> ${literal}::vector
             ) AS rn
      FROM search_chunks c
      WHERE c.user_id = ${userId} AND c.embedding IS NOT NULL
    )
    SELECT id, "applicationId", field, "startOffset", "endOffset", content
    FROM ranked
    WHERE rn <= ${MAX_CHUNKS_PER_APP} AND similarity >= ${minSimilarity}
    ORDER BY similarity DESC, id LIMIT ${MAX_HITS}`);
  return result.rows;
}

export async function applicationSummaries(db: DbOrTx, userId: string, ids: string[]) {
  if (ids.length === 0) return [];
  return db
    .select({
      id: applications.id,
      company: applications.company,
      role: applications.role,
      stage: applications.stage,
    })
    .from(applications)
    .where(and(eq(applications.userId, userId), inArray(applications.id, ids)));
}
