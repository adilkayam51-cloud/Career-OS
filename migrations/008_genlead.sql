CREATE SCHEMA IF NOT EXISTS genlead;
CREATE TABLE IF NOT EXISTS genlead.runs (
 id text PRIMARY KEY,
 geo_target integer NOT NULL CHECK(geo_target>=0),
 remote_target integer NOT NULL CHECK(remote_target>=0),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(geo_target+remote_target>0)
);
CREATE TABLE IF NOT EXISTS genlead.batches (
 run_id text REFERENCES genlead.runs(id),
 batch_id text, query_text text NOT NULL,
 completed_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(run_id,batch_id)
);
CREATE TABLE IF NOT EXISTS genlead.contacts (
 run_id text REFERENCES genlead.runs(id), email text,
 employer text NOT NULL,
 lane text NOT NULL CHECK(lane IN ('geo','remote')),
 evidence jsonb NOT NULL,
 status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','verified','rejected')),
 reason text, created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(run_id,email)
);
CREATE UNIQUE INDEX IF NOT EXISTS gl_verified_email ON genlead.contacts(email) WHERE status='verified';
CREATE UNIQUE INDEX IF NOT EXISTS gl_verified_employer ON genlead.contacts(employer) WHERE status='verified';
CREATE INDEX IF NOT EXISTS gl_pending ON genlead.contacts(run_id,created_at) WHERE status='pending';
