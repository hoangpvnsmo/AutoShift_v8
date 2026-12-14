"""Year-scoped display identities. Contact details never enter the solver."""

import re


def seed(conn, year, employees):
    conn.executemany(
        "INSERT OR IGNORE INTO employee_profiles(year,employee_id,name) VALUES(?,?,?)",
        ((year, int(pid), name) for pid, name in employees.items()),
    )


def load_profiles(conn, year):
    return {
        r["employee_id"]: dict(r)
        for r in conn.execute(
            "SELECT employee_id,name,email,job_title,notify_all_swaps,standalone FROM employee_profiles WHERE year=?",
            (year,),
        )
    }


def swap_recipients(conn, year, affected, directory=None):
    """Resolve one email per address for a committed official change."""
    return sorted(
        {
            row["email"].lower()
            for pid, row in (
                directory if directory is not None else load_profiles(conn, year)
            ).items()
            if row["email"] and (pid in affected or row["notify_all_swaps"])
        }
    )


def apply_names(conn, year, ctx):
    for pid, name in conn.execute(
        "SELECT employee_id,name FROM employee_profiles WHERE year=?", (year,)
    ):
        if pid in ctx.employees:
            ctx.employees[pid] = name
    return ctx


def save_profile(
    conn,
    year,
    pid,
    name,
    email,
    original,
    *,
    job_title=None,
    notify=None,
    standalone=False,
):
    name = name.strip()
    if not name:
        raise ValueError("Cần nhập họ và tên.")
    old = load_profiles(conn, year).get(pid, {})
    if standalone and old and not old["standalone"]:
        raise ValueError(
            "ID này đang chờ thêm vào lịch. Hãy kiểm tra thay đổi chờ Replan."
        )
    email = old.get("email", "") if email is None else email.strip()
    title = old.get("job_title", "") if job_title is None else job_title.strip()
    notify = bool(old.get("notify_all_swaps")) if notify is None else notify
    if notify and not email:
        raise ValueError("Cần nhập email để nhận tất cả thông báo đổi ca.")
    if email:
        local, _, domain = email.partition("@")
        if (
            len(local) > 64
            or not re.fullmatch(r"[A-Za-z0-9_+%.-]+", local)
            or local.startswith(".")
            or local.endswith(".")
            or ".." in local
            or "." not in domain
            or not all(
                re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", s)
                for s in domain.split(".")
            )
        ):
            raise ValueError("Địa chỉ email không hợp lệ.")
    if (
        old.get("name", original),
        old.get("email", ""),
        old.get("job_title", ""),
        bool(old.get("notify_all_swaps")),
    ) == (name, email, title, notify):
        return False
    conn.execute(
        """INSERT INTO employee_profiles(year,employee_id,name,email,job_title,notify_all_swaps,standalone) VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(year,employee_id) DO UPDATE SET name=excluded.name,email=excluded.email,
        job_title=excluded.job_title,notify_all_swaps=excluded.notify_all_swaps""",
        (year, pid, name, email, title, notify, standalone),
    )
    return True
