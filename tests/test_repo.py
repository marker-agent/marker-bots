"""키 · Chroma · 봇 라이브러리 없이 도는 가벼운 검사 (CI용).

봇을 실제로 켜서 묻는 검사는 MARKER(run_ask)가 해요. 여기서는 PR이 레포를 깨뜨리지 않았는지만 봐요.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tracked_files() -> list[Path]:
    """git에 올라간 파일만 본다 (data/ · .chroma/ · .env는 git 제외라 안 봄)."""
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / line for line in out.splitlines() if line]


def bot_dirs() -> list[Path]:
    """POST /chat을 내주는 봇 폴더: app.py가 있는 v1-* · korag-admin 같은 폴더."""
    return sorted(p.parent for p in tracked_files() if p.name == "app.py" and p.parent != ROOT)


def test_all_python_files_parse():
    # 문법 오류가 있는 파일이 들어오지 않게
    bad = []
    for p in tracked_files():
        if p.suffix == ".py":
            try:
                ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            except SyntaxError as e:
                bad.append(f"{p.relative_to(ROOT)}:{e.lineno} {e.msg}")
    assert not bad, bad


def test_every_bot_has_post_chat():
    # MARKER는 봇의 POST /chat만 불러요 (marker docs/data-format.md "답")
    dirs = bot_dirs()
    assert dirs, "봇 폴더를 못 찾음"
    missing = []
    for d in dirs:
        tree = ast.parse((d / "app.py").read_text(encoding="utf-8"))
        routes = [
            dec.args[0].value
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            for dec in node.decorator_list
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr == "post"
            and dec.args and isinstance(dec.args[0], ast.Constant)
        ]
        if "/chat" not in routes:
            missing.append(d.name)
    assert not missing, f"POST /chat이 없는 봇: {missing}"


GOOGLE_KEY = re.compile(r"AIza[0-9A-Za-z_\-]{35}")
NVIDIA_KEY = re.compile(r"nvapi-[0-9A-Za-z_\-]{40,}")


def test_no_api_key_committed():
    # 키는 .env에만 (AGENTS.md). 키처럼 생긴 문자열이 올라오면 실패
    assert not any(p.name == ".env" for p in tracked_files()), ".env가 커밋됨"
    leaked = []
    for p in tracked_files():
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if GOOGLE_KEY.search(text) or NVIDIA_KEY.search(text):
            leaked.append(str(p.relative_to(ROOT)))
    assert not leaked, f"키처럼 보이는 문자열: {leaked}"
