import { eq } from 'drizzle-orm';
import { posts, threads, users } from './schema.ts';

export async function routes(fastify) {
  const db = fastify.db;
  fastify.delete('/threads/:id', async (request) => {
    await db.delete(threads).where(eq(threads.id, request.params.id));
  });
  fastify.get('/posts', async () => {
    return db.select().from(posts).innerJoin(users, eq(posts.authorId, users.id));
  });
  fastify.get('/posts/:postId/replies', async (request) => {
    const { postId } = request.params;
    await db.select().from(posts).where(eq(posts.id, postId));
    return db.select().from(posts).where(eq(posts.replyTo, postId));
  });
  fastify.get('/posts/raw', async () => db.execute(`SELECT * FROM thread_posts`));
  fastify.get('/posts/:id/thread', async (request) => {
    const [post] = await db.select().from(posts);
    return db.select().from(threads).where(eq(threads.id, post.context));
  });
}
