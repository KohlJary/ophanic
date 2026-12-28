export const migrations = [
  {
    id: 1,
    up: `
      -- one board per user, for now
      CREATE TABLE IF NOT EXISTS boards (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id UUID NOT NULL,
        kind TEXT NOT NULL DEFAULT 'a,b' CHECK (kind IN ('a', 'b')),
        PRIMARY KEY (id)
      );
      CREATE TABLE cards (
        id UUID PRIMARY KEY,
        board_id UUID NOT NULL REFERENCES boards(id) ON DELETE CASCADE,
        FOREIGN KEY (id) REFERENCES users(id) ON DELETE SET NULL
      );
    `,
  },
  { id: 2, up: `ALTER TABLE boards ADD COLUMN IF NOT EXISTS thread_id UUID REFERENCES threads(id) ON DELETE SET NULL, ADD COLUMN rank INTEGER;` },
];
