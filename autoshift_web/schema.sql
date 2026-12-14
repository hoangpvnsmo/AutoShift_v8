PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS web_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 name TEXT NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','employee','viewer')),
 employee_id INTEGER, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 csrf TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS years (
 year INTEGER PRIMARY KEY, context_json TEXT NOT NULL,
 base_revision_id INTEGER, current_revision_id INTEGER,
 generation INTEGER NOT NULL DEFAULT 0, demo INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS employee_profiles (
 year INTEGER NOT NULL REFERENCES years(year) ON DELETE CASCADE,
 employee_id INTEGER NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '',
 job_title TEXT NOT NULL DEFAULT '', notify_all_swaps INTEGER NOT NULL DEFAULT 0,
 standalone INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(year, employee_id)
);
CREATE TABLE IF NOT EXISTS month_versions (
 id INTEGER PRIMARY KEY, month TEXT NOT NULL, digest TEXT NOT NULL,
 schedule_json TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT NOT NULL,
 UNIQUE(month,digest)
);
CREATE TABLE IF NOT EXISTS month_records (
 id INTEGER PRIMARY KEY, month TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('approved','official')),
 version_id INTEGER NOT NULL REFERENCES month_versions(id),
 approved_version_id INTEGER REFERENCES month_versions(id),
 replaces_id INTEGER REFERENCES month_records(id),
 created_at TEXT NOT NULL, created_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
 filename TEXT, file_digest TEXT, file_data BLOB,
 display_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS month_records_month ON month_records(month,id);
CREATE TABLE IF NOT EXISTS year_revisions (
 id INTEGER PRIMARY KEY, year INTEGER NOT NULL REFERENCES years(year),
 parent_id INTEGER REFERENCES year_revisions(id), workflow TEXT NOT NULL,
 name TEXT NOT NULL, created_at TEXT NOT NULL, created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revision_months (
 revision_id INTEGER NOT NULL REFERENCES year_revisions(id), month TEXT NOT NULL,
 version_id INTEGER NOT NULL REFERENCES month_versions(id), PRIMARY KEY(revision_id,month)
);
CREATE TABLE IF NOT EXISTS month_states (
 month TEXT PRIMARY KEY, draft_id INTEGER REFERENCES month_versions(id),
 draft_source_id INTEGER REFERENCES month_versions(id), draft_job_id INTEGER,
 published_id INTEGER REFERENCES month_versions(id), approved_id INTEGER REFERENCES month_versions(id),
 execution_id INTEGER REFERENCES month_versions(id), visible_id INTEGER REFERENCES month_versions(id),
 official_record_id INTEGER REFERENCES month_records(id),
 visible_kind TEXT NOT NULL DEFAULT 'year', visible_status TEXT NOT NULL DEFAULT 'planned',
 repair_status TEXT NOT NULL DEFAULT 'draft', request_generation INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS registrations (
 month TEXT NOT NULL, day TEXT NOT NULL, employee_id INTEGER NOT NULL,
 code TEXT CHECK(code IN ('BKD','CT','DT','OFF') OR code IS NULL),
 updated_by TEXT NOT NULL, PRIMARY KEY(day,employee_id)
);
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY, workflow TEXT NOT NULL, year INTEGER NOT NULL, month TEXT,
 status TEXT NOT NULL, actor TEXT NOT NULL, created_at TEXT NOT NULL,
 finished_at TEXT, log TEXT NOT NULL DEFAULT '', request_json TEXT NOT NULL,
 source_generation INTEGER NOT NULL, request_generation INTEGER NOT NULL DEFAULT 0,
 source_months_json TEXT NOT NULL DEFAULT '{}',
 result_id INTEGER, result_context_patch TEXT NOT NULL DEFAULT '{}',
 report_json TEXT NOT NULL DEFAULT '{}', applied INTEGER NOT NULL DEFAULT 0, pid INTEGER
);
CREATE TABLE IF NOT EXISTS settings (workflow TEXT PRIMARY KEY, payload_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS personnel_changes (
 id INTEGER PRIMARY KEY, year INTEGER NOT NULL, effective_from TEXT NOT NULL,
 employee_id INTEGER NOT NULL, payload_json TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'pending', created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extra_tasks (
 id INTEGER PRIMARY KEY, year INTEGER NOT NULL, employee_id INTEGER NOT NULL,
 day TEXT NOT NULL, minutes INTEGER NOT NULL CHECK(minutes>0), description TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('draft','confirmed','cancelled')), created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, month TEXT, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS swap_requests (
 id INTEGER PRIMARY KEY, month TEXT NOT NULL, day TEXT NOT NULL,
 first_employee INTEGER NOT NULL, second_employee INTEGER NOT NULL,
 source_version_id INTEGER NOT NULL REFERENCES month_versions(id),
 status TEXT NOT NULL DEFAULT 'pending', created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS immutable_month_update BEFORE UPDATE ON month_versions
 BEGIN SELECT RAISE(ABORT,'immutable month version'); END;
-- Deletion is reserved for the explicit, confirmed clear-year transaction.
CREATE TRIGGER IF NOT EXISTS immutable_revision_update BEFORE UPDATE ON year_revisions
 BEGIN SELECT RAISE(ABORT,'immutable year revision'); END;
CREATE TRIGGER IF NOT EXISTS immutable_month_record_update BEFORE UPDATE ON month_records
 BEGIN SELECT RAISE(ABORT,'immutable month record'); END;

CREATE TABLE IF NOT EXISTS priority_inputs (
 year INTEGER PRIMARY KEY REFERENCES years(year),
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_audits (
 job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
 audit_json TEXT NOT NULL
);

-- Publication pointers never participate in Store.compose.
CREATE TABLE IF NOT EXISTS operation_months (
 month TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0, epoch INTEGER NOT NULL DEFAULT 0,
 is_open INTEGER NOT NULL DEFAULT 0, deadline TEXT, source_job INTEGER, applied_generation INTEGER,
 proposal INTEGER REFERENCES month_versions(id),
 proposal_baseline INTEGER REFERENCES month_versions(id),
 proposal_changes_json TEXT NOT NULL DEFAULT '{}',
 official_changes_json TEXT NOT NULL DEFAULT '{}',
 baseline INTEGER REFERENCES month_versions(id),
 current INTEGER REFERENCES month_versions(id),
 rollback_json TEXT, imported INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS operation_events (
 id INTEGER PRIMARY KEY, month TEXT NOT NULL, channel TEXT NOT NULL, epoch INTEGER NOT NULL,
 action TEXT NOT NULL, actor TEXT NOT NULL, stamp TEXT NOT NULL,
 before_id INTEGER REFERENCES month_versions(id), after_id INTEGER REFERENCES month_versions(id),
 changes TEXT NOT NULL, filename TEXT, file_data BLOB
);
CREATE INDEX IF NOT EXISTS operation_history ON operation_events(month,channel,id);
CREATE TABLE IF NOT EXISTS operation_requests (
 id INTEGER PRIMARY KEY, month TEXT NOT NULL, channel TEXT NOT NULL, revision INTEGER NOT NULL,
 actor TEXT NOT NULL, stamp TEXT NOT NULL, changes TEXT NOT NULL,
 waiting TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
);

CREATE TABLE IF NOT EXISTS mail_outbox (
 event_id INTEGER PRIMARY KEY REFERENCES operation_events(id) ON DELETE CASCADE,
 recipients TEXT NOT NULL, remaining TEXT NOT NULL, names TEXT NOT NULL,
 status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 next_attempt_at INTEGER NOT NULL DEFAULT 0, sent_at TEXT, last_error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS mail_due ON mail_outbox(status,next_attempt_at);
