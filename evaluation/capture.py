"""Optional browser recapture using Chromium, a temporary SQLite file and no Ollama."""

import argparse, threading
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from baseline import (
    source,
    DATA,
    REFERENCE,
    RESULT,
    APP,
    read,
    save,
    digest,
    SHA,
    META,
    LABEL,
)
import app


def main(executable):
    print(LABEL)
    RESULT.mkdir(exist_ok=True)
    records = read(DATA / "notices.json")
    outputs = {}
    server = app.serve(APP / "scratch.db")
    with (
        patch.object(app.agent, "available", return_value=None),
        sync_playwright() as p,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = p.chromium.launch(executable_path=executable)
        try:
            tab = browser.new_page()
            tab.set_default_timeout(5000)
            tab.goto(f"http://127.0.0.1:{server.server_port}/")
            for item in records:
                tab.locator("[data-act=add]").first.click()
                tab.locator("[name=source]").fill(source(item))
                tab.locator("[data-act=parse]").click()
                tab.locator("#parsed").filter(has_text="키워드로 채웠어요").wait_for(
                    state="visible"
                )
                outputs[item["id"]] = tab.locator("#form").evaluate(
                    """f=>{let v=new FormData(f);return {deadline:v.get('deadline'),title:v.get('title'),kind:v.get('kind'),topics:v.getAll('topics'),rules:v.getAll('rules'),org:v.get('org'),docs:v.get('docs')}}"""
                )
                tab.locator("dialog [data-act=close]").first.click()
            result = dict(
                **META,
                baseline=SHA,
                browser=browser.version,
                notices=digest(DATA / "notices.json"),
                outputs=outputs,
            )
            save(RESULT / "browser_repeat.json", result)
            path = REFERENCE / "browser.json"
            if path.exists() and outputs != read(path)["outputs"]:
                raise ValueError("기존 화면 결과와 다릅니다.")
            print("브라우저 검사 완료", len(outputs), browser.version)
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--browser")
    main(p.parse_args().browser)
