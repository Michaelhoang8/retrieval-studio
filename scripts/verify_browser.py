"""Actual Chromium CI workflow. Local screenshots are captured separately in a local browser."""

import asyncio
import copy
import json
from pathlib import Path
import socket
import subprocess
import sys
import urllib.request

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime/browser"


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    log = (OUT / "server.log").open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "run.py",
            "--port",
            str(port),
            "--database",
            str(OUT / "local.db"),
        ],
        cwd=ROOT,
        stdout=log,
        stderr=log,
    )
    checks = []
    errors = []
    try:
        for _ in range(180):
            if process.poll() is not None:
                raise RuntimeError("Owned preview process exited")
            try:
                with urllib.request.urlopen(base + "/api/study", timeout=1) as response:
                    metadata = json.load(response)
                break
            except OSError:
                await asyncio.sleep(1)
        else:
            raise RuntimeError("Preview startup timed out")
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            context = await browser.new_context(
                viewport={"width": 1440, "height": 1000},
                record_video_dir=str(OUT / "video"),
                accept_downloads=True,
            )
            page = await context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.goto(base)
            await expect(page.locator("#reader-title")).to_have_text("Chloroplast")
            await page.evaluate("document.fonts.ready")
            assert await page.evaluate(
                "document.fonts.check('16px Bricolage') && document.fonts.check('27px Alfa')"
            )
            assert (
                await page.evaluate(
                    "getComputedStyle(document.documentElement).colorScheme"
                )
                == "light"
            )
            checks.append("actual corpus search, dark scheme and local fonts")
            await page.screenshot(path=str(OUT / "search.png"))
            await page.locator("#explain-toggle").click()
            await expect(page.locator("#contributions .contribution")).to_have_count(8)
            await page.screenshot(path=str(OUT / "explanation.png"))
            await page.locator("#context-toggle").click()
            await expect(page.locator("#context")).to_be_visible()
            checks.append("score decomposition and adjacent publisher context")
            async with page.expect_download() as download_event:
                await page.locator("#copy-citation").click()
            download = await download_event.value
            await download.save_as(str(OUT / "citation.json"))
            citation = json.loads((OUT / "citation.json").read_text(encoding="utf-8"))
            response = await context.request.get(
                base + "/api/study/passage/" + citation["id"]
            )
            source = await response.json()
            assert citation["text"] == source["passage"]["text"]
            assert citation["text_sha256"] == source["citation"]["text_sha256"]
            checks.append("actual citation download matches publisher-bound API")
            await page.locator("#evaluation-tab").click()
            await expect(page.locator("#metrics-table tbody tr")).to_have_count(4)
            await page.screenshot(path=str(OUT / "evaluation.png"))
            async with page.expect_download() as download_event:
                await page.get_by_text("Download evaluation", exact=True).click()
            download = await download_event.value
            await download.save_as(str(OUT / "evaluation.json"))
            assert (
                json.loads((OUT / "evaluation.json").read_text(encoding="utf-8"))
                == metadata["report"]
            )
            await page.locator("#case-filter").select_option("candidate_miss")
            await expect(page.locator("#case-count")).to_have_text("43 questions")
            await expect(page.locator("#case-list .case").first).to_be_visible()
            await page.locator("#case-list .case").first.click()
            await expect(page.locator("#reference-note")).to_be_visible()
            await page.get_by_text("Show the right one", exact=True).click()
            await expect(page.locator("#reference-note strong")).to_have_text(
                "This is the right paragraph"
            )
            await page.locator("#algorithm").select_option("bm25")
            await expect(page.locator("#reference-note")).to_be_visible()
            checks.append(
                "evaluation download, candidate-stage miss and preserved reference across ranking methods"
            )
            await page.locator("#query").fill("changed input")
            await expect(page.locator("#search-export")).to_be_disabled()
            await expect(page.locator("#copy-citation")).to_be_disabled()
            checks.append("dirty input fences exports")

            # Controlled response fixtures are isolated from published corpus/evidence.
            # The preceding comparison deliberately selected BM25; the following
            # fixtures and expected top result belong to the learned reranker.
            await page.locator("#algorithm").select_option("reranker")
            await expect(page.locator("#search-submit")).to_be_enabled()
            original = await context.request.post(
                base + "/api/study/search",
                data={"query": "chlorophyll photosynthesis", "algorithm": "reranker"},
                headers={"X-Portfolio-Client": "browser"},
            )
            fixture = await original.json()
            unsafe = copy.deepcopy(fixture)
            unsafe["results"][0]["title"] = '<img src=x onerror="window.bad=1">'
            unsafe["results"][0][
                "text"
            ] = "<script>window.bad=1</script> literal source"
            unsafe["results"][0]["highlights"] = []

            async def html_response(route):
                await route.fulfill(json=unsafe)

            await page.route("**/api/study/search", html_response)
            await page.locator("#query").fill("HTML fixture")
            await page.locator("#search-submit").click()
            await expect(page.locator("#reader-title")).to_have_text(
                unsafe["results"][0]["title"]
            )
            assert (
                await page.locator("#reader-text script, #reader-title img").count()
                == 0
            )
            assert await page.evaluate("window.bad === undefined")
            await page.unroute("**/api/study/search", html_response)
            checks.append("untrusted HTML-looking source remains literal text")

            delayed = asyncio.Event()
            release = asyncio.Event()

            async def delayed_search(route):
                if route.request.post_data_json["query"] == "old delayed query":
                    delayed.set()
                    await release.wait()
                    try:
                        await route.fulfill(json=unsafe)
                    except Exception:
                        pass  # Browser cancellation is also a valid stale-response fence.
                else:
                    await route.continue_()

            await page.route("**/api/study/search", delayed_search)
            await page.locator("#query").fill("old delayed query")
            await page.locator("#search-submit").click()
            await asyncio.wait_for(delayed.wait(), 5)
            await page.locator("#query").fill(
                "What is the role of chlorophyll in photosynthesis?"
            )
            await page.locator("#search-submit").click()
            await expect(page.locator("#reader-title")).to_have_text("Chloroplast")
            release.set()
            await page.wait_for_timeout(100)
            await expect(page.locator("#reader-title")).to_have_text("Chloroplast")
            await page.unroute("**/api/study/search", delayed_search)
            checks.append("late search response cannot overwrite newer query")
            for width in (390, 768, 1440):
                await page.set_viewport_size(
                    {"width": width, "height": 844 if width == 390 else 1000}
                )
                for tab in ("search", "evaluation"):
                    await page.locator("#" + tab + "-tab").click()
                    assert await page.evaluate(
                        "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
                    ), (width, tab)
                checks.append(
                    f"{width}px search/evaluation no horizontal document overflow"
                )
            await page.set_viewport_size({"width": 390, "height": 844})
            await page.locator("#search-tab").click()
            await page.screenshot(path=str(OUT / "mobile.png"))
            await page.goto(base + "/legacy")
            await page.evaluate("document.fonts.ready")
            assert (
                await page.evaluate(
                    "getComputedStyle(document.documentElement).colorScheme"
                )
                == "light"
            )
            checks.append("the first version still loads")
            await page.goto(base + "/scissors/")
            await expect(page.locator("#stamp")).to_have_text("Found after 37 words")
            await page.locator("#cut").fill("7")
            await expect(page.locator("#stamp")).to_have_text("Not in there")
            await page.screenshot(path=str(OUT / "scissors.png"))
            checks.append("cutting a whole article loses the answer")
            assert not errors, errors
            await context.close()
            await browser.close()
        (OUT / "verification.json").write_text(
            json.dumps(
                {
                    "passed": True,
                    "checks": checks,
                    "browser_errors": errors,
                    "fixture_scope": "HTML and delayed-response cases are controlled browser fixtures, not corpus evidence.",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        log.close()


if __name__ == "__main__":
    asyncio.run(main())
