BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS schema_versions(version INTEGER PRIMARY KEY, applied_at TEXT, checksum TEXT);
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, name TEXT, root_path TEXT, policy_id TEXT);
INSERT OR IGNORE INTO projects VALUES ('general','General','artifacts','default');
CREATE TABLE IF NOT EXISTS tasks(
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id), objective_ref TEXT NOT NULL, objective_hash TEXT NOT NULL,
 mode TEXT NOT NULL, status TEXT NOT NULL, policy_snapshot TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, spent_ms INTEGER DEFAULT 0, cancel_requested INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS attempts(
 id TEXT PRIMARY KEY,task_id TEXT NOT NULL REFERENCES tasks(id),adapter_id TEXT NOT NULL,status TEXT NOT NULL,
 process_id INTEGER,process_created_at TEXT,session_ref TEXT,started_at TEXT,ended_at TEXT,model TEXT,reason TEXT);
CREATE INDEX IF NOT EXISTS attempt_task ON attempts(task_id);
CREATE TABLE IF NOT EXISTS checkpoints(
 id TEXT PRIMARY KEY,task_id TEXT REFERENCES tasks(id),attempt_id TEXT REFERENCES attempts(id),
 sequence INTEGER,state_ref TEXT,artifact_hash TEXT,created_at TEXT,UNIQUE(task_id,sequence));
CREATE TABLE IF NOT EXISTS events(
 id TEXT PRIMARY KEY,task_id TEXT REFERENCES tasks(id),sequence INTEGER,event_type TEXT NOT NULL,timestamp TEXT NOT NULL,
 actor TEXT NOT NULL,payload_json TEXT NOT NULL,schema_version INTEGER NOT NULL,UNIQUE(task_id,sequence));
CREATE TABLE IF NOT EXISTS effects(
 id TEXT PRIMARY KEY,attempt_id TEXT UNIQUE REFERENCES attempts(id),idempotency_key TEXT UNIQUE NOT NULL,
 effect_class TEXT NOT NULL,status TEXT NOT NULL,evidence_ref TEXT);
CREATE TABLE IF NOT EXISTS capabilities(
 id TEXT PRIMARY KEY,type TEXT NOT NULL,name TEXT NOT NULL,version TEXT,source TEXT,fingerprint TEXT,
 eligibility TEXT,metadata_json TEXT);
CREATE TABLE IF NOT EXISTS provider_health(
 provider_id TEXT PRIMARY KEY,quota_pool_id TEXT,state TEXT,reason TEXT,retry_after REAL,observed_at TEXT);
CREATE TABLE IF NOT EXISTS resource_leases(
 id TEXT PRIMARY KEY,task_id TEXT REFERENCES tasks(id),resource TEXT,owner_pid INTEGER,owner_started_at TEXT,
 acquired_at TEXT,status TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS active_resource ON resource_leases(resource) WHERE status='held';
CREATE TABLE IF NOT EXISTS verifications(
 id TEXT PRIMARY KEY,task_id TEXT REFERENCES tasks(id),attempt_id TEXT REFERENCES attempts(id),
 check_type TEXT,result TEXT,evidence_ref TEXT,timestamp TEXT);
CREATE TABLE IF NOT EXISTS measurements(
 id TEXT PRIMARY KEY,capability_id TEXT,task_class TEXT,success INTEGER,duration_ms INTEGER,
 tokens INTEGER,peak_ram INTEGER,peak_vram INTEGER,attempt_id TEXT UNIQUE REFERENCES attempts(id));
CREATE TABLE IF NOT EXISTS approvals(
 id TEXT PRIMARY KEY,task_id TEXT REFERENCES tasks(id),operation TEXT,scope_hash TEXT,decision TEXT,decided_at TEXT);
COMMIT;
