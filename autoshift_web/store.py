"""Small SQLite persistence layer. No FastAPI and no scheduling rules."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL_TZ = timezone(timedelta(hours=7))


def now():
    return datetime.now(LOCAL_TZ).isoformat(timespec="seconds")


def encode(value):
    from autoshift.snapshots import json_default

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=json_default,
        allow_nan=False,
    )


def decode(value):
    return json.loads(value)


def roster(value):
    return {d: {int(i): c for i, c in row.items()} for d, row in value.items()}


class Store:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def connection(self, *, write=False):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            )
            conn.execute("BEGIN IMMEDIATE")
            columns = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
            if "source_months_json" not in columns:
                conn.execute(
                    "ALTER TABLE jobs ADD COLUMN source_months_json TEXT NOT NULL DEFAULT '{}'"
                )
            state_columns = {
                r[1] for r in conn.execute("PRAGMA table_info(month_states)")
            }
            if "official_record_id" not in state_columns:
                conn.execute(
                    "ALTER TABLE month_states ADD COLUMN official_record_id INTEGER REFERENCES month_records(id)"
                )
            operation_columns = {
                r[1] for r in conn.execute("PRAGMA table_info(operation_months)")
            }
            for field in ("proposal_changes_json", "official_changes_json"):
                if field not in operation_columns:
                    conn.execute(
                        f"ALTER TABLE operation_months ADD COLUMN {field} TEXT NOT NULL DEFAULT '{{}}'"
                    )
            if "proposal_baseline" not in operation_columns:
                conn.execute(
                    "ALTER TABLE operation_months ADD COLUMN proposal_baseline INTEGER REFERENCES month_versions(id)"
                )
            if "applied_generation" not in operation_columns:
                conn.execute(
                    "ALTER TABLE operation_months ADD COLUMN applied_generation INTEGER"
                )
                conn.execute("""UPDATE operation_months SET applied_generation=(
                    SELECT request_generation FROM jobs WHERE id=source_job)
                    WHERE proposal IS NOT NULL""")
            fields = {r[1] for r in conn.execute("PRAGMA table_info(registrations)")}
            for name in ("note", "updated_at"):
                if name not in fields:
                    conn.execute(
                        f"ALTER TABLE registrations ADD COLUMN {name} TEXT NOT NULL DEFAULT ''"
                    )
            fields = {
                r[1] for r in conn.execute("PRAGMA table_info(employee_profiles)")
            }
            for column, definition in (
                ("job_title", "TEXT NOT NULL DEFAULT ''"),
                ("notify_all_swaps", "INTEGER NOT NULL DEFAULT 0"),
                ("standalone", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if column not in fields:
                    conn.execute(
                        f"ALTER TABLE employee_profiles ADD COLUMN {column} {definition}"
                    )
            old = conn.execute(
                "SELECT value FROM web_meta WHERE key='schema_version'"
            ).fetchone()
            if old and old[0] not in ("1", "2", "3", "4", "5", "6", "7"):
                raise ValueError("Unsupported web database version")
            conn.execute(
                "INSERT INTO web_meta VALUES('schema_version','7') "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
            )
            conn.execute(
                "INSERT INTO month_records(month,kind,version_id,created_at,created_by,note) "
                "SELECT s.month,'approved',s.approved_id,?,'system',? FROM month_states s "
                "WHERE s.approved_id IS NOT NULL AND NOT EXISTS "
                "(SELECT 1 FROM month_records r WHERE r.month=s.month AND r.kind='approved' AND r.version_id=s.approved_id)",
                (now(), "Bản chốt có sẵn trước khi bổ sung lịch sử"),
            )

            if not old or old[0] in ("1", "2"):
                # Legacy leader files were not explicitly published. Stage them
                # for review. Migrate only actual execution schedules as live.
                conn.execute("""
                    INSERT OR IGNORE INTO operation_months(month,proposal,baseline,current,imported,applied_generation)
                    SELECT s.month,coalesce(r.version_id,s.approved_id,s.published_id,s.execution_id),
                           CASE WHEN s.execution_id IS NOT NULL THEN coalesce(s.approved_id,s.execution_id) END,
                           s.execution_id, r.id IS NOT NULL, s.request_generation
                    FROM month_states s LEFT JOIN month_records r ON r.id=s.official_record_id""")
                conn.execute("""UPDATE month_states SET published_id=coalesce(approved_id,published_id),
                    visible_id=coalesce(approved_id,published_id),approved_id=NULL, execution_id=NULL,
                    repair_status=CASE WHEN approved_id IS NOT NULL THEN 'published' ELSE repair_status END,
                    visible_status=CASE WHEN approved_id IS NOT NULL THEN 'published' ELSE visible_status END""")

            # Existing installations already have immutable Repair/import versions.
            # Backfill missing anchors once, including the legacy workbook format.
            conn.execute("""
                UPDATE operation_months AS m SET proposal_baseline=coalesce(
                    CASE WHEN m.imported THEN coalesce(
                        (SELECT e.after_id FROM operation_events e
                         WHERE e.month=m.month AND e.channel='proposed' AND e.filename IS NOT NULL
                         ORDER BY e.id DESC LIMIT 1),
                        (SELECT r.version_id FROM month_states s JOIN month_records r
                         ON r.id=s.official_record_id WHERE s.month=m.month))
                    ELSE (SELECT s.published_id FROM month_states s WHERE s.month=m.month) END,
                    m.proposal)
                WHERE m.proposal IS NOT NULL AND m.proposal_baseline IS NULL""")

            if not old or old[0] in ("1", "2", "3"):
                from .operations.deltas import migrate

                migrate(self, conn)
            if not old or old[0] not in ("5", "6", "7"):
                from .profiles import seed

                for year, raw in conn.execute("SELECT year,context_json FROM years"):
                    seed(conn, year, decode(raw).get("employees", {}))

    @staticmethod
    def one(conn, sql, args=()):
        row = conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    @staticmethod
    def all(conn, sql, args=()):
        return [dict(r) for r in conn.execute(sql, args)]

    def year(self, conn, year):
        result = self.one(conn, "SELECT * FROM years WHERE year=?", (year,))
        if not result:
            raise ValueError("Năm này chưa được khởi tạo.")
        return result

    def state(self, conn, month):
        return self.one(conn, "SELECT * FROM month_states WHERE month=?", (month,)) or {
            "month": month,
            "draft_id": None,
            "draft_source_id": None,
            "draft_job_id": None,
            "published_id": None,
            "approved_id": None,
            "execution_id": None,
            "official_record_id": None,
            "visible_id": None,
            "visible_kind": "year",
            "visible_status": "planned",
            "repair_status": "draft",
            "request_generation": 0,
        }

    def month_map(self, conn, revision_id):
        if not revision_id:
            return {}
        return {
            r["month"]: r["version_id"]
            for r in self.all(
                conn,
                "SELECT month,version_id FROM revision_months WHERE revision_id=?",
                (revision_id,),
            )
        }

    def version(self, conn, version_id):
        row = self.one(conn, "SELECT * FROM month_versions WHERE id=?", (version_id,))
        if not row:
            raise ValueError("Chưa có lịch cho tháng được chọn.")
        return row, roster(decode(row["schedule_json"]))

    def record(self, conn, record_id, *, include_file=False):
        columns = (
            "id,month,kind,version_id,approved_version_id,replaces_id,"
            "created_at,created_by,note,filename,file_digest,display_json"
        )
        if include_file:
            columns += ",file_data"
        row = self.one(
            conn, f"SELECT {columns} FROM month_records WHERE id=?", (record_id,)
        )
        if not row:
            raise ValueError("Không tìm thấy bản lịch đã lưu.")
        return row

    def save_month(self, conn, month, schedule, actor):
        content = encode({d: r for d, r in schedule.items() if d[:7] == month})
        digest = sha256(content.encode()).hexdigest()
        conn.execute(
            "INSERT OR IGNORE INTO month_versions(month,digest,schedule_json,created_at,created_by) "
            "VALUES(?,?,?,?,?)",
            (month, digest, content, now(), actor),
        )
        return conn.execute(
            "SELECT id FROM month_versions WHERE month=? AND digest=?", (month, digest)
        ).fetchone()[0]

    def save_year(self, conn, year, schedule, actor, workflow, name, parent_id=None):
        months = sorted({d[:7] for d in schedule})
        if months != [f"{year}-{m:02}" for m in range(1, 13)]:
            raise ValueError("Lịch năm phải có đủ 12 tháng.")
        rid = conn.execute(
            "INSERT INTO year_revisions(year,parent_id,workflow,name,created_at,created_by) "
            "VALUES(?,?,?,?,?,?)",
            (year, parent_id, workflow, name, now(), actor),
        ).lastrowid
        for month in months:
            vid = self.save_month(conn, month, schedule, actor)
            conn.execute("INSERT INTO revision_months VALUES(?,?,?)", (rid, month, vid))
        return rid

    def compose(self, conn, year, *, operational=True):
        """Compose business input only; display-only schedules never enter here."""
        data = self.year(conn, year)
        mapping = self.month_map(conn, data["current_revision_id"])
        if operational:
            for month in list(mapping):
                state = self.state(conn, month)
                source = state["published_id"]
                if source:
                    mapping[month] = source
        schedule = {}
        for vid in mapping.values():
            schedule.update(self.version(conn, vid)[1])
        return data, mapping, schedule

    def event(self, conn, actor, action, month=None, detail=""):
        conn.execute(
            "INSERT INTO events(created_at,actor,action,month,detail) VALUES(?,?,?,?,?)",
            (now(), actor, action, month, detail),
        )
