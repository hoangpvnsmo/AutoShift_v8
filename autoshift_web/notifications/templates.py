"""Render the original event, never the latest version of the board."""

from datetime import datetime

from ..store import decode

LABELS = {
    "1": "Ca 1 (Đêm)",
    "2": "Ca 2 (Ngày)",
    "3": "Ca 3 (Chiều)",
    "1,3": "Ca 1,3 (Đêm và Chiều)",
    "OFF": "Nghỉ",
    "DT": "Đào tạo",
    "CT": "Công tác",
    "BKD": "Bất khả dụng",
}


def render(event, link=""):
    names = decode(event["names"])
    lines = []
    for cell in decode(event["changes"]):
        pid = str(cell["employee_id"])
        day = datetime.fromisoformat(cell["day"]).strftime("%d/%m/%Y")
        old, new = cell["old"], cell["code"]
        change = (
            f"{LABELS.get(old, old)} → {LABELS.get(new, new)}"
            if old != new
            else f"{LABELS.get(new, new)} (cập nhật nội dung)"
        )
        lines.append(f"• {day} · {names.get(pid) or '#' + pid} · {change}")
    stamp = datetime.fromisoformat(event["stamp"]).strftime("%H:%M %d/%m/%Y")
    subject = f"[NSMO] {event['action']} · Lịch trực chính thức {event['month']} · #{event['event_id']}"
    return subject, "\n".join(
        [
            "Kính gửi anh/chị,",
            "",
            "Lịch trực chính thức đã thay đổi như sau.",
            "",
            *lines,
            "",
            f"Người thực hiện: {event['actor']}",
            f"Thời gian: {stamp}",
            "",
            f"Xem lịch chính thức: {link}/#schedule"
            if link
            else "Vui lòng xem Lịch chính thức trên AutoShift.",
            "NSMO · Thông báo tự động",
        ]
    )
