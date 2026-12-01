CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS challenges (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT NOT NULL CHECK (unit IN ('seconds','pages','items','check')),
    target REAL NOT NULL CHECK (target > 0),
    color TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0,
    archive_date TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS periods (
    id INTEGER PRIMARY KEY,
    challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    weekdays TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goal_versions (
    id INTEGER PRIMARY KEY,
    period_id INTEGER NOT NULL REFERENCES periods(id),
    effective_date TEXT NOT NULL,
    target REAL NOT NULL,
    unit TEXT NOT NULL,
    weekdays TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_goals (
    challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    work_date TEXT NOT NULL,
    period_id INTEGER NOT NULL REFERENCES periods(id),
    target REAL NOT NULL,
    unit TEXT NOT NULL,
    rest INTEGER NOT NULL,
    PRIMARY KEY(challenge_id, work_date)
);
CREATE TABLE IF NOT EXISTS challenge_archives (
    id INTEGER PRIMARY KEY,
    challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    start_date TEXT NOT NULL,
    end_date TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    start TEXT NOT NULL,
    end TEXT NOT NULL,
    seconds REAL NOT NULL CHECK (seconds >= 0),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session_allocations (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    work_date TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount >= 0),
    PRIMARY KEY(session_id,work_date)
);
CREATE TABLE IF NOT EXISTS manual_entries (
    id INTEGER PRIMARY KEY,
    challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    work_date TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    unit TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
    challenge_id INTEGER NOT NULL REFERENCES challenges(id),
    work_date TEXT NOT NULL,
    note TEXT NOT NULL,
    PRIMARY KEY(challenge_id,work_date)
);
CREATE TABLE IF NOT EXISTS closures (
    work_date TEXT PRIMARY KEY,
    closed_at TEXT NOT NULL,
    reopened_at TEXT,
    summary TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS closure_events (
    id INTEGER PRIMARY KEY,
    work_date TEXT NOT NULL,
    closed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_challenge ON sessions(challenge_id);
CREATE INDEX IF NOT EXISTS idx_sessions_dates ON sessions(start,end);
CREATE INDEX IF NOT EXISTS idx_sessions_recent ON sessions(start DESC,id DESC);
CREATE INDEX IF NOT EXISTS idx_allocations_day ON session_allocations(work_date);
CREATE INDEX IF NOT EXISTS idx_entries_day ON manual_entries(challenge_id,work_date);
CREATE INDEX IF NOT EXISTS idx_periods_challenge ON periods(challenge_id,start_date);
CREATE INDEX IF NOT EXISTS idx_closure_events_time ON closure_events(closed_at);
PRAGMA user_version = 1;
