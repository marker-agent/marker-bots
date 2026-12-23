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
# sk-… · sk-proj-… 처럼 sk-로 시작하는 긴 키 (task-… 같은 낱말 속 sk-는 빼요)
OPENAI_KEY = re.compile(r"(?<![0-9A-Za-z])sk-[0-9A-Za-z_\-]{40,}")
# 비밀번호가 든 DB 주소. <비밀번호> · {변수} · $변수 · 한글 예시와 내 PC(localhost) 주소는 빼요
DB_URL = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mariadb|mongodb|rediss?)(?:\+\w+)?://"
    r"[^\s:/@]*:(?![<{$*])[!-~]+@(?!localhost\b|127\.0\.0\.1\b)",
    re.IGNORECASE,
)
SECRETS = {"Google 키": GOOGLE_KEY, "NVIDIA 키": NVIDIA_KEY, "OpenAI 키": OPENAI_KEY, "DB 주소": DB_URL}


def find_secrets(text: str) -> list[str]:
    """글에 든 비밀값의 종류. 값은 CI 로그에 남지 않게 돌려주지 않아요."""
    return [name for name, pattern in SECRETS.items() if pattern.search(text)]


def test_find_secrets():
    # 가짜 값도 이 파일이 검사에 걸리지 않게 이어 붙여 만들어요
    assert find_secrets("sk-" + "a1B2" * 12) == ["OpenAI 키"]
    assert find_secrets("sk-" + "proj-" + "a1_-" * 30) == ["OpenAI 키"]
    for scheme in ("postgresql", "postgres", "postgresql+psycopg", "mysql", "redis"):
        assert find_secrets(scheme + "://" + "bot:pw1234@db.example.com:5432/x") == ["DB 주소"], scheme
    # 걸리면 안 되는 것
    for ok in (
        "sk-test-123",
        "task-" + "a1B2" * 12,
        "postgresql://" + "<계정>:<비밀번호>@db.example.com/x",
        "postgresql://" + "{user}:{password}@{host}/x",
        "postgresql://" + "아이디:비밀번호@주소/x",
        "postgresql://" + "marker:marker@localhost:25432/marker",
        "postgresql://db.example.com:5432/x",
        "https://example.com/a:b@c",
    ):
        assert find_secrets(ok) == [], ok


def test_no_api_key_committed():
    # 키는 .env에만 (AGENTS.md). 키처럼 생긴 문자열이 올라오면 실패
    assert not any(p.name == ".env" for p in tracked_files()), ".env가 커밋됨"
    leaked = []
    for p in tracked_files():
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if found := find_secrets(text):
            leaked.append(f"{p.relative_to(ROOT)} ({', '.join(found)})")
    assert not leaked, f"비밀값처럼 보이는 문자열: {leaked}"
