""""""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from server import report, support

PICTURE = support.PNG + b"\x00" * 64
PAGE = "https://github.com/example-org/castmaker/issues/new"


def made(comment: str = "The gallery froze after I deleted a set.\nSecond line.", **extra):
    """"""
    fields = {
        "screenshot": "castmaker-20261206-111203.png",
        "screen": "/#/rpg/gallery?img=card_card_49eca0c0a6e4_ren_77.png",
        "errors": [],
        "blocks": [("WHAT THE SERVER PRINTED LAST", ["nothing"])],
        "trail": [],
        "redact": report.redact,
        "issues": PAGE,
    }
    fields.update(extra)
    return support.build(comment, **fields)


def test_the_comment_and_the_screenshot_name_come_first_and_every_detail_is_folded():
    text = made()["text"]
    assert text.startswith("### What went wrong\n\nThe gallery froze after I deleted a set.\nSecond line.\n")
    head = text.split("<details>")[0]
    assert "**Screenshot:** `castmaker-20261206-111203.png`" in head
    assert "**Screen:** `/#/rpg/gallery`" in head
    assert text.count("<details><summary>") == text.count("</details>") == 1
    assert "<summary>What the server printed last</summary>" in text


def test_the_issue_link_opens_the_public_repository_with_only_a_title():
    made_ = made()
    link = urlparse(made_["issue_url"])
    assert (link.scheme, link.netloc, link.path) == ("https", "github.com", "/example-org/castmaker/issues/new")
    assert parse_qs(link.query) == {"title": ["Bug: The gallery froze after I deleted a set."]}
    assert made_["title"] == "Bug: The gallery froze after I deleted a set."
    assert support.title_of("") == "Bug report"
    assert len(support.title_of("x" * 300)) <= 75


def test_the_issue_page_is_read_from_the_checkouts_own_remote():
    for remote in ("github-second:example-org/castmaker.git", "https://github.com/example-org/castmaker.git",
                   "https://github.com/example-org/castmaker", "ssh://github.com:22/example-org/castmaker.git\n"):
        assert support.issues_page(remote) == PAGE, remote
    assert support.issues_page("https://gitlab.example.test/example-org/castmaker.git") == ""
    assert support.issues_page("") == ""

    class Done:
        returncode, stdout = 0, "https://github.com/example-org/castmaker.git\n"
    asked: list[list[str]] = []
    assert support.repository_issues(Path("/x"), run=lambda command, **_: asked.append(command) or Done()) == PAGE
    assert asked == [["git", "-C", "/x", "remote", "get-url", "origin"]]

    def missing(*_, **__):
        raise FileNotFoundError("git")
    assert support.repository_issues(Path("/x"), run=missing) == ""
    assert made(issues="")["issue_url"] == ""


def test_missing_image_requests_become_one_count_and_no_file_name_is_left():
    name = "card_card_49eca0c0a6e4_ren_0f3a9c.png"
    lines = [f'INFO:     127.0.0.1:5{n:04d} - "GET /media/renders/{name} HTTP/1.1" 404 Not Found' for n in range(19)]
    lines.append("INFO:     Application startup complete.")
    shown = support.private(lines)
    assert shown == ["19 requests for one missing image", "INFO:     Application startup complete."]
    two = support.private(lines[:3] + ['INFO: 127.0.0.1:1 - "GET /media/renders/other.webp HTTP/1.1" 404 Not Found'])
    assert two == ["4 requests for 2 missing images"]


def test_prompt_words_quoted_in_a_log_line_are_left_out_and_traceback_paths_stay():
    lines = [
        "WARNING repair: removed substance reference 'the bridge joints' from key_art_frame",
        'writer said “a 21-year-old ranger kneels by the river”',
        '  File "/opt/castmaker/server/routes.py", line 766, in read_report',
        "saved portrait_card_1.png for the card",
        "renderer at 203.0.113.5:8188 refused the call",
    ]
    shown = support.private(lines)
    assert shown[0] == "WARNING repair: removed substance reference '…' from key_art_frame"
    assert "ranger" not in shown[1]
    assert shown[2] == lines[2]
    assert "portrait_card_1" not in shown[3] and "<image>" in shown[3]
    assert "203.0.113" not in shown[4] and "<address>" in shown[4]


def test_keys_are_redacted_even_in_the_comment():
    text = made("my key rpa_ABCDEFGHIJKLMNOP stopped working")["text"]
    assert "rpa_ABCDEFGHIJKLMNOP" not in text
    assert "rpa_<redacted>" in text


def test_the_trace_keeps_names_of_things_and_drops_free_text():
    trail = [
        json.dumps({"kind": "browser.fetch", "path": "/api/cards/card_1", "status": 500, "n": 4}),
        json.dumps({"kind": "browser.toast", "text": "Aria's portrait could not render", "n": 5}),
        json.dumps({"kind": "job.failed", "error": "WriterRefused: the writer wrote 'a long prompt here'",
                    "traceback": "Traceback ...", "n": 6}),
    ]
    shown = [json.loads(line) for line in support.traced(trail)]
    assert shown[0] == {"kind": "browser.fetch", "path": "/api/cards/card_1", "status": 500, "n": 4}
    assert shown[1]["text"] == "…"
    assert shown[2]["error"] == "WriterRefused: the writer wrote '…'"
    assert "traceback" not in shown[2]
    text = made(trail=trail)["text"]
    assert "<summary>Last trace</summary>" in text and "Aria" not in text


def test_a_screenshot_is_a_png_kept_in_the_library_folder_and_never_overwritten(tmp_path):
    settings = {"FARM_DATA": str(tmp_path)}
    first = support.save_screenshot(settings, PICTURE, now=1_800_000_000)
    again = support.save_screenshot(settings, PICTURE, now=1_800_000_000)
    assert first.startswith("castmaker-") and first.endswith(".png")
    assert again == first[:-4] + "-2.png"
    assert (tmp_path / "bug-reports" / first).read_bytes() == PICTURE
    with pytest.raises(ValueError):
        support.save_screenshot(settings, b"<svg/>")
    with pytest.raises(ValueError):
        support.save_screenshot(settings, support.PNG + b"\x00" * support.MOST_BYTES)


def test_the_folder_opens_with_the_system_file_manager_and_nothing_the_page_sent(tmp_path):
    where = tmp_path / "bug-reports"
    ran: list[list[str]] = []
    spawn = lambda command, **_: ran.append(command)
    assert support.open_folder(where, platform="darwin", spawn=spawn)
    assert support.open_folder(where, platform="linux", spawn=spawn, wsl=lambda: False)
    started: list[str] = []
    assert support.open_folder(where, platform="win32", start=started.append)
    assert ran == [["open", str(where)], ["xdg-open", str(where)]]
    assert started == [str(where)]

    def refuse(*_, **__):
        raise OSError("no file manager")
    assert support.open_folder(where, platform="linux", spawn=refuse, wsl=lambda: False) is False


def test_the_routes_save_build_and_open(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient

    from server import routes
    from server.app import ApiError, envelope

    monkeypatch.setattr(routes.environment, "load", lambda: {"FARM_DATA": str(tmp_path)})
    monkeypatch.setattr(report, "blocks", lambda: [("CASTDEN", ["version 1"])])
    opened: list[Path] = []
    monkeypatch.setattr(support, "open_folder", lambda path: opened.append(path) or True)
    monkeypatch.setattr(support, "repository_issues", lambda: PAGE)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")

    @app.exception_handler(ApiError)
    async def error(request, exc):
        return JSONResponse(envelope(exc.code, exc.message, exc.detail), status_code=exc.status)
    client = TestClient(app, base_url="http://127.0.0.1")

    saved = client.post("/api/support/screenshot", content=PICTURE, headers={"content-type": "image/png"})
    assert saved.status_code == 200
    name = saved.json()["name"]
    assert (tmp_path / "bug-reports" / name).is_file()
    refused = client.post("/api/support/screenshot", content=b"not a picture", headers={"content-type": "image/png"})
    assert refused.status_code == 422 and "PNG" in refused.json()["error"]["message"]

    built = client.post("/api/support/report", json={"comment": "It froze.", "screenshot": name, "screen": "/#/x", "errors": ["oops"]})
    assert built.status_code == 200
    body = built.json()
    assert body["text"].startswith("### What went wrong\n\nIt froze.")
    assert f"`{name}`" in body["text"] and "<summary>Errors on screen</summary>" in body["text"]
    assert body["issue_url"].startswith(PAGE + "?title=")
    forged = client.post("/api/support/report", json={"comment": "x", "screenshot": "../../catalog.db"}).json()
    assert "Screenshot" not in forged["text"]

    folder = client.post("/api/support/open-folder").json()
    assert folder == {"opened": True, "path": str(tmp_path / "bug-reports")}
    assert opened == [tmp_path / "bug-reports"]
