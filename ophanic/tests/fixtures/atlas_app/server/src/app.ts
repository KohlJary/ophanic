import Fastify from 'fastify';
import messageRoutes from './routes/messages.ts';
import adminRoutes from './routes/admin.ts';
import wsPlugin from './ws.ts';

export async function buildApp() {
  const app = Fastify();
  await app.register(wsPlugin);
  await app.register(messageRoutes);
  await app.register(adminRoutes, { prefix: '/admin' });
  return app;
}
