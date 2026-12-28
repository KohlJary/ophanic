import { db, messages } from './db.ts';

/** Store a message and tell everyone in the channel. */
export async function createMessage(fastify, channelId: string, text: string) {
  const body = encrypt(text);
  const [row] = await db.insert(messages).values({ channelId, body }).returning();
  fastify.broadcastToChannel(channelId, { type: 'message:created', payload: row });
  return row;
}

function encrypt(text: string) {
  return text.split('').reverse().join('');
}

export async function listMessages(channelId: string) {
  return db.select().from(messages).where({ channelId });
}
