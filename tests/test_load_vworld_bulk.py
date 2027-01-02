# -*- coding: utf-8 -*-
"""
scripts/collectors/load_vworld_bulk.py 단위 테스트

네트워크·Supabase 없이 순수 로직만 검증한다:
  1. build_col_index        — 필요한 컬럼 누락 감지 / BOM 제거
  2. build_parcel_update    — CSV 컬럼 → parcel 컬럼 매핑, 빈 값은 None(6칸 전부)
  3. discover_zip_files     — AL_D195_*.zip 만, 정렬해서
  4. scan_zip_file          — ★ 특수 블록 지번 스킵 / parcel 미보유 스킵 /
                               파일 내 중복 PNU 마지막 승 / 빈 값 None
  5. main()                 — dry-run 은 upsert 를 한 번도 부르지 않는다
  6. 빈 칸은 보내지 않는다  — 보낼 행에서 빈 칸 키 빼기 / 키 묶음별 POST /
                               보낼 칸 없는 행은 세기만
  7. 검사 후속              — 쌍 깨짐으로 0칸 / 연도 칸 통째 빈 값 경고 /
                               실패 글의 파일·묶음 번호 / 표본은 첫 zip
  8. 한 목록만              — scan_zip_file 은 rows + matched 만 돌려준다 /
                               보낸 본문 바이트가 줄이기 전과 같다
  9. 형 변환·빈 칸 빼기·키 묶음 — 빈 값과 0을 구분한다 / 지가와 연도는 한 쌍
 10. upsert_batch          — 5xx·네트워크 오류만 다시 보낸다 / 실패 글의 묶음 이름
 11. fetch_existing_parcels — 쪽을 넘겨도 행이 빠지지 않는다(keyset)

conftest.py를 새로 만들지 않기 위해 sys.path 조작은 이 파일 안에서만 한다.
"""

import csv
import io
import json
import os
import sys
import zipfile

import pytest

_COLLECTORS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts", "collectors",
)
_SCRIPTS_DIR = os.path.dirname(_COLLECTORS_DIR)
for _p in (_SCRIPTS_DIR, _COLLECTORS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import load_vworld_bulk as target  # noqa: E402


# ── 픽스처 도우미 (2026-08-10 실측 헤더 26컬럼 그대로) ────────────────────────

HEADER = [
    "고유번호", "법정동코드", "법정동명", "대장구분코드", "대장구분명",
    "지번", "토지일련번호", "기준연도", "기준월",
    "지목코드", "지목명", "토지면적",
    "용도지역코드1", "용도지역명1", "용도지역코드2", "용도지역명2",
    "토지이용상황코드", "토지이용상황", "지형높이코드", "지형높이",
    "지형형상코드", "지형형상", "도로접면코드", "도로접면",
    "공시지가", "데이터기준일자",
]


def make_row(**overrides):
    """HEADER 순서에 맞는 기본 행(list). 값은 서울 파일 실제 행 형태를 따랐다."""
    base = {
        "고유번호": "1111010100100010000", "법정동코드": "1111010100",
        "법정동명": "서울특별시 종로구 청운동", "대장구분코드": "1", "대장구분명": "일반",
        "지번": "1", "토지일련번호": "999999", "기준연도": "2026", "기준월": "01",
        "지목코드": "08", "지목명": "대", "토지면적": "15622.100000000",
        "용도지역코드1": "13", "용도지역명1": "제1종일반주거지역",
        "용도지역코드2": "00", "용도지역명2": "지정되지않음",
        "토지이용상황코드": "120", "토지이용상황": "연립",
        "지형높이코드": "03", "지형높이": "완경사",
        "지형형상코드": "05", "지형형상": "부정형",
        "도로접면코드": "06", "도로접면": "소로한면",
        "공시지가": "5432000", "데이터기준일자": "2026-05-12",
    }
    base.update(overrides)
    return [base[h] for h in HEADER]


def make_zip(tmp_path, filename, rows, header=HEADER, encoding="cp949"):
    """원본과 같은 구조(zip 1개 안에 CSV 1개, cp949)의 시험용 zip을 만든다."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    path = os.path.join(str(tmp_path), filename)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(filename.replace(".zip", ".csv"), buf.getvalue().encode(encoding))
    return path


# parcel 이 이미 갖고 있는 PNU (pnu -> (bjd_code, sigungu_code))
EXISTING = {"1111010100100010000": ("1111010100", "11110")}


# ── 1. build_col_index ───────────────────────────────────────────────────────


def test_build_col_index_ok():
    idx = target.build_col_index(HEADER, "t.zip")
    assert idx["고유번호"] == 0
    assert idx["공시지가"] == HEADER.index("공시지가")


def test_build_col_index_missing_raises():
    bad = [h for h in HEADER if h != "도로접면"]
    with pytest.raises(target.MissingColumnsError) as exc:
        target.build_col_index(bad, "t.zip")
    assert "도로접면" in exc.value.missing_cols


def test_build_col_index_strips_bom():
    h = list(HEADER)
    h[0] = "\ufeff" + h[0]
    idx = target.build_col_index(h, "t.zip")
    assert "고유번호" in idx


# ── 2. build_parcel_update ───────────────────────────────────────────────────


def test_build_parcel_update_매핑():
    idx = target.build_col_index(HEADER, "t.zip")
    rec = target.build_parcel_update("1111010100100010000", make_row(), idx)
    assert rec["pnu"] == "1111010100100010000"
    assert rec["jimok"] == "대"
    assert rec["use_zone"] == "제1종일반주거지역"       # 용도지역명1 을 쓴다(2는 무시)
    assert rec["road_contact"] == "소로한면"            # 코드가 아니라 이름
    assert rec["land_price"] == 5432000
    assert rec["land_price_year"] == 2026
    assert rec["land_area_m2"] == pytest.approx(15622.1)


def test_build_parcel_update_중간값_updates_에는_빈_칸_키도_남는다():
    """build_parcel_update 는 6칸을 전부 담는다(빈 값은 None) — 중간값(updates) 이야기다.
    보내는 행(rows)에서 빈 칸의 키를 빼는 일은 scan_zip_file 이 drop_empty_cols 로 한다
    — 아래 6절 시험."""
    idx = target.build_col_index(HEADER, "t.zip")
    row = make_row(지목명="", 용도지역명1="", 도로접면="", 공시지가="", 기준연도="", 토지면적="")
    rec = target.build_parcel_update("1111010100100010000", row, idx)
    for col in target.FILLABLE_COLS:
        assert col in rec and rec[col] is None


def test_build_parcel_update_공시지가_0은_값이다():
    idx = target.build_col_index(HEADER, "t.zip")
    rec = target.build_parcel_update("X", make_row(공시지가="0"), idx)
    assert rec["land_price"] == 0        # None 으로 만들면 '결측'과 섞인다


# ── 3. discover_zip_files ────────────────────────────────────────────────────


def test_discover_zip_files_filters_and_sorts(tmp_path):
    for name in ("AL_D195_41_20260519.zip", "AL_D195_11_20260519.zip",
                 "CH_D195_11_20260519.zip", "메모.txt"):
        open(os.path.join(str(tmp_path), name), "wb").close()
    got = [os.path.basename(p) for p in target.discover_zip_files(str(tmp_path))]
    assert got == ["AL_D195_11_20260519.zip", "AL_D195_41_20260519.zip"]


def test_discover_zip_files_없는_폴더는_빈_목록(tmp_path):
    assert target.discover_zip_files(os.path.join(str(tmp_path), "없음")) == []


# ── 4. scan_zip_file ─────────────────────────────────────────────────────────


def test_scan_zip_file_기본(tmp_path):
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row()])
    res = target.scan_zip_file(path, EXISTING)
    assert res["stats"]["rows"] == 1
    assert res["matched"] == 1
    assert [r["pnu"] for r in res["rows"]] == ["1111010100100010000"]
    assert "updates" not in res                # 6칸 전부 담은 중간 목록은 밖에 안 내보낸다
    rec = res["rows"][0]
    assert rec["bjd_code"] == "1111010100"     # DB 값을 그대로 되돌려 넣는다
    assert rec["sigungu_code"] == "11110"
    assert res["filled"]["road_contact"] == 1


def test_scan_zip_file_특수_블록_지번은_건너뛰고_센다(tmp_path):
    """전국 33,276건(0.09%) 실측 — `중`·`단`·`주` 등 문자가 섞인 고유번호."""
    rows = [make_row(), make_row(고유번호="111101010010001중00")]
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", rows)
    res = target.scan_zip_file(path, EXISTING)
    assert res["stats"]["invalid_pnu"] == 1
    assert res["matched"] == 1 and len(res["rows"]) == 1


def test_scan_zip_file_19자리가_아니어도_건너뛴다(tmp_path):
    rows = [make_row(고유번호="11110101001000100")]     # 17자리
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", rows)
    res = target.scan_zip_file(path, EXISTING)
    assert res["stats"]["invalid_pnu"] == 1
    assert res["matched"] == 0 and res["rows"] == []


def test_scan_zip_file_parcel에_없는_PNU는_만들지_않는다(tmp_path):
    """분모 오염 방지 — parcel 에 있는 필지만 채운다."""
    rows = [make_row(), make_row(고유번호="4113510300100010000")]
    path = make_zip(tmp_path, "AL_D195_41_20260519.zip", rows)
    res = target.scan_zip_file(path, EXISTING)
    assert res["stats"]["not_in_parcel"] == 1
    assert res["matched"] == 1
    assert [r["pnu"] for r in res["rows"]] == ["1111010100100010000"]


def test_scan_zip_file_파일_내_중복은_마지막_행이_이긴다(tmp_path):
    rows = [make_row(공시지가="111"), make_row(공시지가="222")]
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", rows)
    res = target.scan_zip_file(path, EXISTING)
    assert res["stats"]["dup_in_file"] == 1
    assert res["matched"] == 1                     # 중복은 매칭 수도 부풀리지 않는다
    assert [r["land_price"] for r in res["rows"]] == [222]
    assert res["filled"]["land_price"] == 1        # 중복이 채움 통계를 부풀리지 않는다


def test_scan_zip_file_빈_값은_None(tmp_path):
    """빈 값은 None 으로 읽혀(build_parcel_update — 2절) 보낼 행에서 그 키가 빠진다."""
    rows = [make_row(도로접면="", 공시지가="")]
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", rows)
    res = target.scan_zip_file(path, EXISTING)
    rec = res["rows"][0]
    assert "road_contact" not in rec and "land_price" not in rec
    assert res["filled"]["road_contact"] == 0
    assert res["filled"]["jimok"] == 1


def test_scan_zip_file_칸_수_다른_행은_건너뛰고_센다(tmp_path):
    path = os.path.join(str(tmp_path), "AL_D195_11_20260519.zip")
    body = ",".join(HEADER) + "\n" + ",".join(make_row()) + "\n" + "짧은행,두칸\n"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("AL_D195_11_20260519.csv", body.encode("cp949"))
    res = target.scan_zip_file(path, EXISTING)
    assert res["stats"]["col_mismatch"] == 1
    assert res["matched"] == 1 and len(res["rows"]) == 1


def test_scan_zip_file_컬럼이_없으면_에러(tmp_path):
    bad = [h for h in HEADER if h != "공시지가"]
    row = [v for h, v in zip(HEADER, make_row()) if h != "공시지가"]
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [row], header=bad)
    with pytest.raises(target.MissingColumnsError):
        target.scan_zip_file(path, EXISTING)


def test_scan_zip_file_빈_CSV는_에러(tmp_path):
    path = os.path.join(str(tmp_path), "AL_D195_11_20260519.zip")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("AL_D195_11_20260519.csv", b"")
    with pytest.raises(target.EmptyFileError):
        target.scan_zip_file(path, EXISTING)


def test_scan_zip_file_CSV가_2개면_에러(tmp_path):
    path = os.path.join(str(tmp_path), "AL_D195_11_20260519.zip")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("a.csv", ",".join(HEADER).encode("cp949"))
        zf.writestr("b.csv", ",".join(HEADER).encode("cp949"))
    with pytest.raises(ValueError, match="CSV가 1개가 아닙니다"):
        target.scan_zip_file(path, EXISTING)


# ── 5. main() (Supabase 는 흉내만 — 실제 네트워크 없음) ──────────────────────


def _patch_supabase(monkeypatch, upsert_calls):
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels", lambda base_url, headers: dict(EXISTING))

    def fake_upsert(base_url, headers, table, rows, batch_size=500, **kw):
        upsert_calls.append((table, len(rows)))
        return len(rows)

    monkeypatch.setattr(target, "upsert_batch", fake_upsert)


def test_main_dry_run_은_한_번도_쓰지_않는다(tmp_path, monkeypatch):
    make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row()])
    calls = []
    _patch_supabase(monkeypatch, calls)
    assert target.main(["--raw-dir", str(tmp_path), "--dry-run"]) == 0
    assert calls == []


def test_main_파일마다_따로_보낸다(tmp_path, monkeypatch):
    """시도 파일 1개를 다 읽을 때마다 보내고 버퍼를 비운다(메모리 폭주 방지)."""
    make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row()])
    make_zip(tmp_path, "AL_D195_41_20260519.zip", [make_row()])
    calls = []
    _patch_supabase(monkeypatch, calls)
    assert target.main(["--raw-dir", str(tmp_path)]) == 0
    assert calls == [("parcel", 1), ("parcel", 1)]


def test_main_zip이_없으면_1(tmp_path, monkeypatch):
    calls = []
    _patch_supabase(monkeypatch, calls)
    assert target.main(["--raw-dir", str(tmp_path)]) == 1
    assert calls == []


def test_main_실적재인데_갱신대상_0건이면_1(tmp_path, monkeypatch, capsys):
    """결함 3 — [A] 전국 시드 전에 실수로 이 스크립트를 먼저 돌리면 parcel에
    PNU가 하나도 없어 전량이 '미보유'로 세어지는데, 이때 조용히 exit 0으로
    끝나면 안 된다(형제 load_sangkwon_snapshot.py의 '적재할 행이 없습니다'
    가드와 같은 취지). 되돌리면 이 테스트가 빨간불이 된다(return 0으로 통과).
    """
    make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row()])
    calls = []
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels", lambda base_url, headers: {})  # parcel 비어있음
    monkeypatch.setattr(target, "upsert_batch", lambda *a, **kw: calls.append(1) or 0)

    assert target.main(["--raw-dir", str(tmp_path)]) == 1
    assert calls == []                       # 보낼 게 없으니 upsert 자체가 호출 안 됨
    assert "전국 시드" in capsys.readouterr().out


def test_main_dry_run은_갱신대상_0건이어도_0(tmp_path, monkeypatch):
    """--dry-run은 '미리보기'이므로 결함 3의 가드 대상이 아니다 — 갱신 0건도 정상 종료."""
    make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row()])
    calls = []
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels", lambda base_url, headers: {})
    monkeypatch.setattr(target, "upsert_batch", lambda *a, **kw: calls.append(1) or 0)

    assert target.main(["--raw-dir", str(tmp_path), "--dry-run"]) == 0
    assert calls == []


def test_parse_args_기본값():
    a = target.parse_args([])
    assert a.raw_dir is None and a.period_key is None and a.dry_run is False
    b = target.parse_args(["--dry-run", "--period-key", "202605"])
    assert b.dry_run is True and b.period_key == "202605"


# ── 6. 빈 칸은 보내지 않는다 (#411 · 그집얼마 세션 549) ──
# 옛 코드는 CSV 가 빈 값으로 준 칸을 None 그대로 upsert 해서 DB 에 있던 값을 NULL 로
# 덮었다(merge-duplicates 는 보낸 칸을 바꾼다). 이제 빈 칸의 키는 빼고, 키 묶음이 같은
# 행끼리만 한 배치(POST 한 번)로 보낸다.

_PNU_A = "1111010100100010000"
_PNU_B = "1111010100100020000"
_PNU_C = "1111010100100030000"
_PNU_D = "1111010100100040000"
_PNU_E = "1111010100100050000"
_ALL_EMPTY = dict(지목명="", 용도지역명1="", 도로접면="", 공시지가="", 기준연도="", 토지면적="")


def _existing(*pnus):
    return {p: ("B" + p[:8], p[:5]) for p in pnus}


def test_칸_이름과_지가쌍이_빈_칸_빼기와_같다():
    """drop_empty_cols 는 FILL_COLS·PRICE_PAIR 로 판정한다 — CSV 에서 채우는 칸(COL_MAP)이
    거기 없으면 None 이어도 빠지지 않는다."""
    assert target.FILLABLE_COLS == target.FILL_COLS
    assert set(target.PRICE_PAIR) <= set(target.FILLABLE_COLS)


def test_scan_zip_file_빈_칸은_보낼_행에서_키를_뺀다(tmp_path):
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row(지목명="")])
    res = target.scan_zip_file(path, EXISTING)
    assert len(res["rows"]) == 1
    sent = res["rows"][0]
    assert "jimok" not in sent and None not in sent.values()
    assert sent["land_price"] == 5432000                 # 값이 있는 칸은 그대로 보낸다
    assert sent["bjd_code"] == "1111010100" and sent["sigungu_code"] == "11110"
    assert res["filled"]["jimok"] == 0 and res["filled"]["road_contact"] == 1
    assert res["empty"]["jimok 빈 칸(유지)"] == 1


def test_scan_zip_file_값이_다_있는_행은_수정_전과_같다(tmp_path):
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row()])
    res = target.scan_zip_file(path, EXISTING)
    idx = target.build_col_index(HEADER, "t.zip")
    expected = dict(target.build_parcel_update(_PNU_A, make_row(), idx),
                    bjd_code="1111010100", sigungu_code="11110")
    assert res["rows"] == [expected]                     # 옛 코드가 보내던 dict 그대로
    assert set(res["rows"][0]) == {"pnu", "bjd_code", "sigungu_code", *target.FILLABLE_COLS}
    assert sum(res["empty"].values()) == 0


def test_scan_zip_file_0은_값이다(tmp_path):
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row(공시지가="0", 토지면적="0")])
    sent = target.scan_zip_file(path, EXISTING)["rows"][0]
    assert sent["land_price"] == 0 and sent["land_area_m2"] == 0.0


@pytest.mark.parametrize("price,year", [("5432000", ""), ("", "2026")])
def test_scan_zip_file_지가와_기준연도는_한_쌍(tmp_path, price, year):
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row(공시지가=price, 기준연도=year)])
    res = target.scan_zip_file(path, EXISTING)
    sent = res["rows"][0]
    assert "land_price" not in sent and "land_price_year" not in sent
    assert sent["jimok"] == "대"                         # 다른 칸은 그대로 보낸다
    assert res["empty"][target.STAT_PRICE_PAIR_BROKEN] == 1
    assert res["filled"]["land_price"] == 0


def test_scan_zip_file_보낼_칸이_없는_행은_안_보내고_센다(tmp_path):
    rows = [make_row(), make_row(고유번호=_PNU_C, **_ALL_EMPTY)]
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", rows)
    res = target.scan_zip_file(path, _existing(_PNU_A, _PNU_C))
    assert [r["pnu"] for r in res["rows"]] == [_PNU_A]
    assert res["empty"][target.STAT_NOTHING_TO_SEND] == 1
    assert res["matched"] == 2                           # 매칭(parcel 보유)에는 센다


def _run_main_capture_posts(tmp_path, monkeypatch, files, existing, argv_extra=()):
    """진짜 main → scan_zip_file → upsert_batch → _post_batch_with_retry 흐름.
    parcel 목록 읽기와 가장 아래 requests.post 만 가짜. files = [(파일명, [행…]), …]."""
    for name, rows in files:
        make_zip(tmp_path, name, rows)
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels", lambda base_url, headers: dict(existing))
    bodies = []

    def fake_post(url, headers=None, data=None, timeout=None):
        bodies.append(json.loads(data.decode("utf-8")))

        class _R:
            status_code = 201
            text = "ok"
        return _R()

    monkeypatch.setattr(target.requests, "post", fake_post)
    code = target.main(["--raw-dir", str(tmp_path), *argv_extra])
    return code, bodies


def test_main_보낸_본문_빈_칸_없음_배치_안_키_동일_파일_흐름(tmp_path, monkeypatch, capsys):
    files = [
        ("AL_D195_11_20260519.zip", [
            make_row(고유번호=_PNU_A),                    # 6칸 다 있음
            make_row(고유번호=_PNU_B, 지목명=""),         # 지목만 빈 값
            make_row(고유번호=_PNU_C, **_ALL_EMPTY),      # 6칸 전부 빈 값 → 안 보냄
            make_row(고유번호=_PNU_E, 지목명=""),         # B 와 같은 키 묶음
        ]),
        ("AL_D195_41_20260519.zip", [make_row(고유번호=_PNU_D)]),
    ]
    existing = _existing(_PNU_A, _PNU_B, _PNU_C, _PNU_D, _PNU_E)
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, files, existing)
    assert code == 0
    # 파일 1: 키 묶음 둘 → POST 두 번([A], [B, E]) · 파일 2: POST 한 번([D])
    assert [[r["pnu"] for r in b] for b in bodies] == [[_PNU_A], [_PNU_B, _PNU_E], [_PNU_D]]
    for body in bodies:
        assert len({tuple(sorted(r)) for r in body}) == 1  # 한 배치 안 키가 같다
        for r in body:
            assert None not in r.values()                  # None 을 보내지 않는다
            assert (r["bjd_code"], r["sigungu_code"]) == existing[r["pnu"]]
    rows = {r["pnu"]: r for body in bodies for r in body}
    assert _PNU_C not in rows
    assert "jimok" not in rows[_PNU_B] and "jimok" not in rows[_PNU_E]
    idx = target.build_col_index(HEADER, "t.zip")
    expected_a = dict(target.build_parcel_update(_PNU_A, make_row(고유번호=_PNU_A), idx),
                      bjd_code=existing[_PNU_A][0], sigungu_code=existing[_PNU_A][1])
    assert rows[_PNU_A] == expected_a                      # 다 있는 행은 수정 전과 같다
    lines = capsys.readouterr().out.splitlines()
    jimok = [ln for ln in lines if "jimok 빈 칸(유지)" in ln]
    assert len(jimok) == 1 and jimok[0].split()[-1] == "3"  # B·E·C
    nothing = [ln for ln in lines if target.STAT_NOTHING_TO_SEND in ln]
    assert len(nothing) == 1 and nothing[0].split()[-1] == "1"
    assert "parcel 갱신 완료: 4행" in lines              # 보낸 본문 합계(1+2+1) = 요약 숫자
    assert sum(len(b) for b in bodies) == 4
    matched = [ln for ln in lines if "parcel 과 맞은 필지" in ln]
    assert len(matched) == 1 and matched[0].split()[-1] == "5"  # 매칭 수(보낼 칸 없는 C 포함)
    assert not any("갱신 대상" in ln for ln in lines)     # 두 뜻으로 쓰이던 말은 bulk 에서 뺐다


def test_main_dry_run_요약에도_빈_칸_건수가_보인다(tmp_path, monkeypatch, capsys):
    files = [("AL_D195_11_20260519.zip", [make_row(고유번호=_PNU_A, 기준연도=""),
                                           make_row(고유번호=_PNU_C, **_ALL_EMPTY)])]
    code, bodies = _run_main_capture_posts(
        tmp_path, monkeypatch, files, _existing(_PNU_A, _PNU_C), ["--dry-run"])
    assert code == 0 and bodies == []
    lines = capsys.readouterr().out.splitlines()
    pair = [ln for ln in lines if target.STAT_PRICE_PAIR_BROKEN in ln]
    assert len(pair) == 1 and pair[0].split()[-1] == "1"
    nothing = [ln for ln in lines if target.STAT_NOTHING_TO_SEND in ln]
    assert len(nothing) == 1 and nothing[0].split()[-1] == "1"
    assert any("(빈 칸 — 기존 값 유지)" in ln for ln in lines)   # 표본도 보낸 행 기준


def test_main_보낼_칸이_하나도_없으면_1(tmp_path, monkeypatch, capsys):
    """parcel 에는 있는데 전부 빈 값이면 조용히 성공하지 않는다."""
    files = [("AL_D195_11_20260519.zip", [make_row(**_ALL_EMPTY)])]
    code, bodies = _run_main_capture_posts(tmp_path, monkeypatch, files, EXISTING)
    assert code == 1 and bodies == []
    out = capsys.readouterr().out
    assert "보낼 칸이 없습니다" in out
    # 「갱신 완료: 0행」 바로 뒤에 「갱신 대상이 0건」이 오던 모순 대신, 보낼 값이 없다고 말한다
    assert "[에러] 보낼 값이 있는 필지가 0건입니다." in out
    assert "갱신 대상" not in out


# ── 7. 검사 🟡 후속 (그집얼마 세션 549 · #411) ───────────────────────────────────────


def test_scan_zip_file_쌍이_깨져_남은_칸이_0인_행은_안_보내고_센다(tmp_path):
    """지가만 있고 기준연도·나머지 칸이 빈 행 — 쌍 규칙으로 지가도 빠져 보낼 칸이 0 이 된다.
    pnu·bjd·sigungu 만 든 행을 보내지 않고, 쌍 때문에 빠진 것으로 따로 센다."""
    row = make_row(고유번호=_PNU_C, **dict(_ALL_EMPTY, 공시지가="5432000"))
    path = make_zip(tmp_path, "AL_D195_11_20260519.zip", [make_row(), row])
    res = target.scan_zip_file(path, _existing(_PNU_A, _PNU_C))
    assert [r["pnu"] for r in res["rows"]] == [_PNU_A]
    assert res["empty"][target.STAT_NOTHING_TO_SEND] == 1
    assert res["empty"][target.STAT_NOTHING_PAIR_ONLY] == 1
    assert res["empty"][target.STAT_PRICE_PAIR_BROKEN] == 1


_YEAR_WARN = "기준연도 칸이 모든 필지에서 빈 값"


@pytest.mark.parametrize("second_year,expect_warn", [("", True), ("2026", False)])
def test_main_기준연도가_모든_zip_에서_비면만_경고(tmp_path, monkeypatch, capsys,
                                                 second_year, expect_warn):
    """연도 칸이 통째로 비면 쌍 규칙으로 지가가 전부 안 보내져 옛 값으로 남는다 — 요약에
    경고 한 줄(종료코드는 그대로 0). 한 zip 이라도 연도가 있으면 경고하지 않는다."""
    files = [("AL_D195_11_20260519.zip", [make_row(고유번호=_PNU_A, 기준연도="")]),
             ("AL_D195_41_20260519.zip", [make_row(고유번호=_PNU_D, 기준연도=second_year)])]
    code, _ = _run_main_capture_posts(tmp_path, monkeypatch, files, _existing(_PNU_A, _PNU_D))
    assert code == 0
    assert (_YEAR_WARN in capsys.readouterr().out) is expect_warn


def test_main_실패_글에_파일과_묶음_번호가_있다(tmp_path, monkeypatch):
    """키 묶음마다 배치 번호가 1부터 다시 매겨지므로, 실패 글에 파일·묶음 번호가 같이 있어야
    어느 묶음이 실패했는지 안다."""
    make_zip(tmp_path, "AL_D195_11_20260519.zip",
             [make_row(고유번호=_PNU_A), make_row(고유번호=_PNU_B, 지목명="")])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels",
                        lambda base_url, headers: _existing(_PNU_A, _PNU_B))
    codes = [201, 400]                                     # 첫 묶음은 성공, 둘째 묶음은 4xx

    def fake_post(url, headers=None, data=None, timeout=None):
        class _R:
            status_code = codes.pop(0)
            text = "bad"
        return _R()

    monkeypatch.setattr(target.requests, "post", fake_post)
    with pytest.raises(RuntimeError, match="AL_D195_11_20260519.zip 묶음 2/2 · 배치 1/1"):
        target.main(["--raw-dir", str(tmp_path)])


def test_main_표본은_첫_zip_의_첫_행이다(tmp_path, monkeypatch, capsys):
    """표본은 보낼 행이 있는 첫 zip 기준이다 — 뒤 zip 이 덮지 않는다(지금 동작 고정)."""
    files = [("AL_D195_11_20260519.zip", [make_row(고유번호=_PNU_A, 지목명="")]),
             ("AL_D195_41_20260519.zip", [make_row(고유번호=_PNU_D)])]
    _run_main_capture_posts(tmp_path, monkeypatch, files, _existing(_PNU_A, _PNU_D), ["--dry-run"])
    lines = capsys.readouterr().out.splitlines()
    sample = [ln for ln in lines if "[ 표본 1건 ]" in ln]
    assert len(sample) == 1 and sample[0].split()[-1] == _PNU_A


def test_main_지가와_연도가_다_비면_연도_경고는_없다(tmp_path, monkeypatch, capsys):
    """지가까지 비면 쌍 규칙으로 잃는 지가가 없다 — 연도 칸 경고 대상이 아니다."""
    files = [("AL_D195_11_20260519.zip", [make_row(고유번호=_PNU_A, 공시지가="", 기준연도="")]),
             ("AL_D195_41_20260519.zip", [make_row(고유번호=_PNU_D, 공시지가="", 기준연도="")])]
    code, _ = _run_main_capture_posts(tmp_path, monkeypatch, files, _existing(_PNU_A, _PNU_D))
    assert code == 0
    assert _YEAR_WARN not in capsys.readouterr().out


def test_main_연도_경고는_회차_전체로_판정한다(tmp_path, monkeypatch, capsys):
    """첫 zip 에만 연도가 있고 끝 zip 은 지가만 있어도, 회차 전체로는 연도가 있으니 경고 없음
    (끝 zip 만 보고 판정하면 경고가 잘못 뜬다)."""
    files = [("AL_D195_11_20260519.zip", [make_row(고유번호=_PNU_A)]),
             ("AL_D195_41_20260519.zip", [make_row(고유번호=_PNU_D, 기준연도="")])]
    code, _ = _run_main_capture_posts(tmp_path, monkeypatch, files, _existing(_PNU_A, _PNU_D))
    assert code == 0
    assert _YEAR_WARN not in capsys.readouterr().out


# ── 8. 한 목록만 들고 다닌다 (그집얼마 세션 549 후속 · #411 검사 🟡2) ──────────────────
# scan_zip_file 이 6칸 전부 담은 중간 목록(updates)과 보낼 행(rows)을 둘 다 돌려주던 것을
# rows 한 목록 + 매칭 수(matched)로 줄였다. 보내는 본문은 바이트 하나 바뀌면 안 된다 —
# 아래 기대 본문은 줄이기 전 판(6492fa1)으로 뽑아 박은 것이다.

_PNU_F = "1111010100100060000"
_TAIL = '"bjd_code": "B11110101", "sigungu_code": "11110"}'
_KOR = '"use_zone": "제1종일반주거지역", "road_contact": "소로한면", '
_EXPECTED_BODIES = [
    ('[{"pnu": "1111010100100010000", "jimok": "대", ' + _KOR
     + '"land_price": 222, "land_price_year": 2026, "land_area_m2": 15622.1, ' + _TAIL + ']'),
    ('[{"pnu": "1111010100100020000", ' + _KOR
     + '"land_price": 5432000, "land_price_year": 2026, "land_area_m2": 15622.1, ' + _TAIL
     + ', {"pnu": "1111010100100050000", ' + _KOR
     + '"land_price": 5432000, "land_price_year": 2026, "land_area_m2": 15622.1, ' + _TAIL + ']'),
    ('[{"pnu": "1111010100100040000", "jimok": "대", ' + _KOR
     + '"land_price": 0, "land_price_year": 2026, "land_area_m2": 0.0, ' + _TAIL + ']'),
    ('[{"pnu": "1111010100100060000", "jimok": "대", ' + _KOR
     + '"land_area_m2": 15622.1, ' + _TAIL + ']'),
]


def test_main_보낸_본문_바이트가_줄이기_전과_같다(tmp_path, monkeypatch):
    """다 있음 · 빈 칸 · 전부 빈 값 · 파일 내 중복(마지막 행이 이김 · 자리는 처음 자리) ·
    0 은 값 · 지가·연도 쌍 깨짐을 두 zip 에 섞어, POST 본문 바이트를 그대로 대조한다."""
    files = [
        ("AL_D195_11_20260519.zip", [
            make_row(고유번호=_PNU_A, 공시지가="111"),
            make_row(고유번호=_PNU_B, 지목명=""),
            make_row(고유번호=_PNU_C, **_ALL_EMPTY),
            make_row(고유번호=_PNU_E, 지목명=""),
            make_row(고유번호=_PNU_A, 공시지가="222"),
        ]),
        ("AL_D195_41_20260519.zip", [
            make_row(고유번호=_PNU_D, 공시지가="0", 토지면적="0"),
            make_row(고유번호=_PNU_F, 기준연도=""),
        ]),
    ]
    for name, rows in files:
        make_zip(tmp_path, name, rows)
    existing = _existing(_PNU_A, _PNU_B, _PNU_C, _PNU_D, _PNU_E, _PNU_F)
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels", lambda base_url, headers: dict(existing))
    datas = []

    def fake_post(url, headers=None, data=None, timeout=None):
        datas.append(data)

        class _R:
            status_code = 201
            text = "ok"
        return _R()

    monkeypatch.setattr(target.requests, "post", fake_post)
    assert target.main(["--raw-dir", str(tmp_path)]) == 0
    assert datas == [s.encode("utf-8") for s in _EXPECTED_BODIES]


# ── 9. 형 변환 · 빈 칸 빼기 · 키 묶음 (2027-01-02 걷어낸 API 적재기 시험에서 옮김) ──────
# 옛 시험은 API 응답 한 행으로 만들었다 — 여기서는 같은 값을 CSV 한 행으로 준다.


@pytest.mark.parametrize("raw,expected", [
    ("18400000", 18400000), (" 2026 ", 2026), ("493.9", 493),
    ("0", 0),                      # 0은 값이다 — None으로 만들면 안 된다
    ("", None), (None, None), ("없음", None),
])
def test_to_int(raw, expected):
    assert target.to_int(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("493.9", 493.9), ("0", 0.0), ("", None), (None, None), ("x", None),
])
def test_to_float(raw, expected):
    assert target.to_float(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("광대소각", "광대소각"), ("  대  ", "대"), ("", None), (None, None),
])
def test_clean_text(raw, expected):
    assert target.clean_text(raw) == expected


def _build(**overrides):
    idx = target.build_col_index(HEADER, "t.zip")
    return target.build_parcel_update(_PNU_A, make_row(**overrides), idx)


def _sent(**overrides):
    rec, _ = target.drop_empty_cols(_build(**overrides))
    return rec


def test_빈_칸은_키를_뺀다():
    rec = _sent(지목명="")
    assert "jimok" not in rec
    assert rec["land_price"] == 5432000 and rec["land_price_year"] == 2026


def test_값이_다_있는_행은_수정_전과_같다():
    full = _build()
    rec, dropped = target.drop_empty_cols(full)
    assert rec == full and dropped == []


def test_0은_값이다():
    rec = _sent(공시지가="0", 토지면적="0")
    assert rec["land_price"] == 0 and rec["land_area_m2"] == 0.0


@pytest.mark.parametrize("price,year", [("5000000", ""), ("", "2026")])
def test_지가와_기준연도는_한_쌍(price, year):
    rec = _sent(공시지가=price, 기준연도=year)
    assert "land_price" not in rec and "land_price_year" not in rec
    assert rec["jimok"] == "대"                       # 다른 칸은 그대로 보낸다


def test_6칸이_전부_비면_보낼_칸이_없다():
    rec, dropped = target.drop_empty_cols(_build(**_ALL_EMPTY))
    assert rec == {"pnu": _PNU_A}
    assert dropped == list(target.FILL_COLS)


def test_group_by_keys_키_묶음이_같은_행끼리():
    a = {"pnu": "1", "jimok": "대"}
    b = {"pnu": "2", "land_price": 1}
    c = {"jimok": "답", "pnu": "3"}                    # 키 순서만 다르면 같은 묶음
    assert target.group_by_keys([a, b, c]) == [[a, c], [b]]


# ── 10. upsert_batch 재시도 (결함 1 — docs/decisions/0005 §[A] 결정 2) ────────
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

    monkeypatch.setattr(target.requests, "post", fake_post)
    sleeps = []
    sent = target.upsert_batch(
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
            raise target.requests.exceptions.ConnectionError("boom")
        return _FakeResp(201, text="ok")

    monkeypatch.setattr(target.requests, "post", fake_post)
    sent = target.upsert_batch(
        "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
        sleep=lambda s: None,
    )
    assert sent == 1
    assert state["n"] == 2


def test_upsert_batch_5xx_재시도_소진하면_예외(monkeypatch):
    monkeypatch.setattr(
        target.requests, "post",
        lambda url, headers=None, data=None, timeout=None: _FakeResp(500, text="boom"),
    )
    sleeps = []
    with pytest.raises(RuntimeError, match="재시도 3회 소진"):
        target.upsert_batch(
            "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
            sleep=sleeps.append,
        )
    assert sleeps == [2, 4]


def test_upsert_batch_4xx는_재시도_없이_즉시_실패(monkeypatch):
    calls = []

    def fake_post(url, headers=None, data=None, timeout=None):
        calls.append(url)
        return _FakeResp(400, text="bad")

    monkeypatch.setattr(target.requests, "post", fake_post)
    with pytest.raises(RuntimeError, match="저장 실패"):
        target.upsert_batch(
            "https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
            sleep=lambda s: None,
        )
    assert len(calls) == 1


# ── 11. fetch_existing_parcels keyset 페이지네이션 (결함 2) ───────────────────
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

    monkeypatch.setattr(target.requests, "get", fake_get)
    result = target.fetch_existing_parcels("https://x.supabase.co", {"apikey": "k"}, page_size=1000)

    assert len(result) == 2500
    assert set(result) == set(all_pnus)
    assert result[all_pnus[0]] == ("B", "S")
    assert len(requested_urls) == 3
    assert "pnu=gt." not in requested_urls[0]           # 첫 페이지는 커서 없음
    assert "pnu=gt.{}".format(all_pnus[999]) in requested_urls[1]
    assert "pnu=gt.{}".format(all_pnus[1999]) in requested_urls[2]
    assert "offset=" not in requested_urls[0] + requested_urls[1] + requested_urls[2]


def test_fetch_existing_parcels_빈_결과는_빈_dict(monkeypatch):
    monkeypatch.setattr(target.requests, "get",
                        lambda url, headers=None, timeout=None: _FakeResp(200, []))
    assert target.fetch_existing_parcels("https://x.supabase.co", {"apikey": "k"}) == {}


def test_fetch_existing_parcels_HTTP_오류면_예외(monkeypatch):
    monkeypatch.setattr(
        target.requests, "get",
        lambda url, headers=None, timeout=None: _FakeResp(500, [], text="boom"),
    )
    with pytest.raises(RuntimeError, match="parcel 조회 실패"):
        target.fetch_existing_parcels("https://x.supabase.co", {"apikey": "k"})


def test_upsert_batch_재시도_글에도_묶음_이름이_붙는다(monkeypatch, capsys):
    monkeypatch.setattr(
        target.requests, "post",
        lambda url, headers=None, data=None, timeout=None: _FakeResp(503, text="x"),
    )
    with pytest.raises(RuntimeError, match="묶음 3/4 · 배치 1/1 저장 실패 — 재시도 3회 소진"):
        target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
                         sleep=lambda s: None, label="묶음 3/4")
    assert "[parcel] 묶음 3/4 · 배치 1/1 전송 실패(시도 1/3)" in capsys.readouterr().out


def test_upsert_batch_label_이_없으면_묶음_글자가_없다(monkeypatch, capsys):
    """label 을 안 주는 옛 호출부의 글은 그대로 「배치 i/N」뿐이다."""
    monkeypatch.setattr(target.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: _FakeResp(400, text="bad"))
    with pytest.raises(RuntimeError) as exc:
        target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
                         sleep=lambda s: None)
    assert "parcel 배치 1/1 저장 실패" in str(exc.value) and "묶음" not in str(exc.value)
    monkeypatch.setattr(target.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: _FakeResp(503, text="x"))
    with pytest.raises(RuntimeError) as exc:
        target.upsert_batch("https://x.supabase.co", {"apikey": "k"}, "parcel", [{"pnu": "1"}],
                         sleep=lambda s: None)
    out = capsys.readouterr().out
    assert "[parcel] 배치 1/1 전송 실패(시도 1/3)" in out
    assert "묶음" not in out and "묶음" not in str(exc.value)


def test_main_쌍만_깨져_0건이면_빈_값과_나눠_말한다(tmp_path, monkeypatch, capsys):
    """옛 문구는 쌍만 깨진 경우에도 「빈 값만 줌」이라고 했다."""
    files = [("AL_D195_11_20260519.zip", [
        make_row(고유번호=_PNU_A, **dict(_ALL_EMPTY, 공시지가="5000000")),
        make_row(고유번호=_PNU_B, **_ALL_EMPTY)])]
    code, bodies = _run_main_capture_posts(
        tmp_path, monkeypatch, files, _existing(_PNU_A, _PNU_B))
    assert code == 1 and bodies == []
    out = capsys.readouterr().out
    assert "CSV 가 빈 값만 줌 1개 · 지가·연도 한쪽만 있어 쌍 규칙으로 뺌 1개" in out


def test_main_묶음_셋_중_둘째가_실패하면_묶음_2_3(tmp_path, monkeypatch):
    """k 와 K 가 다른 경우 — 번호 순서가 뒤바뀌면 「묶음 3/2」가 된다."""
    make_zip(tmp_path, "AL_D195_11_20260519.zip",
             [make_row(고유번호=_PNU_A), make_row(고유번호=_PNU_B, 지목명=""),
              make_row(고유번호=_PNU_C, 용도지역명1="")])
    monkeypatch.setattr(target, "get_supabase_config", lambda: ("https://x.supabase.co", "k"))
    monkeypatch.setattr(target, "fetch_existing_parcels",
                        lambda base_url, headers: _existing(_PNU_A, _PNU_B, _PNU_C))
    responses = [_FakeResp(201, text="ok"), _FakeResp(400, text="bad"), _FakeResp(201, text="ok")]
    monkeypatch.setattr(target.requests, "post",
                        lambda url, headers=None, data=None, timeout=None: responses.pop(0))
    with pytest.raises(RuntimeError, match="묶음 2/3 · 배치 1/1 저장 실패"):
        target.main(["--raw-dir", str(tmp_path)])
