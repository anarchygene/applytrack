import type { FastifyPluginAsyncZod } from 'fastify-type-provider-zod';
import { z } from 'zod';
import { STAGES } from '../../db/schema.js';
import { currentUser } from '../../lib/auth.js';
import { errorResponses, problemSchema, secured } from '../../lib/schemas.js';
import * as service from './service.js';

const matcherSchema = z.enum(['keyword', 'semantic']);

const passageSchema = z
  .object({
    field: z.enum(['job_description', 'notes']),
    start: z.number().int().describe('Inclusive offset into the source text, in UTF-16 code units'),
    end: z.number().int().describe('Exclusive offset, in UTF-16 code units'),
    text: z.string().describe('Exactly `source.slice(start, end)`, at most 300 characters'),
    matchedBy: z.array(matcherSchema),
  })
  .meta({ id: 'SearchPassage' });

const resultSchema = z
  .object({
    applicationId: z.uuid(),
    company: z.string(),
    role: z.string(),
    stage: z.enum(STAGES),
    score: z.number(),
    passages: z.array(passageSchema).max(3),
  })
  .meta({ id: 'SearchResult' });

const responseSchema = z
  .object({
    query: z.string(),
    modes: z.array(matcherSchema).describe('Matchers that ran; keyword always runs'),
    semanticSkipped: z
      .string()
      .nullable()
      .describe('Why meaning-based matching was skipped, or null when it ran or is not configured'),
    results: z.array(resultSchema),
  })
  .meta({ id: 'SearchResponse' });

/** Searches per minute per user (FR-022a). */
const SEARCHES_PER_MINUTE = 60;

export const searchRoutes: FastifyPluginAsyncZod = async (app) => {
  app.addHook('onRequest', app.authenticate);

  app.get(
    '/search',
    {
      // Authentication runs first, so the limit is per user, not per address.
      config: {
        rateLimit: {
          max: SEARCHES_PER_MINUTE,
          timeWindow: '1 minute',
          keyGenerator: (request: { user?: { id: string } | null; ip: string }) =>
            request.user?.id ?? request.ip,
        },
      },
      schema: {
        tags: ['Search'],
        security: secured,
        summary: 'Search job descriptions and notes',
        description:
          'Finds the caller’s applications whose job description or notes match, with the exact ' +
          'passages that matched. Keyword matching always runs; meaning-based matching runs too ' +
          'when an embedding service is configured, answers in time and the user’s daily ' +
          'embedding budget allows. `modes` and `semanticSkipped` say what happened. Limited to ' +
          '60 searches per minute per user.',
        querystring: z.strictObject({
          q: z.string().trim().min(1).max(200),
          limit: z.coerce.number().int().min(1).max(10).default(10),
        }),
        response: { 200: responseSchema, 429: problemSchema, ...errorResponses },
      },
    },
    async (request) => service.search(app.deps, currentUser(request), request.query),
  );
};
