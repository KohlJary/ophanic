import { pgTable, uuid, text, foreignKey, type AnyPgColumn } from 'drizzle-orm/pg-core';

export const users = pgTable('users', {
  id: uuid('id').primaryKey(),
  name: text('name').notNull(), // references(() => nobody.id) in a comment
  invitedBy: uuid('invited_by').references((): AnyPgColumn => users.id, {
    onDelete: 'set null',
  }),
});

export const threads = pgTable('threads', {
  id: uuid('id').primaryKey(),
  ownerId: uuid('owner_id')
    .notNull()
    .references(() => users.id, { onDelete: 'cascade' }),
});

export const posts = pgTable(
  'thread_posts',
  {
    id: uuid('id').primaryKey(),
    threadId: uuid('thread_id').notNull(),
    authorId: uuid('author_id').notNull().references(() => users.id),
    context: uuid('context'),
    replyTo: uuid('reply_to'),
  },
  (t) => [
    foreignKey({ columns: [t.threadId], foreignColumns: [threads.id] }).onDelete('cascade'),
  ],
);

export const reads = pgTable('reads', {
  threadId: uuid('thread_id').notNull().references(() => threads.id),
});
