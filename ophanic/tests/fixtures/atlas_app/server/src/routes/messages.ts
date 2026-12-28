import { requireAuth } from '../auth.ts';
import { createMessage, listMessages } from '../messages.ts';

export default async function messageRoutes(fastify) {
  fastify.post<{ Params: { channelId: string } }>(
    '/channels/:channelId/messages',
    { preHandler: [requireAuth] },
    async (request, reply) => {
      audit(request);
      const row = await createMessage(fastify, request.params.channelId, request.body.text);
      return reply.status(201).send(row);
    },
  );

  fastify.get('/channels/:channelId/messages', listHandler);

  // the same steps as the POST above, nearly: a near-identical flow
  fastify.post('/channels/:channelId/notes', async (request) => {
    audit(request);
    const row = await createMessage(fastify, request.params.channelId, request.body.text);
    return row;
  });
}

function audit(request) {
  return request.id;
}

async function listHandler(request) {
  return listMessages(request.params.channelId);
}
