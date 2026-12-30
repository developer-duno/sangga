# -*- coding: utf-8 -*-
"""
scripts/collectors/load_vworld_land.py 단위 테스트

DB 없이 순수 로직만 검증한다:
  1. to_int / to_float / clean_text — 빈 값과 0을 구분한다
  2. build_parcel_update            — 브이월드 필드 → parcel 컬럼 매핑
  3. read_raw_records               — 깨진 줄을 건너뛰되 몇 줄인지 센다
  4. collapse_records               — ★ 같은 PNU가 두 번 나와도 최신 1행으로 접는다

conftest.py를 새로 만들지 않기 위해 sys.path 조작은 이 파일 안에서만 한다.
"""

import json
import os
import sys

import pytest

_COLLECTORS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts", "collectors",
)
if _COLLECTORS_DIR not in sys.path:
    sys.path.insert(0, _COLLECTORS_DIR)

import load_vworld_land as lvl  # noqa: E402


# ── 1. 형 변환 ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw,expected", [
    ("18400000", 18400000), (" 2026 ", 2026), ("493.9", 493),
    ("0", 0),                      # 0은 값이다 — None으로 만들면 안 된다
    ("", None), (None, None), ("없음", None),
])
def test_to_int(raw, expected):
    assert lvl.to_int(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("493.9", 493.9), ("0", 0.0), ("", None), (None, None), ("x", None),
])
def test_to_float(raw, expected):
    assert lvl.to_float(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("광대소각", "광대소각"), ("  대  ", "대"), ("", None), (None, None),
])
def test_clean_text(raw, expected):
    assert lvl.clean_text(raw) == expected


# ── 2. 매핑 ──────────────────────────────────────────────────────────────────


_ROW = {
    "lndcgrCodeNm": "대",
    "prposArea1Nm": "일반상업지역",
    "prposArea2Nm": "제3종일반주거지역",
    "roadSideCodeNm": "광대소각",
    "roadSideCode": "02",
    "pblntfPclnd": "59490000",
    "stdrYear": "2026",
    "lndpclAr": "493.9",
    "ladSn": "999999",
}


def test_build_parcel_update_매핑():
    rec = lvl.build_parcel_update("1168010100106010000", _ROW)
    assert rec["pnu"] == "1168010100106010000"
    assert rec["jimok"] == "대"
    assert rec["use_zone"] == "일반상업지역"          # prposArea1Nm 을 쓴다
    assert rec["road_contact"] == "광대소각"          # 코드가 아니라 이름
    assert rec["land_price"] == 59490000
    assert rec["land_price_year"] == 2026
    assert rec["land_area_m2"] == 493.9


def test_build_parcel_update_값이_없어도_키는_남긴다():
    """build 단계는 6칸을 전부 담는다(빈 값은 None). 빈 칸의 키를 빼는 일은 보내기
    직전 drop_empty_cols 몫이다 — 아래 7절 시험이 그쪽을 본다."""
    rec = lvl.build_parcel_update("1168", {})
    for col in ("jimok", "use_zone", "road_contact", "land_price",
                "land_price_year", "land_area_m2"):
        assert col in rec and rec[col] is None


# ── 3. raw 읽기 ──────────────────────────────────────────────────────────────


def _write(path, lines):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def test_read_raw_records_정상(tmp_path):
    p = str(tmp_path / "land.jsonl")
    _write(p, [json.dumps({"pnu": "A", "rows": [_ROW]}, ensure_ascii=False),
               json.dumps({"pnu": "B", "rows": []}, ensure_ascii=False)])
    got = [(pnu, rows) for pnu, rows, _ in lvl.read_raw_records(p)]
    assert got == [("A", [_ROW]), ("B", [])]


def test_read_raw_records_깨진_줄은_건너뛰고_센다(tmp_path):
    p = str(tmp_path / "land.jsonl")
    _write(p, [json.dumps({"pnu": "A", "rows": [_ROW]}, ensure_ascii=False),
               '{"pnu": "B", "rows": [',          # 반 줄 (강제 종료 흔적)
               json.dumps({"rows": []}),           # pnu 없음
               json.dumps({"pnu": "C", "rows": "리스트가 아님"}),
               json.dumps({"pnu": "D", "rows": [_ROW]}, ensure_ascii=False)])
    out = list(lvl.read_raw_records(p))
    assert [pnu for pnu, _, _ in out] == ["A", "D"]
    assert out[-1][2] == 3                          # 깨진 줄 3개를 셌다


def test_read_raw_records_마지막_줄이_잘려도_총수를_센다(tmp_path):
    """강제 종료로 잘리는 건 언제나 '마지막 줄'이다.

    yield 되는 누계는 그 줄까지라, 마지막 정상 줄 뒤의 깨진 줄은 전달되지 못했다
    (2026-08-09 재현: 1줄이 깨졌는데 0으로 보고 → 경고 자체가 안 떴다).
    counter 를 넘기면 파일을 끝까지 읽은 뒤 총수가 들어온다.
    """
    p = str(tmp_path / "land.jsonl")
    _write(p, [json.dumps({"pnu": "A", "rows": [_ROW]}, ensure_ascii=False),
               json.dumps({"pnu": "B", "rows": [_ROW]}, ensure_ascii=False),
               '{"pnu": "C", "rows": ['])           # 잘린 마지막 줄
    counter = {"broken": 0}
    out = list(lvl.read_raw_records(p, counter))
    assert [pnu for pnu, _, _ in out] == ["A", "B"]
    assert out[-1][2] == 0                          # yield 시점엔 아직 0이 맞다
    assert counter["broken"] == 1                   # 끝까지 읽은 뒤엔 1로 보인다


def test_read_raw_records_전부_깨져도_총수를_센다(tmp_path):
    """정상 줄이 하나도 없으면 yield 가 한 번도 안 일어난다 — 그래도 세야 한다."""
    p = str(tmp_path / "land.jsonl")
    _write(p, ['{"pnu": "A", "rows": [', "깨진 줄"])
    counter = {"broken": 0}
    assert list(lvl.read_raw_records(p, counter)) == []
    assert counter["broken"] == 2


def test_read_raw_records_counter_는_재사용해도_초기화된다(tmp_path):
    """같은 dict 을 두 번 쓰면 앞 파일의 수가 남아 부풀지 않아야 한다."""
    dirty = str(tmp_path / "dirty.jsonl")
    _write(dirty, ['{"pnu": "A", "rows": ['])
    clean = str(tmp_path / "clean.jsonl")
    _write(clean, [json.dumps({"pnu": "A", "rows": []})])
    counter = {"broken": 0}
    list(lvl.read_raw_records(dirty, counter))
    assert counter["broken"] == 1
    list(lvl.read_raw_records(clean, counter))
    assert counter["broken"] == 0


def test_read_raw_records_빈_줄은_무시(tmp_path):
    p = str(tmp_path / "land.jsonl")
    _write(p, ["", json.dumps({"pnu": "A", "rows": []}), ""])
    assert [pnu for pnu, _, _ in lvl.read_raw_records(p)] == ["A"]


# ── 4. 중복 접기 ─────────────────────────────────────────────────────────────


def _row(year, upd, price):
    return {"stdrYear": year, "lastUpdtDt": upd, "pblntfPclnd": price, "ladSn": "999999"}


def test_collapse_records_필지당_최신_1행():
    records = [("A", [_row("2024", "2024-07-30", "1"), _row("2026", "2026-05-12", "2")])]
    best = lvl.collapse_records(records)
    assert list(best) == ["A"]
    assert best["A"]["pblntfPclnd"] == "2"


def test_collapse_records_같은_PNU가_두_줄이면_더_최신이_이긴다():
    """★ '나중 줄이 무조건 이긴다'로 하면, 옛 연도만 담긴 재수집이 최신을 덮는다."""
    records = [("A", [_row("2026", "2026-05-12", "최신")]),
               ("A", [_row("2013", "2013-01-01", "옛것")])]
    best = lvl.collapse_records(records)
    assert best["A"]["pblntfPclnd"] == "최신"


def test_collapse_records_행이_없는_필지는_빠진다():
    best = lvl.collapse_records([("A", []), ("B", [_row("2026", "2026-01-01", "x")])])
    assert list(best) == ["B"]


def test_parse_args_기본값():
    a = lvl.parse_args([])
    assert a.raw_dir is None and a.period_key is None and a.dry_run is False
    b = lvl.parse_args(["--dry-run", "--period-key", "202608"])
    assert b.dry_run is True and b.period_key == "202608"


# ── 5. upsert_batch 재시도 (결함 1 — docs/decisions/0005 §[A] 결정 2) ────────
# ⚠️ 아래 테스트들은 고치기 전 코드(재시도 없이 즉시 예외)로 되돌리면 전부
# 빨간불이 된다: 실패 응답이 1번만 오고(calls == 1) 재시도가 없어 성공 케이스는
# 애초에 성공하지 못하고, "재시도 N회 소진" 문구도 없다.


class _FakeResp:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else []
        self.text = text

    def json(self):
        return self._json


def test_upsert_batch_5xx는_재시도_후_성공한다(monkeypatch):
    responses = [_FakeResp(503, text="unavailable"), _FakeResp(201, text="ok")]
    calls = []

    def fake_post(url, headers=None, data=None, timeout=None):
        calls.append(url)
        return responses.pop(0)

    monkeypatch.setattr(lvl.requests, "post", fake_post)
    sleeps = []
    sent = lvl.upsert_batch(
        "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
        sleep=sleeps.append,
    )
    assert sent == 1
    assert len(calls) == 2
    assert sleeps == [2]


def test_upsert_batch_네트워크_오류는_재시도_후_성공한다(monkeypatch):
    state = {"n": 0}

    def fake_post(url, headers=None, data=None, timeout=None):
        state["n"] += 1
        if state["n"] == 1:
            raise lvl.requests.exceptions.ConnectionError("boom")
        return _FakeResp(201, text="ok")

    monkeypatch.setattr(lvl.requests, "post", fake_post)
    sent = lvl.upsert_batch(
        "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
        sleep=lambda s: None,
    )
    assert sent == 1
    assert state["n"] == 2


def test_upsert_batch_5xx_재시도_소진하면_예외(monkeypatch):
    monkeypatch.setattr(
        lvl.requests, "post",
        lambda url, headers=None, data=None, timeout=None: _FakeResp(500, text="boom"),
    )
    sleeps = []
    with pytest.raises(RuntimeError, match="재시도 3회 소진"):
        lvl.upsert_batch(
            "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
            sleep=sleeps.append,
        )
    assert sleeps == [2, 4]


def test_upsert_batch_4xx는_재시도_없이_즉시_실패(monkeypatch):
    calls = []

    def fake_post(url, headers=None, data=None, timeout=None):
        calls.append(url)
        return _FakeResp(400, text="bad")

    monkeypatch.setattr(lvl.requests, "post", fake_post)
    with pytest.raises(RuntimeError, match="저장 실패"):
        lvl.upsert_batch(
            "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
            sleep=lambda s: None,
        )
    assert len(calls) == 1


# ── 6. fetch_existing_parcels keyset 페이지네이션 (결함 2) ───────────────────
# ⚠️ 되돌리면(limit/offset) 빨간불: 요청 URL에 "pnu=gt."가 안 나오고 "offset="이
# 나온다.


def test_fetch_existing_parcels_페이지_경계에서_행이_누락되지_않는다(monkeypatch):
    """2,500행을 1,000씩 3페이지로 주는 가짜 REST — 전량 수집 + 커서 기반 다음
    페이지 요청을 함께 확인한다(과제가 요구한 회귀 가드)."""
    all_pnus = ["{:019d}".format(i) for i in range(2500)]
    requested_urls = []

    def fake_get(url, headers=None, timeout=None):
        requested_urls.append(url)
        if "pnu=gt." not in url:
            page = all_pnus[0:1000]
        else:
            cursor = url.split("pnu=gt.")[1].split("&")[0]
            start = all_pnus.index(cursor) + 1
            page = all_pnus[start:start + 1000]
        rows = [{"pnu": p, "bjd_code": "B", "sigungu_code": "S"} for p in page]
        return _FakeResp(200, rows)

    monkeypatch.setattr(lvl.requests, "get", fake_get)
    result = lvl.fetch_existing_parcels("https://x.supabase.co", {"apikey": "k"}, page_size=1000)

    assert len(result) == 2500
    assert set(result) == set(all_pnus)
    assert result[all_pnus[0]] == ("B", "S")
    assert len(requested_urls) == 3
    assert "pnu=gt." not in requested_urls[0]           # 첫 페이지는 커서 없음
    assert "pnu=gt.{}".format(all_pnus[999]) in requested_urls[1]
    assert "pnu=gt.{}".format(all_pnus[1999]) in requested_urls[2]
    assert "offset=" not in requested_urls[0] + requested_urls[1] + requested_urls[2]


def test_fetch_existing_parcels_빈_결과는_빈_dict(monkeypatch):
    monkeypatch.setattr(lvl.requests, "get",
                        lambda url, headers=None, timeout=None: _FakeResp(200, []))
    assert lvl.fetch_existing_parcels("https://x.supabase.co", {"apikey": "k"}) == {}


def test_fetch_existing_parcels_HTTP_오류면_예외(monkeypatch):
    monkeypatch.setattr(
        lvl.requests, "get",
        lambda url, headers=None, timeout=None: _FakeResp(500, [], text="boom"),
    )
    with pytest.raises(RuntimeError, match="parcel 조회 실패"):
        lvl.fetch_existing_parcels("https://x.supabase.co", {"apikey": "k"})


# ── 6. main() 갱신 대상 0건 가드 (2026-08-31 감사) ───────────────────────────
# 이 적재기는 "바뀐 것만" 고르지 않는다 — raw 에 있고 parcel 에도 있는 PNU 를 전부 다시
# 올린다. 그래서 0건은 "이미 다 채웠다"가 아니라 **항상 이상 신호**다(raw 가 비었거나
# [A] 전국 시드를 아직 안 돌렸거나). 형제 load_vworld_bulk.py 가 같은 경우를 1 로 막는
# 것과 규약을 맞춘다. 되돌리면(return 0) 아래 두 테스트 중 첫 번째가 빨간불이 된다.


def _raw(tmp_path, pnu="1111011100100010000"):
    """collect_vworld_land 가 남기는 모양 그대로의 raw 한 줄."""
    p = tmp_path / "land_characteristics.jsonl"
    p.write_text(
        json.dumps({"pnu": pnu, "fetched_at": "x", "rows": [_ROW]}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return p


def _patch_supabase(monkeypatch, existing, upsert_calls):
    monkeypatch.setattr(lvl, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(lvl, "fetch_existing_parcels", lambda base_url, headers: dict(existing))
    monkeypatch.setattr(
        lvl, "upsert_batch",
        lambda base_url, headers, table, rows, **kw: upsert_calls.append(len(rows)) or len(rows),
    )


def test_main_실적재인데_갱신대상_0건이면_1(tmp_path, monkeypatch, capsys):
    """parcel 에 그 PNU 가 하나도 없는데 조용히 exit 0 으로 끝나면, 자동화도 다음 사람도
    '성공했는데 왜 안 채워졌지'를 원인 모른 채 헤맨다."""
    _raw(tmp_path)
    calls = []
    _patch_supabase(monkeypatch, {}, calls)          # parcel 이 비어 있다
    assert lvl.main(["--raw-dir", str(tmp_path)]) == 1
    assert calls == []                                # 보낼 게 없으니 upsert 자체가 안 불린다
    assert "전국 시드" in capsys.readouterr().out     # 무엇을 먼저 해야 하는지 알려 준다


def test_main_dry_run은_갱신대상_0건이어도_0(tmp_path, monkeypatch):
    """--dry-run 은 '미리보기'라 이 가드의 대상이 아니다 — 형제와 같은 예외."""
    _raw(tmp_path)
    calls = []
    _patch_supabase(monkeypatch, {}, calls)
    assert lvl.main(["--raw-dir", str(tmp_path), "--dry-run"]) == 0
    assert calls == []


# ── 7. 빈 칸은 보내지 않는다 (2026-12-07 · 그집얼마 세션 549) ──────────────────────
# 옛 코드는 브이월드가 빈 값으로 준 칸을 None 그대로 upsert 해서, DB 에 있던 값
# (다른 적재기가 채운 지목·지가)을 NULL 로 덮었다. 이제 빈 칸의 키는 빼고, 키 묶음이
# 같은 행끼리만 한 배치(POST 한 번)로 보낸다.

_PNU_A = "1111011100100010000"
_PNU_B = "1111011100100020000"
_PNU_C = "1111011100100030000"


def _sent(row):
    rec, _ = lvl.drop_empty_cols(lvl.build_parcel_update(_PNU_A, row))
    return rec


def test_빈_칸은_키를_뺀다():
    rec = _sent({"lndcgrCodeNm": "", "pblntfPclnd": "5000000", "stdrYear": "2026",
                 "prposArea1Nm": "일반상업지역", "roadSideCodeNm": "광대소각",
                 "lndpclAr": "493.9"})
    assert "jimok" not in rec
    assert rec["land_price"] == 5000000 and rec["land_price_year"] == 2026


def test_값이_다_있는_행은_수정_전과_같다():
    full = lvl.build_parcel_update(_PNU_A, _ROW)
    rec, dropped = lvl.drop_empty_cols(full)
    assert rec == full and dropped == []


def test_0은_값이다():
    rec = _sent(dict(_ROW, pblntfPclnd="0", lndpclAr="0"))
    assert rec["land_price"] == 0 and rec["land_area_m2"] == 0.0


@pytest.mark.parametrize("price,year", [("5000000", ""), ("", "2026")])
def test_지가와_기준연도는_한_쌍(price, year):
    rec = _sent(dict(_ROW, pblntfPclnd=price, stdrYear=year))
    assert "land_price" not in rec and "land_price_year" not in rec
    assert rec["jimok"] == "대"                       # 다른 칸은 그대로 보낸다


def test_6칸이_전부_비면_보낼_칸이_없다():
    rec, dropped = lvl.drop_empty_cols(lvl.build_parcel_update(_PNU_A, {}))
    assert rec == {"pnu": _PNU_A}
    assert dropped == list(lvl.FILL_COLS)


def test_group_by_keys_키_묶음이_같은_행끼리():
    a = {"pnu": "1", "jimok": "대"}
    b = {"pnu": "2", "land_price": 1}
    c = {"jimok": "답", "pnu": "3"}                    # 키 순서만 다르면 같은 묶음
    assert lvl.group_by_keys([a, b, c]) == [[a, c], [b]]


def _raw_many(tmp_path, items):
    """(pnu, 원자료 1행) 여러 개를 collect_vworld_land 가 남기는 모양으로 쓴다."""
    p = tmp_path / "land_characteristics.jsonl"
    p.write_text("".join(
        json.dumps({"pnu": pnu, "fetched_at": "x", "rows": [row]}, ensure_ascii=False) + "\n"
        for pnu, row in items), encoding="utf-8")


def _run_main_capture_posts(tmp_path, monkeypatch, items, argv_extra=()):
    """진짜 main → upsert_batch → _post_batch_with_retry 흐름. 가장 아래 requests 만 가짜."""
    _raw_many(tmp_path, items)
    monkeypatch.setattr(lvl, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    existing = [{"pnu": pnu, "bjd_code": "B" + pnu, "sigungu_code": "11110"}
                for pnu, _ in items]
    monkeypatch.setattr(lvl.requests, "get",
                        lambda url, headers=None, timeout=None: _FakeResp(200, existing))
    bodies = []

    def fake_post(url, headers=None, data=None, timeout=None):
        bodies.append(json.loads(data.decode("utf-8")))
        return _FakeResp(201, text="ok")

    monkeypatch.setattr(lvl.requests, "post", fake_post)
    code = lvl.main(["--raw-dir", str(tmp_path), *argv_extra])
    return code, bodies


def test_main_보낸_본문_빈_칸_없음_배치_안_키_동일(tmp_path, monkeypatch, capsys):
    items = [
        (_PNU_A, _ROW),                                   # 6칸 다 있음
        (_PNU_B, dict(_ROW, lndcgrCodeNm="")),            # 지목만 빈 값
        (_PNU_C, {}),                                     # 6칸 전부 빈 값
    ]
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, items)
    assert code == 0
    assert len(bodies) == 2                               # 키 묶음 둘 → POST 두 번
    for body in bodies:
        assert len({tuple(sorted(r)) for r in body}) == 1  # 한 배치 안 키가 같다
        for r in body:
            assert None not in r.values()                 # None 을 보내지 않는다
            assert r["bjd_code"] == "B" + r["pnu"] and r["sigungu_code"] == "11110"
    rows = {r["pnu"]: r for body in bodies for r in body}
    assert _PNU_C not in rows                             # 빈 행은 안 보냄
    assert "jimok" not in rows[_PNU_B]
    expected_a = dict(lvl.build_parcel_update(_PNU_A, _ROW),
                      bjd_code="B" + _PNU_A, sigungu_code="11110")
    assert rows[_PNU_A] == expected_a                     # 다 있는 행은 수정 전과 같다
    out = capsys.readouterr().out
    assert "jimok 빈 칸(유지)" in out
    assert lvl.STAT_NOTHING_TO_SEND in out
    assert "parcel 갱신 완료: 2행" in out


def test_main_dry_run_요약에도_빈_칸_건수가_보인다(tmp_path, monkeypatch, capsys):
    items = [(_PNU_A, dict(_ROW, lndcgrCodeNm="")), (_PNU_B, dict(_ROW, lndcgrCodeNm="")),
             (_PNU_C, dict(_ROW, stdrYear=""))]
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, items, ["--dry-run"])
    assert code == 0 and bodies == []
    lines = capsys.readouterr().out.splitlines()
    jimok = [ln for ln in lines if "jimok 빈 칸(유지)" in ln]
    assert len(jimok) == 1 and jimok[0].split()[-1] == "2"
    pair = [ln for ln in lines if lvl.STAT_PRICE_PAIR_BROKEN in ln]
    assert len(pair) == 1 and pair[0].split()[-1] == "1"


def test_main_보낼_칸이_하나도_없으면_1(tmp_path, monkeypatch, capsys):
    """parcel 에는 있는데 전부 빈 값이면 '0건 = 이상 신호' 가드에 걸리되, 이유를 바로 말한다."""
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, [(_PNU_A, {})])
    assert code == 1 and bodies == []
    assert "보낼 칸이 없습니다" in capsys.readouterr().out


# ── 8. 검사 🟡 후속 (그집얼마 세션 549 · #410) ───────────────────────────────────────

_PAIR_ONLY_ROW = {"pblntfPclnd": "5000000", "stdrYear": ""}   # 지가만 있고 나머지 다 빈 값


def _count(lines, label):
    hit = [ln for ln in lines if label in ln]
    assert len(hit) == 1, hit
    return int(hit[0].split()[-1].replace(",", ""))


def test_main_쌍이_깨져_남은_칸이_0인_행은_보낼_칸_없음으로_센다(tmp_path, monkeypatch, capsys):
    """쌍 규칙으로 지가까지 빠지면 남는 칸이 0 — pnu·bjd·sigungu 만 든 행을 보내지 않고,
    「보낼 칸 없음」과 그중 쌍 때문에 빠진 수를 따로 센다."""
    items = [(_PNU_A, _ROW), (_PNU_B, _PAIR_ONLY_ROW)]
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, items)
    assert code == 0
    assert [r["pnu"] for body in bodies for r in body] == [_PNU_A]
    lines = capsys.readouterr().out.splitlines()
    assert _count(lines, lvl.STAT_NOTHING_TO_SEND) == 1
    assert _count(lines, lvl.STAT_NOTHING_PAIR_ONLY) == 1


def test_main_쌍만_깨져_0건이면_빈_값과_나눠_말한다(tmp_path, monkeypatch, capsys):
    """옛 문구는 쌍만 깨진 경우에도 「브이월드가 빈 값만 줌」이라고 했다."""
    items = [(_PNU_A, _PAIR_ONLY_ROW), (_PNU_B, {})]
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, items)
    assert code == 1 and bodies == []
    out = capsys.readouterr().out
    assert "브이월드가 빈 값만 줌 1개 · 지가·연도 한쪽만 있어 쌍 규칙으로 뺌 1개" in out


_YEAR_WARN = "기준연도 칸이 모든 필지에서 빈 값"


@pytest.mark.parametrize("b_year,expect_warn", [("", True), ("2026", False)])
def test_main_기준연도가_모든_필지에서_비면만_경고(tmp_path, monkeypatch, capsys,
                                                b_year, expect_warn):
    """연도 칸이 통째로 비면 쌍 규칙으로 지가가 전부 안 보내져 옛 값으로 남는다 — 요약에
    경고 한 줄(종료코드는 그대로 0). 일부 필지만 연도가 비면 경고하지 않는다."""
    items = [(_PNU_A, dict(_ROW, stdrYear="")), (_PNU_B, dict(_ROW, stdrYear=b_year))]
    code, _ = _run_main_capture_posts(tmp_path, monkeypatch, items)
    assert code == 0
    assert (_YEAR_WARN in capsys.readouterr().out) is expect_warn


def test_main_실패_글에_묶음_번호가_있다(tmp_path, monkeypatch):
    """키 묶음마다 배치 번호가 1부터 다시 매겨지므로, 묶음 번호가 같이 있어야 어느 묶음이
    실패했는지 안다."""
    _raw_many(tmp_path, [(_PNU_A, _ROW), (_PNU_B, dict(_ROW, lndcgrCodeNm=""))])
    monkeypatch.setattr(lvl, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    existing = [{"pnu": p, "bjd_code": "B", "sigungu_code": "S"} for p in (_PNU_A, _PNU_B)]
    monkeypatch.setattr(lvl.requests, "get",
                        lambda url, headers=None, timeout=None: _FakeResp(200, existing))
    responses = [_FakeResp(201, text="ok"), _FakeResp(400, text="bad")]
    monkeypatch.setattr(lvl.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: responses.pop(0))
    with pytest.raises(RuntimeError, match="묶음 2/2 · 배치 1/1 저장 실패"):
        lvl.main(["--raw-dir", str(tmp_path)])


def test_upsert_batch_재시도_글에도_묶음_이름이_붙는다(monkeypatch, capsys):
    monkeypatch.setattr(
        lvl.requests, "post",
        lambda url, headers=None, data=None, timeout=None: _FakeResp(503, text="x"),
    )
    with pytest.raises(RuntimeError, match="묶음 3/4 · 배치 1/1 저장 실패 — 재시도 3회 소진"):
        lvl.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
                         sleep=lambda s: None, label="묶음 3/4")
    assert "[parcel] 묶음 3/4 · 배치 1/1 전송 실패(시도 1/3)" in capsys.readouterr().out


def test_main_지가와_연도가_다_비면_연도_경고는_없다(tmp_path, monkeypatch, capsys):
    """지가까지 비면 쌍 규칙으로 잃는 지가가 없다 — 연도 칸 경고 대상이 아니다."""
    items = [(_PNU_A, dict(_ROW, pblntfPclnd="", stdrYear="")),
             (_PNU_B, dict(_ROW, pblntfPclnd="", stdrYear=""))]
    code, _ = _run_main_capture_posts(tmp_path, monkeypatch, items)
    assert code == 0
    assert _YEAR_WARN not in capsys.readouterr().out


def test_main_묶음_셋_중_둘째가_실패하면_묶음_2_3(tmp_path, monkeypatch):
    """k 와 K 가 다른 경우 — 번호 순서가 뒤바뀌면 「묶음 3/2」가 된다."""
    _raw_many(tmp_path, [(_PNU_A, _ROW), (_PNU_B, dict(_ROW, lndcgrCodeNm="")),
                         (_PNU_C, dict(_ROW, prposArea1Nm=""))])
    monkeypatch.setattr(lvl, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    existing = [{"pnu": p, "bjd_code": "B", "sigungu_code": "S"} for p in (_PNU_A, _PNU_B, _PNU_C)]
    monkeypatch.setattr(lvl.requests, "get",
                        lambda url, headers=None, timeout=None: _FakeResp(200, existing))
    responses = [_FakeResp(201, text="ok"), _FakeResp(400, text="bad"), _FakeResp(201, text="ok")]
    monkeypatch.setattr(lvl.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: responses.pop(0))
    with pytest.raises(RuntimeError, match="묶음 2/3 · 배치 1/1 저장 실패"):
        lvl.main(["--raw-dir", str(tmp_path)])


def test_upsert_batch_label_이_없으면_묶음_글자가_없다(monkeypatch, capsys):
    """label 을 안 주는 옛 호출부의 글은 그대로 「배치 i/N」뿐이다."""
    monkeypatch.setattr(lvl.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: _FakeResp(400, text="bad"))
    with pytest.raises(RuntimeError) as exc:
        lvl.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
                         sleep=lambda s: None)
    assert "parcel 배치 1/1 저장 실패" in str(exc.value) and "묶음" not in str(exc.value)
    monkeypatch.setattr(lvl.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: _FakeResp(503, text="x"))
    with pytest.raises(RuntimeError) as exc:
        lvl.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
                         sleep=lambda s: None)
    out = capsys.readouterr().out
    assert "[parcel] 배치 1/1 전송 실패(시도 1/3)" in out
    assert "묶음" not in out and "묶음" not in str(exc.value)
