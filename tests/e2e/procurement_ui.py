"""Browser half of the isolated final procurement test."""
import json
import os
import sys
from urllib.parse import urlsplit
from uuid import UUID
from playwright.sync_api import sync_playwright, expect

phase, origin, run = sys.argv[1:]
assert urlsplit(origin).hostname == "127.0.0.1"
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    try:
        page = browser.new_page()
        page.goto(origin)
        page.get_by_label("Access grant").fill(os.environ["NUSA_T24_TEST_GRANT"])
        page.get_by_role("button",name="Sign in").click()
        if phase == "submit":
            page.get_by_label("Goal").fill("Purchase 20 black chairs for USD 800 total")
            page.get_by_label("Domain pack").fill("business")
            page.get_by_label("Resource IDs").fill("store.approved.simulation")
            page.get_by_label("File references").fill("quote")
            page.get_by_label("Risk").select_option("consequential")
            page.get_by_label("Success criteria").fill("Verify item, quantity, color and amount in the order")
            page.get_by_label("Business limit").fill("80000")
            page.get_by_text("Submit case").click()
            page.get_by_text("QUEUED",exact=True).wait_for()
            print(UUID(page.url.split("#")[1]))
        elif phase == "verify":
            page.get_by_text("Sign out",exact=True).wait_for()
            page.goto(origin+"/#"+str(UUID(run)))
            page.get_by_text("Inspect artifact").click()
            with page.expect_download() as download:
                page.get_by_text("Download JSON").click()
            actual = json.loads(download.value.path().read_text())
            assert (actual["quantity"],actual["amount_cents"],actual["status"]) == (20,80000,"VERIFIED")
        else:
            raise ValueError("unknown browser phase")
    finally:
        browser.close()
