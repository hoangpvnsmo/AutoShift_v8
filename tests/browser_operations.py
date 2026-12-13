"""Real isolated browser, API, SQLite, subprocess solver and UI. Run after npm build."""

import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from autoshift_web.api import create_app


def run():
    with (
        tempfile.TemporaryDirectory() as temp,
        socket.socket() as sock,
        sync_playwright() as playwright,
    ):
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(create_app(Path(temp) / "ui.db"), log_level="warning")
        )
        thread = threading.Thread(
            target=server.run, kwargs=dict(sockets=[sock]), daemon=True
        )
        thread.start()
        browser = playwright.chromium.launch(
            channel=os.getenv("CHROME_CHANNEL", "chrome"), headless=True
        )
        page = browser.new_page(viewport={"width": 1360, "height": 880})
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on(
            "response",
            lambda response: (
                errors.append((response.url, response.status))
                if response.status >= 400 and not response.url.endswith("/auth/me")
                else None
            ),
        )
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.1)
            page.goto(base)
            page.locator("input[autocomplete=name]").fill("UI test")
            page.locator("input[autocomplete=username]").fill("uitest")
            page.locator("input[type=password]").fill("test-only-123456")
            page.locator(".auth-submit").click()
            page.locator(".app-shell").wait_for()
            page.get_by_text("Tháng này chưa được công bố lịch chính thức.").wait_for()

            def button(label):
                return page.get_by_role("button", name=label, exact=True)

            def cell(i, day):
                return page.locator(
                    f".schedule-table button[aria-label^='Demo {i:02}, 2027-01-{day:02},']"
                )

            def snapshot(name):
                if os.getenv("AUTOSHIFT_UI_SCREENSHOTS"):
                    page.screenshot(path=str(ROOT / ".tools" / f"{name}.png"))

            def collapse_menu():
                button("Thu gọn menu").click()
                page.wait_for_function(
                    "document.querySelector('.workspace').getBoundingClientRect().left === 0 && "
                    "document.querySelector('.sidebar').getBoundingClientRect().right <= 0"
                )
                assert page.locator("#main-sidebar").evaluate("e=>e.inert")

            def expand_menu():
                button("Mở menu").click()
                page.wait_for_function(
                    "document.querySelector('.workspace').getBoundingClientRect().left === "
                    "document.querySelector('.sidebar').offsetWidth"
                )

            button("Lịch dự kiến").click()
            table = page.locator(".schedule-scroll")
            table.wait_for()
            assert "Điều độ viên" in table.locator("thead .name-col").first.inner_text()
            groups = table.locator(".group-row").all_inner_texts()
            assert any("ĐI CA TOÀN PHẦN" in row for row in groups)
            assert any("ĐI CA BÁN PHẦN" in row for row in groups)
            button("Điều độ viên").click()
            page.get_by_label("Lọc vai trò").wait_for()
            roles = (
                page.get_by_label("Lọc vai trò").locator("option").all_text_contents()
            )
            assert "Đi ca toàn phần" in roles and "Đi ca bán phần" in roles
            button("Lịch dự kiến").click()
            width = table.evaluate("e=>e.clientWidth")
            collapse_menu()
            assert table.evaluate("e=>e.clientWidth") > width
            page.reload()
            button("Mở menu").wait_for()
            table.wait_for()
            assert table.evaluate("e=>e.clientWidth") > width
            page.goto(base + "/#monthly")
            button("Chạy repair").wait_for()
            button("Mở menu").wait_for()
            page.goto(base + "/#proposed")
            table.wait_for()
            expand_menu()
            button("Quản lý đăng ký").click()
            page.locator("dialog label").filter(has_text="2027-02").click()
            button("Mở đăng ký").click()
            page.get_by_text("Đang mở đăng ký", exact=False).first.wait_for()
            cell(7, 12).click()
            page.locator("dialog button").filter(has_text="Công tác").click()
            assert page.locator("dialog button.primary").last.is_disabled()
            page.locator('dialog input[placeholder="Nhập nội dung đăng ký"]').fill(
                "Họp tháng"
            )
            page.locator("dialog button.primary").last.click()
            page.locator("dialog").wait_for(state="hidden")
            page.locator('[title*="Họp tháng"]').first.wait_for()
            snapshot("proposed")
            button("Kế hoạch tháng").click()
            page.locator(".repair-registrations").wait_for()
            assert not page.locator(".registration-table").count()
            assert "Họp tháng" in cell(7, 12).get_attribute("title")
            assert cell(7, 12).locator(".new-code").inner_text() == "CT"
            cell(7, 12).click()
            page.get_by_text("Họp tháng", exact=True).wait_for()
            assert not page.locator("dialog input").count()
            button("Đóng").click()
            button("Xem chi tiết").click()
            page.locator(".registration-table").get_by_text(
                "Họp tháng", exact=True
            ).wait_for()
            button("Đóng").click()
            assert not page.locator(".repair-total").count()
            snapshot("repair-source")
            from autoshift_web.config import defaults

            settings = defaults("repair")
            settings["parameters"].update(
                stage_seconds=2, workers=2, hard_seconds=10, time_limit=42
            )
            settings["order"] = ["STABILITY"]
            token = page.request.get(base + "/api/auth/me").json()["csrf"]
            assert page.request.put(
                base + "/api/config/repair",
                data=settings,
                headers={"x-csrf-token": token},
            ).ok
            button("Chạy repair").click()
            button("Bắt đầu repair").click()
            button("Công bố tạm").wait_for(timeout=68000)
            grid = page.locator(".schedule-table")
            grid.locator(".repair-total").first.wait_for()
            repair = page.request.get(base + "/api/months/2027-01?view=planning").json()
            for field, selector in [
                ("before", ".total-before"),
                ("schedule", ".total-after"),
            ]:
                shown = grid.locator("tbody tr:has(td.id-col)").evaluate_all(
                    "(rows,selector)=>Object.fromEntries(rows.map(r=>[r.cells[0].innerText.trim(),Array.from(r.querySelectorAll(selector),c=>Number(c.textContent))]))",
                    selector,
                )
                for person in repair["employees"]:
                    pid = str(person["id"])
                    codes = [repair[field][d["date"]].get(pid) for d in repair["days"]]
                    work = {"1", "2", "3", "CT", "DT"}
                    if person["role"] == "ADMIN":
                        work.add("T")
                    expected = [
                        sum(c in work for c in codes),
                        *[codes.count(str(n)) for n in (1, 2, 3)],
                        sum(
                            d["holiday"] is not None and c in ("1", "2", "3")
                            for d, c in zip(repair["days"], codes)
                        ),
                    ]
                    assert shown[pid] == expected, (pid, field, shown[pid], expected)
            assert grid.locator(".total-changed").count() > 0
            page.locator(".schedule-scroll").evaluate("(e)=>e.scrollLeft=e.scrollWidth")
            snapshot("repair-totals")
            page.set_viewport_size({"width": 390, "height": 844})
            button("Mở rộng bảng lịch").click()
            assert not page.locator(".job-banner").is_visible()
            assert page.locator(".schedule-scroll").is_visible()
            button("Thu nhỏ bảng lịch").click()
            page.set_viewport_size({"width": 1360, "height": 880})
            page.wait_for_function(
                "document.querySelector('.workspace').getBoundingClientRect().left === document.querySelector('.sidebar').offsetWidth"
            )
            collapse_menu()
            page.set_viewport_size({"width": 1600, "height": 1000})
            snapshot("menu-collapsed")
            page.set_viewport_size({"width": 1360, "height": 880})
            expand_menu()
            print("Before/after totals verified for", len(shown), "people")
            result = page.request.post(
                base + "/api/accounts",
                data=dict(
                    username="newstaff",
                    password="employee-test-1234",
                    employee_id=1,
                    name="Test Staff",
                    role="employee",
                ),
                headers={"x-csrf-token": token},
            )
            assert result.ok, result.text()
            employee = browser.new_page(
                viewport={"width": 1360, "height": 880}, has_touch=True
            )
            employee.set_default_timeout(16000)
            employee.on("pageerror", lambda exc: errors.append(str(exc)))
            employee.goto(base)
            employee.locator("input[autocomplete=username]").fill("newstaff")
            employee.locator("input[type=password]").fill("employee-test-1234")
            employee.locator(".auth-submit").click()
            employee.get_by_text(
                "Tháng này chưa được công bố lịch chính thức."
            ).wait_for()
            assert not employee.get_by_role(
                "button", name="Kế hoạch tháng", exact=True
            ).count()
            employee.get_by_role("button", name="Lịch dự kiến", exact=True).click()
            other = employee.locator(
                '.schedule-table button[aria-label^="Demo 01, 2027-01-13,"]'
            )
            employee.set_viewport_size({"width": 390, "height": 844})
            employee.get_by_role("button", name="Mở rộng bảng lịch").tap()
            other.tap()
            employee.locator("dialog .dialog-footer .primary").tap()
            employee.locator("dialog").wait_for(state="hidden")
            button("Xem đăng ký mới").wait_for()
            assert button("Công bố tạm").is_disabled()
            assert not cell(1, 13).count()
            button("Xem đăng ký mới").click()
            cell(1, 13).get_by_text("BKĐ").wait_for()
            other.click()
            employee.locator("dialog button").filter(has_text="Đào tạo").click()
            employee.locator('dialog input[placeholder="Nhập nội dung đăng ký"]').fill(
                "Lớp nghiệp vụ"
            )
            employee.locator("dialog .dialog-footer .primary").click()
            employee.locator("dialog").wait_for(state="hidden")
            cell(1, 13).get_by_text("ĐT").wait_for()
            assert "Lớp nghiệp vụ" in cell(1, 13).get_attribute("title")
            other.click()
            employee.get_by_role("button", name="Xóa đăng ký", exact=True).click()
            employee.locator("dialog").wait_for(state="hidden")
            cell(1, 13).wait_for(state="detached")
            assert "1 ô" in page.locator(".repair-registrations").inner_text()
            employee.set_viewport_size({"width": 1360, "height": 880})
            employee.get_by_role("button", name="Lịch chính thức", exact=True).click()
            print("Synced staff registration, edit, cancellation and stale Repair")
            button("Chạy repair").click()
            button("Bắt đầu repair").click()
            button("Công bố tạm").wait_for(timeout=68000)
            button("Công bố tạm").click(timeout=68000)
            button("Xác nhận").click()
            button("Nhập lịch lãnh đạo").wait_for()
            with page.expect_download() as dl:
                page.get_by_role("link", name="Xuất Excel").click()
            book = Path(temp) / "edit.xlsx"
            dl.value.save_as(book)
            page.locator("input[type=file]").set_input_files(book)
            page.locator("dialog").wait_for()
            if page.locator("dialog input[type=checkbox]").count():
                page.locator("dialog input[type=checkbox]").check()
            button("Xác nhận").click()
            page.get_by_text("Đã nhập lịch lãnh đạo").wait_for()
            roster = page.request.get(base + "/api/operations/2027-01/proposed").json()[
                "schedule"
            ]
            day, i, j = next(
                (k, i, j)
                for k in range(2, 31)
                for i in range(7, 14)
                for j in range(i + 1, 14)
                if roster[f"2027-01-{k:02}"][str(i)] in ["1", "2", "3"]
                and roster[f"2027-01-{k:02}"][str(j)] in ["1", "2", "3"]
                and roster[f"2027-01-{k:02}"][str(i)]
                != roster[f"2027-01-{k:02}"][str(j)]
                and all(
                    roster[f"2027-01-{k - 1:02}"][str(a)] in ["1", "2", "3"]
                    for a in (i, j)
                )
            )

            def check_totals(channel):
                view = page.request.get(
                    base + "/api/operations/2027-01/" + channel
                ).json()
                table = page.locator(".schedule-table")
                assert table.locator("thead tr").first.locator("th").all_inner_texts()[
                    -5:
                ] == ["Công", "Đêm", "Ngày", "Chiều", "Lễ"]
                totals = table.locator("tbody tr:has(td.id-col)").evaluate_all(
                    "(rows) => Object.fromEntries(rows.map(r => [r.cells[0].innerText.trim(), Array.from(r.cells).slice(-5).map(c=>c.innerText.trim())]))"
                )
                for person in view["employees"]:
                    pid = str(person["id"])
                    entries = [
                        (d, code)
                        for d in view["days"]
                        for code in view["schedule"][d["date"]]
                        .get(pid, "OFF")
                        .split(",")
                    ]
                    expected = [
                        sum(
                            code in {"1", "2", "3", "CT", "DT", "T"}
                            for _, code in entries
                        ),
                        *[
                            sum(code == str(n) for _, code in entries)
                            for n in (1, 2, 3)
                        ],
                        sum(
                            d["holiday"] is not None and code in ("1", "2", "3")
                            for d, code in entries
                        ),
                    ]
                    assert totals[pid] == list(map(str, expected)), (
                        pid,
                        totals[pid],
                        expected,
                    )
                print("Totals OK", channel, len(view["employees"]))

            def exchange_and_check(expected, channel):
                button("Đổi ca").click()
                cell(i, day).click()
                if channel == "official" and not expected:
                    button("Mở rộng bảng lịch").tap()
                    page.set_viewport_size({"width": 852, "height": 393})
                    assert page.locator("td.cell-picked").count() == 1
                cell(j, day).click()
                button("Xem trước · 2 ô").click()
                page.locator("dialog").wait_for()
                if page.locator("dialog input[type=checkbox]").count():
                    page.locator("dialog input[type=checkbox]").check()
                button("Xác nhận").click()
                page.locator("dialog").wait_for(state="hidden")
                page.wait_for_function(
                    f"document.querySelectorAll('td.schedule-changed').length==={expected}"
                )
                manager.wait_for_function(
                    f"document.querySelectorAll('td.schedule-changed').length==={expected}",
                    timeout=17000,
                )
                check_totals(
                    "proposed" if channel == "proposed-swapped" else "official"
                )
                print("Manager received swap", expected)
                if expected:
                    page.reload()
                    page.locator("td.schedule-changed").first.wait_for()
                    assert page.locator("td.schedule-changed").count() == 2
                    assert (
                        page.locator("td.schedule-changed").first.evaluate(
                            "(e)=>getComputedStyle(e).backgroundColor"
                        )
                        == "rgb(255, 242, 204)"
                    )
                    for selector, color in (
                        (".shift-legend .staff-admin", "rgb(233, 243, 251)"),
                        ("tr.staff-admin .name-col", "rgb(233, 243, 251)"),
                        (
                            "tr.staff-admin .day-cell:not(.weekend):not(.schedule-changed)",
                            "rgb(233, 243, 251)",
                        ),
                        (
                            "tr.staff-admin .weekend:not(.schedule-changed)",
                            "rgb(233, 243, 251)",
                        ),
                        ("td.op-check.ok", "rgb(229, 246, 239)"),
                    ):
                        assert (
                            page.locator(selector).first.evaluate(
                                "e=>getComputedStyle(e).backgroundColor"
                            )
                            == color
                        ), selector
                    snapshot(channel)
                    if os.getenv("AUTOSHIFT_UI_SCREENSHOTS"):
                        page.locator(".schedule-scroll").evaluate(
                            "(e)=>e.scrollLeft=e.scrollWidth"
                        )
                        snapshot(channel + "-totals")
                        page.locator(".schedule-scroll").evaluate(
                            "e=>{e.scrollLeft=0;e.scrollTop=e.scrollHeight}"
                        )
                        snapshot(channel + "-checks")
                        page.locator(".schedule-scroll").evaluate("e=>e.scrollTop=0")

            check_totals("proposed")
            # Check independent choices for two pairs, including reversed selection.
            button("Đổi ca").click()
            for n in (2, 3):
                row = roster[f"2027-01-{n:02}"]
                for code in ("1", "3") if n == 2 else ("3", "1"):
                    pid = next(int(k) for k, v in row.items() if v == code)
                    cell(pid, n).click()
            options = page.locator(".swap-options")
            assert options.count() == 2
            for index in (0, 1):
                radios = options.nth(index).get_by_role("radio")
                assert radios.first.is_checked()
                radios.nth(index + 1).check()
            button("Xem trước · 4 ô").click()
            page.locator("dialog .op-changes").wait_for()
            assert page.locator("dialog .op-changes").inner_text().count("1,3") == 2
            page.locator("dialog").get_by_role("button", name="Hủy", exact=True).click()
            off_day = next(
                int(day[-2:]) for day, row in roster.items() if row["7"] == "OFF"
            )
            for code, expected_count in [("CT", 1), ("OFF", 0), ("T", 1), ("OFF", 0)]:
                button("Sửa ô").click()
                cell(7, off_day).click()
                page.locator("dialog select").select_option(code)
                if code == "CT":
                    assert button("Kiểm tra thay đổi").is_disabled()
                    page.get_by_label("Nội dung công tác").fill("Họp giao ban")
                button("Kiểm tra thay đổi").click()
                button("Xác nhận").wait_for()
                if page.locator("dialog input[type=checkbox]").count():
                    page.locator("dialog input[type=checkbox]").check()
                button("Xác nhận").click()
                page.wait_for_function(
                    f"document.querySelectorAll('td.schedule-changed').length==={expected_count}"
                )
                check_totals("proposed")
            manager = page
            page = employee
            button("Lịch dự kiến").click()
            page.get_by_text("Đã đổi so với bản lãnh đạo").wait_for()
            assert not page.locator("td.schedule-changed").count()
            check_totals("proposed")
            exchange_and_check(2, "proposed-swapped")
            assert "Bản lãnh đạo" in cell(i, day).get_attribute("title")
            button("Lịch chính thức").click()
            page.get_by_text("Tháng này chưa được công bố lịch chính thức.").wait_for()
            page = manager
            button("Công bố chính thức").click()
            page.locator("dialog").wait_for()
            if page.locator("dialog input[type=checkbox]").count():
                page.locator("dialog input[type=checkbox]").check()
            button("Xác nhận").click()
            page.wait_for_url("**/#schedule")
            button("Đổi ca").wait_for()
            button("Lịch dự kiến").click()
            button("Thu hồi công bố").wait_for()
            button("Quản lý đăng ký").click()
            page.locator("dialog input[type=checkbox]:disabled").first.wait_for()
            assert (
                page.locator("dialog input[type=checkbox]:disabled:checked").count()
                == 0
            )
            button("Đóng").click()
            button("Lịch chính thức").click()
            button("Đổi ca").wait_for()
            assert page.locator("td.schedule-changed").count() == 0
            page = employee
            button("Đổi ca").wait_for()
            print("Staff auto-received publication")
            for expected in (2, 0):
                if not expected:
                    grid = page.locator(".schedule-scroll")
                    page.set_viewport_size({"width": 390, "height": 844})
                    button("Mở menu").wait_for()
                    page.wait_for_function(
                        "document.querySelector('.workspace').getBoundingClientRect().left === 0"
                    )
                    grid.evaluate("e=>e.scrollTo(0,0)")
                    assert not page.locator(".id-col").first.is_visible()
                    assert not page.locator(".shift-legend").is_visible()
                    snapshot("phone-portrait")
                    button("Chú thích").tap()
                    page.locator(".shift-legend").wait_for()
                    button("Chú thích").tap()
                    page.set_viewport_size({"width": 852, "height": 393})
                    assert grid.evaluate("e=>e.clientWidth===innerWidth")
                    assert page.locator(".sidebar").evaluate("e=>e.inert")
                    grid.evaluate("e=>e.scrollLeft=e.scrollWidth")
                    snapshot("phone-landscape")
                    height = grid.bounding_box()["height"]
                    button("Mở rộng bảng lịch").tap()
                    assert grid.bounding_box()["height"] > height
                    assert grid.evaluate("e=>e.scrollLeft>0")
                    assert page.locator("thead .name-col").bounding_box()["x"] == 0
                    snapshot("phone-expanded")
                    page.set_viewport_size({"width": 390, "height": 844})
                    button("Thu nhỏ bảng lịch").tap()
                    grid.evaluate("e=>e.scrollTo(0,0)")
                exchange_and_check(expected, "official")
            button("Thu nhỏ bảng lịch").tap()
            page.set_viewport_size({"width": 390, "height": 844})
            snapshot("mobile")
            button("Mở menu").click()
            button("Đóng điều hướng").wait_for()
            page.keyboard.press("Escape")
            button("Mở menu").click()
            button("Lịch dự kiến").click()
            button("Mở menu").wait_for()
            page.wait_for_url("**/#proposed")
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            page.set_viewport_size({"width": 1360, "height": 880})
            button("Thu gọn menu").wait_for()
            collapse_menu()
            expand_menu()
            button("Thêm giờ").click()
            button("Nhập thêm giờ").wait_for()
            page.reload()
            button("Nhập thêm giờ").click()
            assert not page.locator("dialog select").count()
            page.get_by_label("Thời lượng (giờ)").fill("1,5")
            page.get_by_label("Nội dung công việc").fill("Bàn giao ca thử nghiệm")
            button("Lưu thêm giờ").click()
            page.get_by_text("Đã ghi nhận 1,5 giờ", exact=True).wait_for()
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            page.wait_for_function(
                "document.querySelector('.sidebar').getBoundingClientRect().right <= 0 && document.querySelector('.workspace').getBoundingClientRect().left === 0"
            )
            assert page.locator(".table-scroll").first.evaluate(
                "e=>e.scrollWidth <= e.clientWidth"
            )
            snapshot("employee-hours")
            page = manager
            button("Thêm giờ").click()
            page.get_by_text("Bàn giao ca thử nghiệm").wait_for()
            button("Nhập thêm giờ").click()
            page.locator("dialog select").select_option("17")
            page.get_by_label("Thời lượng (giờ)").fill("2.25")
            page.get_by_label("Nội dung công việc").fill("Hỗ trợ vận hành")
            button("Lưu thêm giờ").click()
            page.get_by_text("Hỗ trợ vận hành").wait_for()
            page.get_by_label("Lọc điều độ viên").select_option("17")
            page.get_by_text("Đã ghi nhận 2,25 giờ", exact=True).wait_for()
            assert not page.get_by_text("Bàn giao ca thử nghiệm").count()
            page.get_by_label("Lọc tháng công việc").select_option("2027-02")
            page.get_by_text("Đã ghi nhận 0 giờ", exact=True).wait_for()
            button("Xóa lọc").click()
            page.get_by_label("Chỉ hiện người có giờ làm thêm ngoài ca").check()
            page.get_by_text("Đã ghi nhận 3,75 giờ", exact=True).wait_for()
            assert page.locator("table").last.locator("tbody tr").count() == 2
            snapshot("manager-hours")
            employee.get_by_role("button", name="Làm mới").click()
            employee.get_by_text("Hỗ trợ vận hành").wait_for()
            employee.get_by_label("Chỉ hiện người có giờ làm thêm ngoài ca").check()
            assert (
                employee.locator("table").last.locator("tbody tr").all_inner_texts()
                == page.locator("table").last.locator("tbody tr").all_inner_texts()
            )
            assert not employee.get_by_role("button", name="Hủy", exact=True).count()
            employee.get_by_label("Lọc điều độ viên").select_option("17")
            employee.get_by_text("Đã ghi nhận 2,25 giờ", exact=True).wait_for()
            employee.get_by_role("button", name="Nhập thêm giờ").click()
            assert not employee.locator("dialog select").count()
            employee.get_by_label("Thời lượng (giờ)").fill("0,5")
            employee.get_by_label("Nội dung công việc").fill("Bổ sung ngoài ca")
            employee.get_by_role("button", name="Lưu thêm giờ").click()
            employee.get_by_text("Đã ghi nhận 2 giờ", exact=True).wait_for()
            assert employee.get_by_label("Lọc điều độ viên").input_value() == "1"
            employee.get_by_role("button", name="Xóa lọc").click()
            employee.set_viewport_size({"width": 1360, "height": 880})
            employee.get_by_text("Đã ghi nhận 4,25 giờ", exact=True).wait_for()
            if os.getenv("AUTOSHIFT_UI_SCREENSHOTS"):
                employee.wait_for_function(
                    "document.querySelector('.workspace').getBoundingClientRect().left === "
                    "document.querySelector('.sidebar').offsetWidth"
                )
                employee.screenshot(path=str(ROOT / ".tools" / "overtime-shared.png"))
            page.get_by_role("row").filter(has_text="Hỗ trợ vận hành").get_by_role(
                "button", name="Hủy"
            ).click()
            page.get_by_text("Đã ghi nhận 2 giờ", exact=True).wait_for()
            assert page.locator("table").last.locator("tbody tr").count() == 1
            print("PASS overtime entry, hours, filters and cancellation")
            button("Thống kê").click()
            page.locator(".reports .statistics-table tbody tr").first.wait_for()
            button("Tổng hợp CT và ĐT").click()
            page.locator(".reports tbody button").first.click()
            assert page.get_by_label("Lọc điều độ viên").input_value()
            page.get_by_label("Loại đăng ký").select_option("DT")
            with page.expect_download() as download:
                page.locator(".reports").get_by_role("link", name="Xuất Excel").click()
            assert download.value.suggested_filename.endswith(".xlsx")
            print("PASS annual and official reports, detail filters and Excel")
            button("Cấu hình").click()
            panel = page.locator("form").filter(has_text="Kiểm tra lịch vận hành")
            overlap = panel.get_by_role("combobox", name="Gối ca", exact=True)
            overlap.first.wait_for()
            assert panel.locator("fieldset select").count() == 6
            official = overlap.last.input_value()
            overlap.first.select_option("warn")
            panel.get_by_role("button", name="Lưu quy tắc vận hành").click()
            page.get_by_text("Đã lưu quy tắc vận hành.", exact=True).wait_for()
            page.reload()
            assert overlap.first.input_value() == "warn"
            assert overlap.last.input_value() == official
            print("PASS independent check settings after reload")
            assert not errors, errors
            print(
                "PASS registration, worker, preview, export/import, publication, swap, yellow, revert, mobile"
            )
        except Exception:
            if os.getenv("AUTOSHIFT_UI_SCREENSHOTS"):
                page.screenshot(path=str(ROOT / ".tools" / "error.png"))
            print(errors, page.locator("body").inner_text()[-650:])
            raise
        finally:
            browser.close()
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    run()
