CREATE TABLE IF NOT EXISTS changes (
  id TEXT PRIMARY KEY,
  issue_key TEXT NOT NULL,
  type TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  start_date TEXT NOT NULL DEFAULT '',
  end_date TEXT NOT NULL DEFAULT '',
  current_end TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  decided_at TEXT,
  decided_via TEXT,
  consumed INTEGER NOT NULL DEFAULT 0,
  result TEXT,
  result_error TEXT,
  tg_message_id INTEGER,
  kind TEXT NOT NULL DEFAULT 'change',
  label TEXT NOT NULL DEFAULT '',
  project TEXT NOT NULL DEFAULT '',
  revision TEXT NOT NULL DEFAULT '',
  approvable INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_changes_status ON changes (status, consumed);
CREATE TABLE IF NOT EXISTS state (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
