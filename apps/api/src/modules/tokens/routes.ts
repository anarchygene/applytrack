import type { FastifyPluginAsyncZod } from 'fastify-type-provider-zod';
import { z } from 'zod';
import { TOKEN_SCOPES } from '../../db/schema.js';
import { currentUser } from '../../lib/auth.js';
import { errorResponses, idParams, noContent, problemSchema, secured } from '../../lib/schemas.js';
import * as service from './service.js';

const tokenSchema = z
  .object({
    id: z.uuid(),
    name: z.string(),
    prefix: z.string().describe('First characters of the token, to tell tokens apart'),
    scope: z.enum(TOKEN_SCOPES).describe('`read`, or `write` which includes read'),
    createdAt: z.string(),
    lastUsedAt: z.string().nullable().describe('Updated at most once per hour'),
    expiresAt: z.string(),
  })
  .meta({ id: 'PersonalAccessToken' });

const createdTokenSchema = tokenSchema
  .extend({
    token: z.string().describe('The full token. It is shown only in this response; store it now.'),
  })
  .meta({ id: 'CreatedPersonalAccessToken' });

const expiresInDays = z
  .union([z.literal(30), z.literal(90), z.literal(365)])
  .default(90)
  .describe('Lifetime in days: 30, 90 or 365');

const sessionOnlyNote =
  'Requires a signed-in session; personal access tokens cannot manage tokens.';

export const tokenRoutes: FastifyPluginAsyncZod = async (app) => {
  const { db } = app.deps;
  const common = { tags: ['Tokens'], security: secured };
  const sessionOnly = { sessionOnly: true };

  app.get(
    '/tokens',
    {
      onRequest: app.authenticate,
      config: sessionOnly,
      schema: {
        ...common,
        summary: 'List personal access tokens',
        description: `Active and expired tokens, newest first. Revoked tokens are not listed. ${sessionOnlyNote}`,
        response: {
          200: z.object({ items: z.array(tokenSchema) }),
          401: problemSchema,
          403: problemSchema,
        },
      },
    },
    async (request) => ({ items: await service.listTokens(db, currentUser(request).id) }),
  );

  app.post(
    '/tokens',
    {
      onRequest: app.authenticate,
      config: { ...sessionOnly, rateLimit: { max: 10, timeWindow: '1 minute' } },
      schema: {
        ...common,
        summary: 'Create a personal access token',
        description: `For scripts and AI assistants (MCP). A \`read\` token may only call GET endpoints. ${sessionOnlyNote}`,
        body: z.strictObject({
          name: z.string().trim().min(1).max(100),
          scope: z.enum(TOKEN_SCOPES),
          expiresInDays,
        }),
        response: {
          201: createdTokenSchema,
          409: problemSchema,
          429: problemSchema,
          ...errorResponses,
        },
      },
    },
    async (request, reply) => {
      const { token, row } = await service.createToken(
        db,
        currentUser(request).id,
        request.body,
        app.deps.now(),
      );
      return reply.code(201).send({ ...service.toTokenDto(row), token });
    },
  );

  app.delete(
    '/tokens/:id',
    {
      onRequest: app.authenticate,
      config: sessionOnly,
      schema: {
        ...common,
        summary: 'Revoke a personal access token',
        description: `The token stops working immediately. ${sessionOnlyNote}`,
        params: idParams,
        response: { 204: noContent, ...errorResponses },
      },
    },
    async (request, reply) => {
      await service.revokeToken(db, currentUser(request).id, request.params.id, app.deps.now());
      return reply.code(204).send();
    },
  );
};
