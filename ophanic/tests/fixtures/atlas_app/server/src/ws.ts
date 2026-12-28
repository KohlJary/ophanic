const sockets = new Map();

export default async function wsPlugin(fastify) {
  fastify.decorate('broadcastToChannel', (channelId: string, message: unknown) => {
    for (const ws of sockets.get(channelId) ?? []) ws.send(JSON.stringify(message));
  });
}
