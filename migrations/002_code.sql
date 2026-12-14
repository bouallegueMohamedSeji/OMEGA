BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS code_sessions(
 id TEXT PRIMARY KEY,folder TEXT NOT NULL,engine TEXT NOT NULL,engine_session TEXT,mode TEXT NOT NULL,
 parent_id TEXT REFERENCES code_sessions(id),created_at TEXT NOT NULL,updated_at TEXT NOT NULL,title TEXT);
CREATE TABLE IF NOT EXISTS code_turns(
 id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES code_sessions(id),seq INTEGER NOT NULL,engine TEXT NOT NULL,
 status TEXT NOT NULL,reason TEXT,checkpoint TEXT,started_at TEXT NOT NULL,ended_at TEXT,tool_calls INTEGER DEFAULT 0,
 approvals INTEGER DEFAULT 0,denials INTEGER DEFAULT 0,input_tokens INTEGER,output_tokens INTEGER,
 prompt_ref TEXT,prompt_hash TEXT,answer_ref TEXT,answer_hash TEXT,UNIQUE(session_id,seq));
CREATE INDEX IF NOT EXISTS code_turn_session ON code_turns(session_id);
COMMIT;
