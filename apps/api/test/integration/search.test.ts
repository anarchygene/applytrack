import { describe, expect, it } from 'vitest';
import { applications } from '../../src/db/schema.js';
import {
  call,
  createApplication,
  createToken,
  registerUser,
  useTestApp,
  type TestUser,
} from '../helpers/app.js';
import { ConceptEmbedder } from '../helpers/concept-embedder.js';

interface Passage {
  field: 'job_description' | 'notes';
  start: number;
  end: number;
  text: string;
  matchedBy: ('keyword' | 'semantic')[];
}
interface SearchResult {
  applicationId: string;
  company: string;
  role: string;
  stage: string;
  score: number;
  passages: Passage[];
}
interface SearchResponse {
  query: string;
  modes: ('keyword' | 'semantic')[];
  semanticSkipped: string | null;
  results: SearchResult[];
}

const search = (app: Parameters<typeof call>[0], user: TestUser | null, q: string, extra = '') =>
  call<SearchResponse>(app, user, 'GET', `/v1/search?q=${encodeURIComponent(q)}${extra}`);

/** FR-019: every passage is exactly the slice of the source it claims to be. */
function expectPassagesExact(
  result: SearchResult,
  sources: { job_description?: string | null; notes?: string | null },
) {
  expect(result.passages.length).toBeGreaterThan(0);
  expect(result.passages.length).toBeLessThanOrEqual(3);
  for (const p of result.passages) {
    const source = sources[p.field];
    expect(source, `source for ${p.field}`).toBeTruthy();
    expect(p.text).toBe(source!.slice(p.start, p.end));
    expect(p.text.length).toBeLessThanOrEqual(300);
  }
}

const KUBERNETES_JD =
  'Our platform team runs services on Kubernetes. You will help us scale clusters and improve deploys.';
const ETL_JD =
  'Join the data team. You will be building ETL jobs that move records from our warehouse nightly.';
const REACT_JD = 'Own our web dashboard. Daily work is React components and design reviews.';

describe('GET /v1/search (keyword only, no embedder configured)', () => {
  const ctx = useTestApp();

  it('finds applications by keyword and returns exact passages', async () => {
    const user = await registerUser(ctx.app);
    const k8s = await createApplication(ctx.app, user, {
      company: 'Northwind',
      role: 'Platform Engineer',
      jobDescription: KUBERNETES_JD,
    });
    await createApplication(ctx.app, user, { company: 'Globex', jobDescription: REACT_JD });

    const res = await search(ctx.app, user, 'kubernetes');
    expect(res.status).toBe(200);
    expect(res.body.query).toBe('kubernetes');
    expect(res.body.modes).toEqual(['keyword']);
    expect(res.body.semanticSkipped).toBeNull();
    expect(res.body.results).toHaveLength(1);
    const [hit] = res.body.results;
    expect(hit).toMatchObject({
      applicationId: k8s.id,
      company: 'Northwind',
      role: 'Platform Engineer',
      stage: 'wishlist',
    });
    expect(hit!.score).toBeGreaterThan(0);
    expect(hit!.passages[0]!.text.toLowerCase()).toContain('kubernetes');
    expect(hit!.passages[0]!.matchedBy).toEqual(['keyword']);
    expectPassagesExact(hit!, { job_description: KUBERNETES_JD });
  });

  it('searches notes as well as job descriptions', async () => {
    const user = await registerUser(ctx.app);
    const notes = 'Recruiter mentioned a take-home exercise about graph databases.';
    await createApplication(ctx.app, user, { jobDescription: REACT_JD, notes });
    const res = await search(ctx.app, user, 'graph databases');
    expect(res.body.results).toHaveLength(1);
    expect(res.body.results[0]!.passages[0]!.field).toBe('notes');
    expectPassagesExact(res.body.results[0]!, { notes, job_description: REACT_JD });
  });

  it('does not find a concept by meaning when no embedder is configured', async () => {
    const user = await registerUser(ctx.app);
    await createApplication(ctx.app, user, { jobDescription: ETL_JD });
    const res = await search(ctx.app, user, 'data pipelines');
    expect(res.body.modes).toEqual(['keyword']);
    expect(res.body.results).toHaveLength(0);
  });

  it('limits results and passages, and never returns a whole long description', async () => {
    const user = await registerUser(ctx.app);
    const sentence = 'We use Kubernetes for every internal service we run today. ';
    const long = sentence.repeat(Math.floor(20_000 / sentence.length));
    expect(long.length).toBeGreaterThan(19_000);
    for (let i = 0; i < 3; i++) {
      await createApplication(ctx.app, user, { company: `Co ${i}`, jobDescription: long });
    }

    const res = await search(ctx.app, user, 'kubernetes', '&limit=2');
    expect(res.body.results).toHaveLength(2);
    for (const r of res.body.results) expectPassagesExact(r, { job_description: long });
  });

  it('never returns applications that have no job description or notes, and does not fail', async () => {
    const user = await registerUser(ctx.app);
    await createApplication(ctx.app, user, { company: 'Empty Inc' });
    const res = await search(ctx.app, user, 'empty');
    expect(res.status).toBe(200);
    expect(res.body.results).toEqual([]);
  });

  it('reflects edits straight away: new text is found and old text is not', async () => {
    const user = await registerUser(ctx.app);
    const app = await createApplication(ctx.app, user, { jobDescription: KUBERNETES_JD });
    expect((await search(ctx.app, user, 'kubernetes')).body.results).toHaveLength(1);

    const edited = 'We build embedded firmware for sensors. Rust and C are our daily tools.';
    const patch = await call(ctx.app, user, 'PATCH', `/v1/applications/${app.id}`, {
      jobDescription: edited,
    });
    expect(patch.status).toBe(200);

    expect((await search(ctx.app, user, 'kubernetes')).body.results).toEqual([]);
    const res = await search(ctx.app, user, 'firmware');
    expect(res.body.results).toHaveLength(1);
    expectPassagesExact(res.body.results[0]!, { job_description: edited });

    await call(ctx.app, user, 'PATCH', `/v1/applications/${app.id}`, { jobDescription: null });
    expect((await search(ctx.app, user, 'firmware')).body.results).toEqual([]);
  });

  it('removes passages when the application is deleted', async () => {
    const user = await registerUser(ctx.app);
    const app = await createApplication(ctx.app, user, { jobDescription: KUBERNETES_JD });
    await call(ctx.app, user, 'DELETE', `/v1/applications/${app.id}`);
    expect((await search(ctx.app, user, 'kubernetes')).body.results).toEqual([]);
  });

  it('finds an application that existed before indexing, on its first search (lazy back-fill)', async () => {
    const user = await registerUser(ctx.app);
    // Inserted straight into the table, as rows from before migration 0003 would be: no chunks.
    await ctx.database.db.insert(applications).values({
      userId: user.id,
      company: 'Legacy Ltd',
      role: 'Engineer',
      jobDescription: KUBERNETES_JD,
    });
    const res = await search(ctx.app, user, 'kubernetes');
    expect(res.body.results).toHaveLength(1);
    expect(res.body.results[0]!.company).toBe('Legacy Ltd');
    expectPassagesExact(res.body.results[0]!, { job_description: KUBERNETES_JD });
  });

  it('never returns another user’s applications (FR-022)', async () => {
    const alice = await registerUser(ctx.app);
    const bob = await registerUser(ctx.app);
    await createApplication(ctx.app, alice, { jobDescription: KUBERNETES_JD });
    const own = await createApplication(ctx.app, bob, {
      company: 'Bob Co',
      jobDescription: 'Bob also works with Kubernetes every day.',
    });

    const res = await search(ctx.app, bob, 'kubernetes');
    expect(res.body.results.map((r) => r.applicationId)).toEqual([own.id]);
    const carol = await registerUser(ctx.app);
    expect((await search(ctx.app, carol, 'kubernetes')).body.results).toEqual([]);
  });

  it('accepts a read-scope token and rejects missing credentials', async () => {
    const user = await registerUser(ctx.app);
    await createApplication(ctx.app, user, { jobDescription: KUBERNETES_JD });
    const token = await createToken(ctx.app, user, { scope: 'read' });
    expect((await search(ctx.app, token, 'kubernetes')).body.results).toHaveLength(1);
    expect((await search(ctx.app, null, 'kubernetes')).status).toBe(401);
  });

  it('validates the query and limit', async () => {
    const user = await registerUser(ctx.app);
    const bad = [
      '/v1/search',
      '/v1/search?q=',
      `/v1/search?q=${encodeURIComponent('   ')}`,
      `/v1/search?q=${'a'.repeat(201)}`,
      '/v1/search?q=ok&limit=0',
      '/v1/search?q=ok&limit=11',
      '/v1/search?q=ok&limit=abc',
    ];
    for (const url of bad) {
      const res = await call(ctx.app, user, 'GET', url);
      expect(res.status, url).toBe(400);
      expect((res.body as { code: string }).code, url).toBe('validation_failed');
    }
    expect((await search(ctx.app, user, 'a'.repeat(200))).status).toBe(200);
  });
});

describe('GET /v1/search (combined, fake embedder)', () => {
  const embedder = new ConceptEmbedder();
  const ctx = useTestApp({ embedder });

  it('finds an application by meaning and says both modes ran', async () => {
    const user = await registerUser(ctx.app);
    const etl = await createApplication(ctx.app, user, {
      company: 'Initech',
      jobDescription: ETL_JD,
    });
    await createApplication(ctx.app, user, { company: 'Globex', jobDescription: REACT_JD });

    const res = await search(ctx.app, user, 'data pipelines');
    expect(res.body.modes).toEqual(['keyword', 'semantic']);
    expect(res.body.semanticSkipped).toBeNull();
    expect(res.body.results.map((r) => r.applicationId)).toEqual([etl.id]);
    expect(res.body.results[0]!.passages[0]!.matchedBy).toContain('semantic');
    expectPassagesExact(res.body.results[0]!, { job_description: ETL_JD });
  });

  it('marks a passage found by both matchers as both', async () => {
    const user = await registerUser(ctx.app);
    await createApplication(ctx.app, user, { jobDescription: KUBERNETES_JD });
    const res = await search(ctx.app, user, 'kubernetes');
    expect(res.body.results[0]!.passages[0]!.matchedBy).toEqual(['keyword', 'semantic']);
  });

  it('re-embeds after an edit so meaning follows the new text', async () => {
    const user = await registerUser(ctx.app);
    const app = await createApplication(ctx.app, user, { jobDescription: ETL_JD });
    await call(ctx.app, user, 'PATCH', `/v1/applications/${app.id}`, { jobDescription: REACT_JD });
    expect((await search(ctx.app, user, 'data pipelines')).body.results).toEqual([]);
    expect((await search(ctx.app, user, 'user interface')).body.results).toHaveLength(1);
  });

  it('keeps meaning search private to the user', async () => {
    const alice = await registerUser(ctx.app);
    const bob = await registerUser(ctx.app);
    await createApplication(ctx.app, alice, { jobDescription: ETL_JD });
    expect((await search(ctx.app, bob, 'data pipelines')).body.results).toEqual([]);
  });

  it('falls back to keyword results when the embedder is down mid-search', async () => {
    const user = await registerUser(ctx.app);
    await createApplication(ctx.app, user, { jobDescription: KUBERNETES_JD });
    embedder.failing = true;
    try {
      const res = await search(ctx.app, user, 'kubernetes');
      expect(res.status).toBe(200);
      expect(res.body.modes).toEqual(['keyword']);
      expect(res.body.semanticSkipped).toBe('embedding service unavailable');
      expect(res.body.results).toHaveLength(1);
      expect(res.body.results[0]!.passages[0]!.matchedBy).toEqual(['keyword']);
    } finally {
      embedder.failing = false;
    }
  });

  it('still saves an application when the embedder is down, and embeds it on a later search', async () => {
    const user = await registerUser(ctx.app);
    embedder.failing = true;
    let created;
    try {
      created = await createApplication(ctx.app, user, { jobDescription: ETL_JD });
    } finally {
      embedder.failing = false;
    }
    const res = await search(ctx.app, user, 'data pipelines');
    expect(res.body.modes).toEqual(['keyword', 'semantic']);
    expect(res.body.results.map((r) => r.applicationId)).toEqual([created.id]);
  });
});

describe('GET /v1/search (embedding budget, FR-022a)', () => {
  const embedder = new ConceptEmbedder();
  const ctx = useTestApp({ embedder, config: { EMBED_DAILY_LIMIT: '3' } });

  it('serves keyword results and says why once the daily embedding budget is used up', async () => {
    const user = await registerUser(ctx.app);
    const sentence = 'We use Kubernetes for every internal service we run today. ';
    const jd = sentence.repeat(20); // several chunks, more than the budget of 3
    await createApplication(ctx.app, user, { jobDescription: jd });
    expect(embedder.seen.length).toBeLessThanOrEqual(3);

    const res = await search(ctx.app, user, 'kubernetes');
    expect(res.status).toBe(200);
    expect(res.body.modes).toEqual(['keyword']);
    expect(res.body.semanticSkipped).toBe('embedding limit reached');
    expect(res.body.results).toHaveLength(1);
  });

  it('counts each user separately and lets the window roll over after 24 hours', async () => {
    const heavy = await registerUser(ctx.app);
    const light = await registerUser(ctx.app);
    const sentence = 'We use Kubernetes for every internal service we run today. ';
    await createApplication(ctx.app, heavy, { jobDescription: sentence.repeat(20) });
    await createApplication(ctx.app, light, { jobDescription: ETL_JD });

    expect((await search(ctx.app, heavy, 'kubernetes')).body.semanticSkipped).toBe(
      'embedding limit reached',
    );
    expect((await search(ctx.app, light, 'data pipelines')).body.modes).toContain('semantic');

    ctx.clock.now = new Date(ctx.clock.now.getTime() + 25 * 60 * 60 * 1000);
    expect((await search(ctx.app, heavy, 'kubernetes')).body.modes).toContain('semantic');
  });
});

describe('GET /v1/search (rate limit, FR-022a)', () => {
  const ctx = useTestApp({ rateLimit: true });

  it('allows 60 searches a minute per user, then answers 429 rate_limited', async () => {
    const user = await registerUser(ctx.app);
    const other = await registerUser(ctx.app);
    for (let i = 0; i < 60; i++) {
      expect((await search(ctx.app, user, 'kubernetes')).status).toBe(200);
    }
    const blocked = await call(ctx.app, user, 'GET', '/v1/search?q=kubernetes');
    expect(blocked.status).toBe(429);
    expect((blocked.body as unknown as { code: string }).code).toBe('rate_limited');
    expect((await search(ctx.app, other, 'kubernetes')).status).toBe(200);
  });
});
