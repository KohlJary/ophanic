export async function requireAuth(request, reply) {
  if (!request.user) return reply.status(401).send({ error: 'Not authenticated' });
}
