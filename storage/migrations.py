MIGRATIONS = (
    (1, """
    CREATE TABLE sessions (
        id TEXT PRIMARY KEY, agent TEXT NOT NULL, title TEXT NOT NULL, model TEXT NOT NULL,
        settings TEXT NOT NULL DEFAULT '{}', created TEXT NOT NULL, updated TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'active', context_after INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX sessions_agent ON sessions(agent, updated);
    CREATE TABLE turns (
        id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        model TEXT NOT NULL, state TEXT NOT NULL, elapsed REAL, created TEXT NOT NULL
    );
    CREATE INDEX turns_session ON turns(session_id, id);
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY, turn_id INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
        position INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, extra TEXT NOT NULL,
        model TEXT NOT NULL, created TEXT NOT NULL, state TEXT NOT NULL, UNIQUE(turn_id, position)
    );
    CREATE TABLE tool_executions (
        id INTEGER PRIMARY KEY, turn_id INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
        position INTEGER NOT NULL, call_id TEXT, name TEXT NOT NULL, decision TEXT, state TEXT NOT NULL,
        elapsed REAL, returncode INTEGER, created TEXT NOT NULL, UNIQUE(turn_id, position)
    );
    CREATE TABLE session_summaries (
        id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        first_turn INTEGER NOT NULL, last_turn INTEGER NOT NULL, content TEXT NOT NULL,
        model TEXT NOT NULL, created TEXT NOT NULL, version INTEGER NOT NULL,
        UNIQUE(session_id, version)
    );
    CREATE TABLE memories (
        id TEXT PRIMARY KEY, agent TEXT NOT NULL, category TEXT NOT NULL, key TEXT, content TEXT NOT NULL,
        importance INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'active',
        created TEXT NOT NULL, updated TEXT NOT NULL, accessed TEXT
    );
    CREATE INDEX memories_agent ON memories(agent, state);
    CREATE TABLE memory_sources (
        memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
        session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
        message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
        origin TEXT NOT NULL, created TEXT NOT NULL
    );
    CREATE TABLE model_metrics (
        id INTEGER PRIMARY KEY, turn_id INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
        model TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL, elapsed REAL,
        prompt_tokens INTEGER, output_tokens INTEGER, total_ns INTEGER, load_ns INTEGER,
        prompt_ns INTEGER, generation_ns INTEGER, tool_calls INTEGER, created TEXT NOT NULL
    );
    """),
    (2, """
    CREATE TABLE web_records (
        session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, ref TEXT NOT NULL, data TEXT NOT NULL, created TEXT NOT NULL,
        PRIMARY KEY(session_id, kind, ref)
    );
    CREATE INDEX web_records_recent ON web_records(session_id, kind, created);
    """),
)
