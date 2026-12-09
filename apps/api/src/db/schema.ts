import { sql } from 'drizzle-orm';
import {
  bigserial,
  boolean,
  char,
  check,
  customType,
  date,
  index,
  integer,
  jsonb,
  pgEnum,
  pgTable,
  text,
  timestamp,
  uuid,
  vector,
} from 'drizzle-orm/pg-core';

export const STAGES = [
  'wishlist',
  'applied',
  'screening',
  'interviewing',
  'offer',
  'accepted',
  'rejected',
  'withdrawn',
] as const;
export const WORK_MODES = ['onsite', 'hybrid', 'remote'] as const;
export const SOURCES = [
  'linkedin',
  'company_site',
  'job_board',
  'referral',
  'recruiter',
  'career_fair',
  'other',
] as const;

export const TOKEN_SCOPES = ['read', 'write'] as const;
export const SEARCH_FIELDS = ['job_description', 'notes'] as const;
export const EMBEDDING_DIMENSIONS = 768;

/** Postgres full-text search vector; only ever produced by the generated column below. */
const tsvector = customType<{ data: string }>({
  dataType() {
    return 'tsvector';
  },
});

export const searchFieldEnum = pgEnum('search_field', SEARCH_FIELDS);

/**
 * Derived search passages. Each row is an exact slice of an application's job description or notes
 * (`content === source.slice(startOffset, endOffset)`, offsets in UTF-16 code units). Rebuilt
 * whenever the source text changes; embeddings are filled in when an embedder is configured.
 */
export const searchChunks = pgTable(
  'search_chunks',
  {
    id: bigserial('id', { mode: 'number' }).primaryKey(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    applicationId: uuid('application_id')
      .notNull()
      .references(() => applications.id, { onDelete: 'cascade' }),
    field: searchFieldEnum('field').notNull(),
    startOffset: integer('start_offset').notNull(),
    endOffset: integer('end_offset').notNull(),
    content: text('content').notNull(),
    tsv: tsvector('tsv').generatedAlwaysAs(sql`to_tsvector('english', content)`),
    embedding: vector('embedding', { dimensions: EMBEDDING_DIMENSIONS }),
    embeddingModel: text('embedding_model'),
  },
  (t) => [
    check(
      'search_chunks_length_check',
      sql`${t.endOffset} > ${t.startOffset} AND ${t.endOffset} - ${t.startOffset} <= 300`,
    ),
    index('search_chunks_user_app_idx').on(t.userId, t.applicationId, t.field),
    index('search_chunks_tsv_idx').using('gin', t.tsv),
    index('search_chunks_embedding_idx').using('hnsw', t.embedding.op('vector_cosine_ops')),
  ],
);

/** One row per embedding batch, so the per-user daily embedding budget survives restarts (FR-022a). */
export const embeddingUsage = pgTable(
  'embedding_usage',
  {
    id: bigserial('id', { mode: 'number' }).primaryKey(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    chunks: integer('chunks').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (t) => [index('embedding_usage_user_created_idx').on(t.userId, t.createdAt)],
);

export type Stage = (typeof STAGES)[number];
export type WorkMode = (typeof WORK_MODES)[number];
export type Source = (typeof SOURCES)[number];
export type TokenScope = (typeof TOKEN_SCOPES)[number];

export const stageEnum = pgEnum('stage', STAGES);
export const workModeEnum = pgEnum('work_mode', WORK_MODES);
export const sourceEnum = pgEnum('source', SOURCES);
export const tokenScopeEnum = pgEnum('token_scope', TOKEN_SCOPES);

const timestamps = {
  createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  updatedAt: timestamp('updated_at', { withTimezone: true }).notNull().defaultNow(),
};

export const users = pgTable(
  'users',
  {
    id: uuid('id').primaryKey().defaultRandom(),
    email: text('email').notNull().unique(),
    name: text('name').notNull(),
    passwordHash: text('password_hash').notNull(),
    timezone: text('timezone').notNull().default('Asia/Singapore'),
    resumeText: text('resume_text'),
    isDemo: boolean('is_demo').notNull().default(false),
    ...timestamps,
  },
  (t) => [
    index('users_demo_created_idx')
      .on(t.createdAt)
      .where(sql`${t.isDemo}`),
  ],
);

export const sessions = pgTable(
  'sessions',
  {
    id: text('id').primaryKey(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    expiresAt: timestamp('expires_at', { withTimezone: true }).notNull(),
  },
  (t) => [index('sessions_user_idx').on(t.userId)],
);

/** Personal access tokens for scripts and MCP clients. Only the SHA-256 hash of the secret is stored. */
export const personalAccessTokens = pgTable(
  'personal_access_tokens',
  {
    id: uuid('id').primaryKey().defaultRandom(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    name: text('name').notNull(),
    prefix: text('prefix').notNull(),
    tokenHash: text('token_hash').notNull().unique(),
    scope: tokenScopeEnum('scope').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
    lastUsedAt: timestamp('last_used_at', { withTimezone: true }),
    expiresAt: timestamp('expires_at', { withTimezone: true }).notNull(),
    revokedAt: timestamp('revoked_at', { withTimezone: true }),
  },
  (t) => [index('personal_access_tokens_user_created_idx').on(t.userId, t.createdAt.desc())],
);

export const applications = pgTable(
  'applications',
  {
    id: uuid('id').primaryKey().defaultRandom(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    company: text('company').notNull(),
    role: text('role').notNull(),
    postingUrl: text('posting_url'),
    location: text('location'),
    workMode: workModeEnum('work_mode'),
    salaryMin: integer('salary_min'),
    salaryMax: integer('salary_max'),
    salaryCurrency: char('salary_currency', { length: 3 }).notNull().default('SGD'),
    source: sourceEnum('source'),
    jobDescription: text('job_description'),
    notes: text('notes'),
    stage: stageEnum('stage').notNull().default('wishlist'),
    appliedOn: date('applied_on', { mode: 'string' }),
    ...timestamps,
  },
  (t) => [
    index('applications_user_created_idx').on(t.userId, t.createdAt.desc()),
    index('applications_user_stage_idx').on(t.userId, t.stage),
    check(
      'applications_salary_range_chk',
      sql`${t.salaryMin} IS NULL OR ${t.salaryMax} IS NULL OR ${t.salaryMin} <= ${t.salaryMax}`,
    ),
  ],
);

export const stageEvents = pgTable(
  'stage_events',
  {
    id: uuid('id').primaryKey().defaultRandom(),
    applicationId: uuid('application_id')
      .notNull()
      .references(() => applications.id, { onDelete: 'cascade' }),
    fromStage: stageEnum('from_stage'),
    toStage: stageEnum('to_stage').notNull(),
    note: text('note'),
    occurredAt: timestamp('occurred_at', { withTimezone: true }).notNull().defaultNow(),
    /** Insertion order; breaks ties between events with the same `occurred_at`. */
    seq: bigserial('seq', { mode: 'number' }).notNull(),
  },
  (t) => [index('stage_events_application_idx').on(t.applicationId, t.occurredAt, t.seq)],
);

export const reminders = pgTable(
  'reminders',
  {
    id: uuid('id').primaryKey().defaultRandom(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    applicationId: uuid('application_id')
      .notNull()
      .references(() => applications.id, { onDelete: 'cascade' }),
    title: text('title').notNull(),
    dueOn: date('due_on', { mode: 'string' }).notNull(),
    completedAt: timestamp('completed_at', { withTimezone: true }),
    isAuto: boolean('is_auto').notNull().default(false),
    ...timestamps,
  },
  (t) => [index('reminders_user_due_idx').on(t.userId, t.completedAt, t.dueOn)],
);

export const tailorings = pgTable(
  'tailorings',
  {
    id: uuid('id').primaryKey().defaultRandom(),
    userId: uuid('user_id')
      .notNull()
      .references(() => users.id, { onDelete: 'cascade' }),
    applicationId: uuid('application_id')
      .notNull()
      .references(() => applications.id, { onDelete: 'cascade' }),
    bullets: jsonb('bullets').$type<string[]>().notNull(),
    missingKeywords: jsonb('missing_keywords').$type<string[]>().notNull(),
    summary: text('summary').notNull(),
    model: text('model').notNull(),
    createdAt: timestamp('created_at', { withTimezone: true }).notNull().defaultNow(),
  },
  (t) => [index('tailorings_user_created_idx').on(t.userId, t.createdAt)],
);

export type UserRow = typeof users.$inferSelect;
export type ApplicationRow = typeof applications.$inferSelect;
export type StageEventRow = typeof stageEvents.$inferSelect;
export type ReminderRow = typeof reminders.$inferSelect;
export type TailoringRow = typeof tailorings.$inferSelect;
export type PersonalAccessTokenRow = typeof personalAccessTokens.$inferSelect;
export type SearchChunkRow = typeof searchChunks.$inferSelect;
