"""Parse a leadership workbook. Operational checks run on the parsed roster."""

import re
from calendar import monthrange
from datetime import date, datetime
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

from ..operations.codes import CODES, DOUBLE

MAX_FILE_BYTES = 5 * 1024 * 1024


def read_schedule(content, filename, month, reference):
    """Read IDs/dates/codes only; staffing, rest, permissions and quotas are not checked."""
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Chọn file .xlsx đã xuất từ web.")
    if not content or len(content) > MAX_FILE_BYTES:
        raise ValueError("File Excel phải có dung lượng tối đa 5 MB.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            if sum(e.file_size for e in archive.infolist()) > 30 * 1024 * 1024:
                raise ValueError("File Excel quá lớn để đọc.")
        book = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except (BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ValueError("Không đọc được file Excel .xlsx.") from exc
    try:
        candidates = [
            s for s in book if s.title == month or month in str(s.cell(1, 1).value)
        ]
        if len(candidates) != 1:
            raise ValueError(f"File cần có đúng một bảng lịch tháng {month}.")
        sheet = candidates[0]
        if sheet.max_row > 2000 or sheet.max_column > 200:
            raise ValueError("Bảng lịch quá lớn hoặc không đúng mẫu xuất từ web.")
        header = next(
            (
                row
                for row in sheet.iter_rows(max_row=5)
                if str(row[0].value).strip().upper() == "ID"
            ),
            None,
        )
        if header is None:
            raise ValueError("Không tìm thấy cột ID trong file Excel.")
        header_row = header[0].row
        year, number = map(int, month.split("-"))
        count = monthrange(year, number)[1]
        columns = {}
        for col, cell in enumerate(header[2:], start=3):
            value = cell.value
            if isinstance(value, (date, datetime)):
                if value.strftime("%Y-%m") != month:
                    raise ValueError("Cột ngày trong file không thuộc tháng đã chọn.")
                day = value.day
            else:
                text = str(value or "").strip().split("\n")[0]
                if not re.fullmatch(r"\d{1,2}", text):
                    continue
                day = int(text)
            if not 1 <= day <= count or day in columns:
                raise ValueError("Cột ngày bị trùng hoặc không đúng tháng.")
            columns[day] = col
        if set(columns) != set(range(1, count + 1)):
            raise ValueError("File cần có đủ các cột ngày của tháng.")
        expected = {i for row in reference.values() for i in row}
        seen = set()
        schedule = {d: {} for d in reference}
        for row in sheet.iter_rows(min_row=header_row + 1):
            value = row[0].value
            if value is None or str(value).strip() == "":
                continue  # Check rows and notes are not schedule rows.
            try:
                if isinstance(value, bool) or float(value) != int(value):
                    raise ValueError()
                employee = int(value)
            except (ValueError, TypeError, OverflowError) as exc:
                raise ValueError(f"ID tại dòng {row[0].row} không hợp lệ.") from exc
            if employee not in expected or employee in seen:
                raise ValueError(
                    f"ID {employee} bị trùng hoặc không có trong lịch dự kiến."
                )
            seen.add(employee)
            for day, col in columns.items():
                cell = row[col - 1]
                if cell.data_type == "f":
                    raise ValueError(
                        f"Ô {cell.coordinate} cần là mã ca, không dùng công thức."
                    )
                code = cell.value
                if code is None or str(code).strip() == "":
                    code = "OFF"
                elif code == 1.3:  # Excel using a decimal comma on pasted values
                    code = DOUBLE
                elif not isinstance(code, bool) and code in (1, 2, 3):
                    code = str(int(code))
                else:
                    code = str(code).strip().upper().replace("Đ", "D")
                if code == "1, 3":
                    code = DOUBLE
                if code not in CODES:
                    raise ValueError(f"Mã ca tại ô {cell.coordinate} không đọc được.")
                d = f"{month}-{day:02}"
                if employee in reference[d]:
                    schedule[d][employee] = code
                elif code != "OFF":
                    raise ValueError(
                        f"ID {employee} không có ô lịch ngày {d} trong bản dự kiến."
                    )
        if seen != expected:
            raise ValueError("File thiếu dòng điều độ viên so với lịch dự kiến.")
        return schedule
    finally:
        book.close()
