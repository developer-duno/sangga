# -*- coding: utf-8 -*-
"""방문 세기 신호 — 주간 스크립트(scripts/usage_digest.py)와 의견함 워크플로의 두 걸음.

⛔ 여기서 지키는 것: 공개 레포의 이슈·로그에 **숫자가 안 나간다**(낱말 하나만) · 신호를 못 읽은 주에도 고정 글이 고쳐진다 ·
   이슈는 하나뿐이다. 네트워크·깃허브 호출 0 — `urlopen` 과 `gh` 를 가짜로 둔다.
"""

import datetime
import json
import os
import shutil
import subprocess
import sys
import urllib.error

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import feedback_digest as fd  # noqa: E402
import usage_digest as ud  # noqa: E402

WORKFLOW = os.path.join(ROOT, ".github", "workflows", "feedback-digest.yml")
ARGS = ["--url", "https://example.test/", "--anon-key", "anon-key-fake"]
TITLE = "방문 세기 신호 (매주 고쳐 씀)"
READ_STEP = "방문 세기 신호 읽기"
WRITE_STEP = "신호를 고정 글에 적는다"


class FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def server(monkeypatch, tmp_path):
    """(답을 정하는 함수, 받은 요청들, GITHUB_OUTPUT 파일)."""
    calls, state, out = [], {}, tmp_path / "gh_output"

    def fake_urlopen(req, timeout=None):
        calls.append(req)
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return FakeResponse(state["answer"])

    monkeypatch.setattr(fd.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    return lambda answer: state.update(answer=answer), calls, out


# ── 스크립트 ─────────────────────────────────────────────────────────────────


def test_uses_the_shared_rpc_not_a_copy():
    assert ud.rpc is fd.rpc
    assert ud._emit_output is fd._emit_output


@pytest.mark.parametrize("signal", ud.SIGNALS)
def test_passes_the_word_on(server, signal, capsys):
    answer, calls, out = server
    answer(signal)
    assert ud.main(ARGS) == 0
    (req,) = calls
    assert req.full_url == "https://example.test/rest/v1/rpc/get_usage_signal"
    assert req.get_header("Content-profile") == "api"
    assert json.loads(req.data) == {}
    key, value, *_ = out.read_text(encoding="utf-8").splitlines()
    assert key.startswith("signal<<")
    assert value == signal
    assert capsys.readouterr().out == "[신호] {}\n".format(signal)


@pytest.mark.parametrize("weird", ["", "counting ", "1234", 1234, None, ["counting"], {"n": 1234}])
def test_unknown_answer_fails_without_echoing_it(server, weird, capsys):
    """⛔ 서버 함수가 언젠가 숫자를 돌려주게 바뀌어도 공개 로그로는 안 샌다."""
    answer, _, out = server
    answer(weird)
    assert ud.main(ARGS) == 1
    assert not out.exists()
    assert "1234" not in capsys.readouterr().out


def test_lookup_failure_is_1(server):
    answer, _, out = server
    answer(urllib.error.HTTPError("https://example.test", 404, "없음", {}, None))
    assert ud.main(ARGS) == 1
    assert not out.exists()


@pytest.mark.parametrize("args", [["--url", "", "--anon-key", "k"], ["--url", "https://example.test", "--anon-key", ""]])
def test_missing_variables_is_2(server, args):
    _, calls, _ = server
    assert ud.main(args) == 2
    assert calls == []


def test_words_match_the_database_function():
    with open(os.path.join(ROOT, "supabase", "schema.sql"), encoding="utf-8") as f:
        sql = f.read()
    body = sql.split("function get_usage_signal()", 1)[1].split("$$;", 1)[0]
    returned = {ln.split("'")[1] for ln in body.splitlines() if ln.strip().startswith("return '")}
    assert returned == set(ud.SIGNALS)


# ── 워크플로 걸음의 자리와 조건 ───────────────────────────────────────────────


@pytest.fixture(scope="module")
def steps():
    with open(WORKFLOW, encoding="utf-8") as f:
        return yaml.safe_load(f)["jobs"]["digest"]["steps"]


def _step(steps, name):
    (found,) = [s for s in steps if s.get("name") == name]
    return found


def test_steps_sit_between_feedback_and_siblings(steps):
    names = [s.get("name") for s in steps]
    i = names.index("알릴 일이 있으면 이슈를 연다")
    assert names[i:i + 4] == ["알릴 일이 있으면 이슈를 연다", READ_STEP, WRITE_STEP, "형제 감시들이 아직 도는지 확인"]


def test_reading_failure_is_swallowed_but_written_down(steps):
    read, write = _step(steps, READ_STEP), _step(steps, WRITE_STEP)
    assert read["id"] == "usage"
    assert read["continue-on-error"] is True
    assert read["if"] == "${{ !cancelled() && steps.creds.outputs.ready == 'true' }}"
    assert write["if"] == "${{ !cancelled() && steps.usage.outcome != 'skipped' }}"
    assert write["env"]["OUTCOME"] == "${{ steps.usage.outcome }}"
    assert write["env"]["SIGNAL"] == "${{ steps.usage.outputs.signal }}"
    # 쓰기 걸음의 실패는 삼키지 않는다 — job 이 실패해 맨 끝 걸음이 알린다.
    assert "continue-on-error" not in write


# ── 쓰기 걸음을 실제로 돌린다 (gh 만 가짜) ─────────────────────────────────────

FAKE_GH = """#!/bin/sh
case "$1 $2" in
  "issue list") printf '%s\\n' "$*" > list_args.txt
                while [ $# -gt 1 ] && [ "$1" != --limit ]; do shift; done; head -n "${2:-30}" issues.tsv ;;
  "issue create") printf '%s\\n' "$4" > created_title.txt; printf '%s' "$6" > created_body.txt
                  echo "https://github.com/o/r/issues/77" ;;
  "issue comment") printf '%s\\n' "$3" >> commented.txt; printf '%s' "$5" > comment_body.txt ;;
  "api --silent") printf '%s|%s|%s\\n' "$4" "$5" "$7" >> patched.txt; printf '%s' "${9#body=}" > patched_body.txt ;;
  *) echo "예상 못 한 gh 호출: $*" >&2; exit 99 ;;
esac
"""


def _bash():
    path = shutil.which("bash")
    if path and os.name == "nt" and ("system32" in path.lower() or "windowsapps" in path.lower()):
        path = None
    if path is None:
        if os.environ.get("CI"):
            pytest.fail("CI 인데 bash 를 못 찾았습니다 — 워크플로 단계 실행 시험을 건너뛸 수 없습니다")
        pytest.skip("bash 가 없습니다(윈도우는 Git Bash 필요)")
    return path


BOT = "app/github-actions"      # `gh issue list --json author` 가 이 워크플로의 봇에 주는 이름(사람 계정에는 `/` 가 못 들어간다)


def _row(num, title=TITLE, author=BOT):
    return "{}\t{}\t{}\n".format(num, author, title)


def _write(steps, tmp_path, issues="", outcome="success", signal="counting", today="2027-01-11"):
    bash = _bash()
    fake = tmp_path / "bin"
    fake.mkdir()
    for path, text in ((fake / "gh", FAKE_GH), (tmp_path / "step.sh", _step(steps, WRITE_STEP)["run"]),
                       (tmp_path / "issues.tsv", issues)):
        path.write_bytes(text.encode("utf-8"))
        path.chmod(0o755)
    env = dict(os.environ, PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""), TODAY=today, OUTCOME=outcome,
               SIGNAL=signal, RUN_URL="https://example.test/run/1", GITHUB_REPOSITORY="o/r")
    res = subprocess.run([bash, "-e", "step.sh"], cwd=str(tmp_path), env=env, capture_output=True, timeout=60)
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")

    def read(name):
        p = tmp_path / name
        return p.read_text(encoding="utf-8") if p.exists() else None
    return read


@pytest.mark.parametrize("outcome, signal, line", [
    ("success", "counting", "세고 있음 — 지난주(2027-01-04 ~ 2027-01-10) 사람 방문이 있었습니다"),
    ("success", "no_human", "**지난주 사람 방문 0**"),
    ("success", "suspect", "**고장 의심 — 화면 열림도 0**"),
    ("failure", "", "이번 주 신호를 못 읽었습니다"),
    ("failure", "counting", "이번 주 신호를 못 읽었습니다"),
    ("success", "", "이번 주 신호를 못 읽었습니다"),
])
def test_what_gets_written(steps, tmp_path, outcome, signal, line):
    read = _write(steps, tmp_path, issues=_row(12), outcome=outcome, signal=signal)
    body = read("patched_body.txt")
    assert body.splitlines() == [
        line, "", "- 숫자는 여기 적지 않습니다", "- 켠 주의 다음 월요일부터 뜻이 있습니다",
        "- 이 글은 닫아도 다음 주에 다시 열립니다", "",
        "이 글을 쓴 실행: https://example.test/run/1",
    ]
    assert read("comment_body.txt") == body


@pytest.mark.parametrize("today", ["2027-01-0{}".format(d) for d in range(4, 10)] + ["2027-01-10", "2028-03-01", "2027-01-01"])
def test_dates_are_the_last_finished_week(steps, tmp_path, today):
    d = datetime.date.fromisoformat(today)
    monday = d - datetime.timedelta(days=d.weekday())
    read = _write(steps, tmp_path, today=today)
    want = "지난주({} ~ {})".format(monday - datetime.timedelta(days=7), monday - datetime.timedelta(days=1))
    assert want in read("created_body.txt")


def test_first_time_creates_one_and_comments_on_it(steps, tmp_path):
    read = _write(steps, tmp_path, issues=_row(5, TITLE + " 사본") + _row(6, "다른 글"))
    assert read("created_title.txt") == TITLE + "\n"
    assert read("commented.txt") == "77\n"
    assert read("patched.txt") is None


def test_reuses_the_oldest_and_reopens_it(steps, tmp_path):
    read = _write(steps, tmp_path, issues=_row(120) + _row(31) + _row(9) + _row(8, "다른 글"))
    assert read("created_title.txt") is None
    assert read("patched.txt") == "PATCH|repos/o/r/issues/9|state=open\n"
    assert read("commented.txt") == "9\n"
    assert "--state all" in read("list_args.txt")


@pytest.mark.parametrize("stranger", ["someone", "github-actions", "app/other-bot", ""])
def test_a_strangers_issue_with_the_same_title_is_never_used(steps, tmp_path, stranger):
    """공개 레포라 누구나 같은 제목으로 먼저 열 수 있다 — 더 오래됐어도 우리 봇이 연 글만 고른다."""
    read = _write(steps, tmp_path, issues=_row(40) + _row(3, author=stranger))
    assert read("patched.txt") == "PATCH|repos/o/r/issues/40|state=open\n"
    assert read("commented.txt") == "40\n"


def test_only_a_strangers_issue_means_ours_is_still_missing(steps, tmp_path):
    read = _write(steps, tmp_path, issues=_row(3, author="someone"))
    assert read("created_title.txt") == TITLE + "\n"
    assert read("patched.txt") is None and read("commented.txt") == "77\n"


def test_asks_for_the_columns_it_compares(steps):
    """가짜 gh 는 `--jq` 를 안 돌린다 — 실제로 부르는 글자가 번호·작성자·제목 차례인지 여기서 본다."""
    run = _step(steps, WRITE_STEP)["run"]
    assert "--json number,author,title --jq '.[] | \"\\(.number)\\t\\(.author.login)\\t\\(.title)\"'" in run


def test_finds_ours_behind_hundreds_of_newer_issues(steps, tmp_path):
    """gh 는 새 글부터 준다 — 의견 이슈가 몇백 개 쌓여도 고정 글을 또 만들지 않는다."""
    read = _write(steps, tmp_path, issues="".join(_row(n, "다른 글") for n in range(900, 10, -1)) + _row(9))
    assert read("created_title.txt") is None
    assert read("commented.txt") == "9\n"
