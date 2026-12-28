import { db, messages } from '../db.ts';

const computed = process.env.EXTRA_ROUTE;

export default async function adminRoutes(fastify) {
  fastify.delete('/messages/:id', async (request) => {
    await db.delete(messages).where({ id: request.params.id });
    fastify.broadcastToChannel('all', { type: 'message:removed', id: request.params.id });
    return { ok: true };
  });
  fastify.get('/stats', async () => db.select().from(messages));
  fastify.get('/health-check', async () => ({ ok: true }));
  fastify.get(computed, async () => ({}));
}
