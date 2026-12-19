# -*- coding: utf-8 -*-
"""
이름·대표 주소 가드 — 옛 이름 「상가 층별 스택뷰」·옛 주소가 까닭 없이 남지 않게 (👤 2026-12-20).

2026-12-20 에 서비스 이름이 「그상가얼마」, 대표 주소가 그상가얼마.com(기계용 꼴 xn--…)으로 바뀌었다.
같은 글자가 첫 HTML·화면·미리보기 그림·사이트맵·감시에 흩어져 있어, 하나만 빠지면 에러 없이
두 이름·두 정본 주소가 된다(검색이 엉뚱한 쪽을 정본으로 잡는다).

⛔ 남겨도 되는 자리는 아래 표에 **파일과 까닭**을 적은 것뿐이다. 개수까지 맞춘다 — 늘면 빨강.
⚠️ 못 보는 것: 그림 안 글자(og-image.png — 만드는 스크립트의 상수로만 본다) · docs/ 의 날짜 기록.
"""

import re
import subprocess
from pathlib import Path

import build_sitemap
import check_live_health
import indexnow_ping
import make_og_image

ROOT = Path(__file__).resolve().parent.parent
SELF = "tests/test_site_identity.py"

NAME = "그상가얼마"
DISPLAY_HOST = "그상가얼마.com"
HOST = "xn--o39a90bi5t73ggug.com"
ORIGIN = "https://" + HOST

OLD_NAMES = ("상가 층별 스택뷰", "상가 스택뷰")
OLD_HOST = "sangga-one.vercel.app"

# 날짜가 박힌 기록 — 그때의 이름·주소가 사실이라 고치지 않는다.
RECORD_DIRS = ("docs/", "supabase/migrations/")

# 옛 주소를 남긴 자리: 파일 → (개수, 까닭).
OLD_HOST_ALLOWED = {
    "src/lib/buildingHandler.ts": (1, "옛 링크로 들어온 사람도 열리게 믿는 호스트(OLD_SITE_HOST)"),
    "src/lib/buildingHandler.test.ts": (3, "옛 주소 허용 · 뒤를 속인 옛 주소 거절 시험"),
    "src/lib/hubHandler.test.ts": (1, "옛 주소 허용 시험"),
    "src/lib/seo.test.ts": (1, "종이 주소 — 옛 주소는 안 바꾼다는 시험"),
    "tests/test_indexnow.py": (1, "옛 주소는 알림에서 거절한다는 시험"),
    "CLAUDE.md": (1, "옛 주소가 무엇이었는지 한 번 적음"),
    ".claude/rules/feature-notes.md": (2, "첫 배포 기록 · 옛 주소를 계속 믿는 까닭"),
}


def tracked_files():
    """git 이 아는 파일(새로 만든 것 포함 · 무시 목록 제외)의 이름 → 글."""
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True, check=True,
    ).stdout.decode("utf-8")
    texts = {}
    for name in filter(None, out.split("\0")):
        path = ROOT / name
        if name == SELF or name.startswith(RECORD_DIRS) or not path.is_file():
            continue
        try:
            texts[name] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # 그림·아이콘·PDF
    return texts


def old_name_hits(texts):
    return sorted(n for n, t in texts.items() if any(old in t for old in OLD_NAMES))


def old_host_counts(texts):
    return {n: t.count(OLD_HOST) for n, t in texts.items() if OLD_HOST in t}


def test_no_old_name_left():
    texts = tracked_files()
    assert {"index.html", "src/App.tsx", "public/sitemap.xml"} <= set(texts)  # 빈 목록이면 헛초록
    assert old_name_hits(texts) == []


def test_old_host_only_where_allowed():
    assert old_host_counts(tracked_files()) == {n: c for n, (c, _) in OLD_HOST_ALLOWED.items()}


def test_display_host_and_machine_host_are_the_same_place():
    assert DISPLAY_HOST.encode("idna").decode("ascii") == HOST


def test_every_copy_of_the_address_agrees():
    def const(path, name):
        m = re.search(r"export const {} = '([^']*)';".format(name), (ROOT / path).read_text(encoding="utf-8"))
        assert m, (path, name)
        return m.group(1)

    assert const("src/lib/buildingHead.ts", "SITE_ORIGIN") == ORIGIN
    assert const("src/lib/buildingHandler.ts", "SITE_HOST") == HOST
    assert const("src/lib/seo.ts", "SITE_DISPLAY_HOST") == DISPLAY_HOST
    assert build_sitemap.SITE == indexnow_ping.SITE == ORIGIN + "/"
    assert indexnow_ping.HOST == HOST
    assert check_live_health.DEFAULT_SITE == ORIGIN
    assert (make_og_image.TITLE, make_og_image.URL_TEXT) == (NAME, DISPLAY_HOST)


def test_every_copy_of_the_name_agrees():
    for path in ("src/lib/buildingHead.ts", "src/lib/seo.ts"):
        assert "export const SITE_NAME = '{}';".format(NAME) in (ROOT / path).read_text(encoding="utf-8")
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<meta name="apple-mobile-web-app-title" content="{}" />'.format(NAME) in html
    assert '<meta property="og:site_name" content="{}" />'.format(NAME) in html
    manifest = (ROOT / "public" / "site.webmanifest").read_text(encoding="utf-8")
    assert '"name": "{}"'.format(NAME) in manifest and '"short_name": "{}"'.format(NAME) in manifest


def test_control_leftovers_are_caught():
    texts = {"a.ts": "탭 제목 = 상가 층별 스택뷰", "b.md": "https://sangga-one.vercel.app/ 두 번 sangga-one.vercel.app", "c.ts": "층별 스택뷰 부품"}
    assert old_name_hits(texts) == ["a.ts"]  # 화면 부품 이름 「층별 스택뷰」는 이름이 아니다
    assert old_host_counts(texts) == {"b.md": 2}
