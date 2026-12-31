"""Browser end-to-end test of the whole dashboard (Playwright + Chromium).

Usage:  python scripts/ui_smoke.py [base_url] [screenshot_dir]
Needs a running server with the seeded demo app and default passwords. Exercises every page and tab,
restores what it changes, and fails (exit 1) on any page error, console error or HTTP error response.
"""
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
SHOTS = Path(sys.argv[2] if len(sys.argv) > 2 else "ui-screenshots")
SHOTS.mkdir(parents=True, exist_ok=True)
errors: list[str] = []
APP = "Banking API"


def main():
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:  # headless-shell not installed: use full Chromium
            browser = p.chromium.launch(channel="chromium")
        page = browser.new_page(viewport={"width": 1500, "height": 1000}, accept_downloads=True)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text}"))
        page.on("response", lambda r: r.status >= 400 and errors.append(f"http {r.status}: {r.request.method} {r.url}"))
        page.set_default_timeout(20000)
        n = [0]

        def shot(name):
            n[0] += 1
            page.screenshot(path=str(SHOTS / f"{n[0]:02d}-{name}.png"), full_page=True)

        def toast(pattern):
            expect(page.locator(".toast").filter(has_text=re.compile(pattern)).last).to_be_visible()

        def tab(name):
            page.locator(".tabs").get_by_role("link", name=name).click()

        def dialog_confirm(button, typed=None):
            d = page.get_by_role("dialog")
            expect(d).to_be_visible()
            if typed:
                d.get_by_label("confirmation text").fill(typed)
            d.get_by_role("button", name=button, exact=True).click()
            expect(d).to_be_hidden()

        # ---- login + overview
        page.goto(BASE)
        page.get_by_label("Username").fill("admin")
        page.get_by_label("Password").fill("admin123")
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("heading", name="Recovery overview")).to_be_visible()
        page.get_by_role("button", name="Validate all now").click()
        toast("re-validated|queued")
        expect(page.locator(".app-card").filter(has_text=APP)).to_be_visible()
        shot("overview")

        # ---- application: readiness
        page.locator(".app-card").filter(has_text=APP).click()
        expect(page.get_by_role("heading", name=APP)).to_be_visible()
        page.get_by_role("button", name="Run full validation").click()
        toast(r"Validation #\d+: RECOVERY_APPROVABLE")
        expect(page.locator(".app-hero").get_by_text("Recovery approvable")).to_be_visible()
        page.get_by_role("button", name=re.compile("^Backup")).click()  # category filter
        page.get_by_label("check filter").select_option("all")
        expect(page.get_by_text("backup.integrity:database")).to_be_visible()
        shot("readiness")

        # ---- dependencies: graph, inspect node, add + remove an edge
        tab("Dependencies")
        expect(page.locator(".react-flow__node")).to_have_count(5)
        page.locator(".react-flow__node").filter(has_text="Accounts Database").click()
        expect(page.get_by_text("recovery resource")).to_be_visible()
        page.get_by_label("dependency source").select_option("frontend")
        page.get_by_label("dependency target").select_option("payment")
        page.get_by_label("dependency criticality").select_option("optional")
        page.get_by_role("button", name="Add dependency").click()
        toast("Added frontend → payment")
        shot("dependencies")
        row = page.locator("tr").filter(has_text="frontend").filter(has_text="payment")
        row.get_by_role("button", name="Remove").click()
        dialog_confirm("Remove")
        toast("Dependency removed")

        # ---- strategies: edit warm standby so nothing is feasible, then restore
        tab("Strategies")
        expect(page.get_by_text("SELECTED", exact=True)).to_be_visible()
        warm = page.locator(".card").filter(has=page.get_by_role("heading", name="Partial / warm standby"))
        warm.get_by_role("button", name="Edit").click()
        warm.get_by_label("Scale standby up (min)").fill("30")
        warm.get_by_role("button", name="Save & re-validate").click()
        toast("updated; re-validated")
        expect(page.locator(".app-hero").get_by_text("No feasible strategy")).to_be_visible()
        shot("strategies-no-feasible")
        warm = page.locator(".card").filter(has=page.get_by_role("heading", name="Partial / warm standby"))
        warm.get_by_role("button", name="Edit").click()
        warm.get_by_label("Scale standby up (min)").fill("8")
        warm.get_by_role("button", name="Save & re-validate").click()
        toast("updated; re-validated")
        expect(page.locator(".app-hero").get_by_text("Recovery approvable")).to_be_visible()

        # ---- failure simulation + replay
        tab("Failure simulation")
        page.locator(".scenario").filter(has_text="Recovery-cloud capacity shortage").click()
        page.get_by_role("button", name="Run simulation").click()
        toast("NO_FEASIBLE_STRATEGY")
        page.get_by_role("button", name="Replay").first.click()
        expect(page.get_by_text("identical").first).to_be_visible()
        shot("simulation")

        # ---- changes: managed change blocks, restore
        tab("Changes & drift")
        page.get_by_label("change target").select_option("res:auth:recovery")
        page.get_by_role("button", name="Invalidate credential").click()
        toast(r"targeted validation #\d+")
        expect(page.locator(".blocker").first).to_be_visible()
        expect(page.locator(".app-hero").get_by_text("Recovery blocked")).to_be_visible()
        shot("change-triggered")
        page.get_by_role("button", name="Restore credential").click()
        toast(r"targeted validation #\d+")
        expect(page.locator(".app-hero").get_by_text("Recovery approvable")).to_be_visible()
        # out-of-band change + drift scan
        page.get_by_label("change mode").select_option("oob")
        page.get_by_role("button", name="Invalidate credential").click()
        toast("out-of-band")
        page.get_by_role("button", name="Scan for drift now").click()
        toast(r"Drift scan found \d+ change|No drift detected")
        page.get_by_label("change mode").select_option("managed")
        page.get_by_role("button", name="Restore credential").click()
        toast(r"validation #\d+")
        expect(page.locator(".app-hero").get_by_text("Recovery approvable")).to_be_visible()

        # ---- backups
        tab("Backups")
        page.get_by_role("button", name="Take backup now").click()
        toast(r"Backup #\d+ created")
        page.get_by_role("button", name="Verify").first.click()
        toast("valid")
        shot("backups")

        # ---- failover / failback with typed confirmation
        tab("Failover / failback")
        page.get_by_role("button", name="Simulate AWS region outage").click()
        toast("Simulated outage")
        page.get_by_label("Reason / change ticket").fill("UI-TEST region outage")
        page.get_by_role("button", name=re.compile("^Fail over to")).click()
        dialog_confirm("Fail over", typed=APP)
        expect(page.get_by_text("failover completed").first).to_be_visible()
        shot("failover")
        page.get_by_role("button", name="Restore primary").click()
        toast("Primary restored")
        page.get_by_role("button", name=re.compile("^Fail back to")).click()
        dialog_confirm("Fail back", typed=APP)
        expect(page.get_by_text("failback completed").first).to_be_visible()

        # ---- evidence + reports
        tab("Evidence & reports")
        page.get_by_role("button", name="Verify chain integrity").click()
        expect(page.get_by_text(re.compile("chain intact"))).to_be_visible()
        with page.expect_download() as dl:
            page.get_by_role("button", name="PDF").first.click()
        assert dl.value.suggested_filename.endswith(".pdf")
        page.locator("tr.clickable").first.click()
        expect(page.locator(".json")).to_be_visible()
        shot("evidence")

        # ---- research
        tab("Research")
        page.get_by_role("button", name="Run evaluation").click()
        toast("Evaluation complete")
        expect(page.get_by_text("H1 · missed by infra-only monitoring")).to_be_visible()
        shot("research")

        # ---- settings: objectives, add + remove component
        tab("Settings")
        page.get_by_label("Budget (INR/month)").fill("600")
        page.get_by_role("button", name="Save objectives").click()
        toast("Objectives saved")
        page.get_by_label("Budget (INR/month)").fill("500")
        page.get_by_role("button", name="Save objectives").click()
        toast("Objectives saved")
        page.get_by_label("new component key").fill("cache")
        page.get_by_label("new component name").fill("Session cache")
        page.get_by_label("new component type").select_option("storage")
        page.get_by_role("button", name="Add component").click()
        toast("Session cache added")
        shot("settings")
        page.locator("tr").filter(has_text="Session cache").get_by_role("button", name="Remove").click()
        dialog_confirm("Remove component", typed="cache")
        toast("Session cache removed")

        # ---- system & jobs
        page.get_by_role("link", name="System & jobs").click()
        expect(page.get_by_role("heading", name="System & background jobs")).to_be_visible()
        page.get_by_role("button", name="Run drift scan now").click()
        toast("drift scan")
        page.get_by_role("button", name="Verify evidence chain").click()
        expect(page.get_by_text(re.compile(r"intact · \d+ records"))).to_be_visible()
        expect(page.get_by_text("Audit log")).to_be_visible()
        shot("system")

        # ---- users
        page.get_by_role("link", name="Users").click()
        page.get_by_label("new username").fill("uitester")
        page.get_by_label("new user password").fill("uitester123")
        page.get_by_label("new user role").select_option("operator")
        page.get_by_role("button", name="Create user").click()
        toast("Created uitester")
        urow = page.locator("tr").filter(has_text="uitester")
        urow.get_by_role("button", name="Reset password").click()
        d = page.get_by_role("dialog")
        d.get_by_label("New password").fill("uitester456")
        d.get_by_role("button", name="Reset password").click()
        toast("Password reset for uitester")
        shot("users")
        urow.get_by_role("button", name="Delete").click()
        dialog_confirm("Delete user")
        toast("Deleted uitester")

        # ---- account + register + sign out
        page.get_by_role("link", name="My account").click()
        expect(page.get_by_role("heading", name="Change password")).to_be_visible()
        page.get_by_role("link", name="Register application").click()
        page.get_by_label("template").select_option("E-commerce (auth, payments, media)")
        name = "UI Test Shop"
        page.get_by_label("Name").first.fill(name)
        page.get_by_role("button", name="Register and validate").click()
        expect(page.get_by_role("heading", name=name)).to_be_visible()
        shot("registered")
        tab("Settings")
        page.get_by_role("button", name="Delete application").click()
        dialog_confirm("Delete application", typed=name)
        toast(f"{name} deleted")
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("button", name="Sign in")).to_be_visible()
        browser.close()


main()
if errors:
    print("UI ERRORS:\n" + "\n".join(errors))
    sys.exit(1)
print(f"UI end-to-end test passed. Screenshots in {SHOTS.resolve()}")
