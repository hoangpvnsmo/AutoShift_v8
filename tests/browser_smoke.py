"""Real isolated browser, API, SQLite, subprocess solver and UI. Run after npm build."""

import os, sys, threading, time, tempfile, socket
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
            page.goto(base + "/#settings")
            page.locator("ol.objective-list").wait_for()
            page.locator(".input-body input[type=date]").fill("2027-01-11")
            page.get_by_text("Thêm dòng", exact=True).click()
            with page.expect_response("**/priority-inputs") as saved:
                page.get_by_text("Lưu dữ liệu năm", exact=True).click()
            assert saved.value.ok
            while page.locator("ol.objective-list li").count():
                page.locator('button[aria-label="Bỏ mục tiêu"]').last.click()
            page.locator('select[aria-label="Mục tiêu cần thêm"]').select_option(
                "ANNOUNCED_KEEP"
            )
            page.locator(".objective-list + .toolbar button").click()
            with page.expect_response("**/config/repair") as stored:
                page.get_by_text("Lưu cấu hình", exact=True).click()
            assert stored.value.ok
            page.reload()
            page.locator("ol.objective-list").get_by_text("ANNOUNCED_KEEP").wait_for()
            page.goto(base + "/#monthly")
            page.get_by_text("Chạy repair", exact=True).click()
            with page.expect_response(
                lambda response: (
                    response.url.endswith("/jobs") and response.request.method == "POST"
                )
            ) as job:
                page.get_by_text("Bắt đầu repair", exact=True).click()
            assert job.value.ok, job.value.text()
            jid = job.value.json()["id"]
            for _ in range(120):
                detail = page.request.get(base + f"/api/jobs/{jid}").json()
                if detail["status"] not in ("queued", "running"):
                    break
                time.sleep(0.5)
            assert detail["status"] == "succeeded", detail["log"][-700:]
            assert detail["report"]["stages"][0]["name"] == "ANNOUNCED_KEEP"
            assert page.request.get(base + f"/api/jobs/{jid}/audit").json()["inputs"][
                "announced_days"
            ] == ["2027-01-11"]
            page.locator(".job-banner").get_by_text("Xem kết quả", exact=True).click()
            page.locator("details.objective-report summary").first.click()
            page.locator("details.objective-report table").first.wait_for()
            print(
                "Browser -> saved ORDER -> worker -> validated schedule -> score table PASS",
                errors,
            )
            assert not errors
            page.goto(base + "/#settings")
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator(".input-body").wait_for()
            print("Mobile width", page.evaluate("document.documentElement.scrollWidth"))
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            # Exercise the real form and API in this isolated DB. The long
            # solve itself is checked independently in run_midyear_staffing.py.
            from datetime import date

            if date.today().isoformat() <= "2027-07-01":
                page.set_viewport_size({"width": 1360, "height": 880})
                page.goto(base + "/#annual")
                page.get_by_text("Lập lại kế hoạch năm", exact=True).first.click()
                page.get_by_placeholder("Giữ định biên hiện tại").fill("4")
                page.locator('input[type="date"]:visible').last.fill("2027-07-01")
                with page.expect_response(
                    lambda r: r.url.endswith("/api/jobs") and r.request.method == "POST"
                ) as submitted:
                    page.get_by_role("button", name="Bắt đầu", exact=True).click()
                res = submitted.value
                assert res.ok, res.text()
                assert res.request.post_data_json["staff_per_shift"] == 4
                assert res.request.post_data_json["effective_from"] == "2027-07-01"
                response = page.request.post(
                    base + f"/api/jobs/{res.json()['id']}/cancel",
                    headers={"x-csrf-token": res.request.headers["x-csrf-token"]},
                )
                assert response.ok
                assert not errors, errors
                print("July headcount form passed and isolated job cancelled")

        except Exception:
            print(errors, page.locator("body").inner_text()[:700])
            raise
        finally:
            browser.close()
            server.should_exit = True
            thread.join(5)


if __name__ == "__main__":
    run()
