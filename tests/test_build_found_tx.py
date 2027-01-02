# -*- coding: utf-8 -*-
"""scripts/build_found_tx.py 단위 테스트 — 지어낸 대장과 지어낸 정부 파일로 끝까지 굽는다(DB·바깥 호출 0).

대장 줄과 정부 파일의 꼴은 실제 파일에서 옮겼고 이름·번지·금액은 지어냈다.
"""

import ast
import csv
import datetime
import hashlib
import io
import json
import os
import sys
import zipfile

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_ROOT, "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import build_found_tx as B  # noqa: E402

TODAY = datetime.date(2027, 1, 2)
GU = "서울특별시 가짜구"
GU_DAEJEON = "대전광역시 가짜구"
COLS = ("NO", "시군구", "유형", "지번", "도로명", "용도지역", "건축물주용도", "도로조건", "전용/연면적(㎡)", "대지면적(㎡)",
        "거래금액(만원)", "층", "매수", "매도", "계약년월", "계약일", "지분구분", "건축년도", "해제사유발생일", "거래유형",
        "중개사소재지")


def pnu(bun, ji=0, bjd="1199910100"):
    return "{}1{:04d}{:04d}".format(bjd, bun, ji)


def title(bun, road="가짜로", area="500.00", dong="한동", ji=0, year="19990101", bjd="1199910100", land="200"):
    return {"pnu": pnu(bun, ji, bjd), "fetched_at": "x", "item": {
        "platPlc": "{} {} {}-{}번지".format(GU, dong, bun, ji), "bun": "%04d" % bun, "ji": "%04d" % ji,
        "newPlatPlc": "{} {} 12 ({})".format(GU, road, dong) if road else "", "platArea": land, "totArea": area,
        "useAprDay": year}}


def expos(bun, area="33.10", own="1", ji=0, bjd="1199910100", road="가짜로", dong="한동"):
    return {"pnu": pnu(bun, ji, bjd), "fetched_at": "x", "item": {
        "platPlc": "{} {} {}-{}번지".format(GU, dong, bun, ji),
        "newPlatPlc": "{} {} 12 ({})".format(GU, road, dong) if road else "",
        "hoNm": "101", "flrNo": "1", "exposPubuseGbCd": own, "area": area}}


def deal(jibun="4**", road="가짜로", area="500.00", kind="일반", ym="201805", day="07", price="12,300", land="200.00",
         share="", cancel="-", floor="", year="1999", dong="한동"):
    return {"NO": "1", "시군구": GU + " " + dong, "유형": kind, "지번": jibun, "도로명": road, "전용/연면적(㎡)": area,
            "대지면적(㎡)": land if kind == "일반" else " ", "거래금액(만원)": price, "층": floor, "계약년월": ym,
            "계약일": day, "지분구분": share, "건축년도": year, "해제사유발생일": cancel}


def unit(**kw):
    return deal(**dict({"kind": "집합", "area": "33.10"}, **kw))


@pytest.fixture
def world(tmp_path, monkeypatch):
    """(대장 표제부, 전유부, 거래) → 굽고 나온 줄. 2018 한 해만 있는 세상."""
    monkeypatch.setattr(B, "FIRST_YEAR", 2018)
    monkeypatch.setattr(B, "MIN_ACCURACY", 0.0)
    monkeypatch.setattr(B, "MAX_LAND_UNKNOWN", 1.0)
    gu = tmp_path / "bldrgst_bulk_converted_202611" / "11999"
    gov = tmp_path / "gov"
    gu.mkdir(parents=True)
    gov.mkdir()
    land_dir = tmp_path / "vworld_bulk" / "202605"
    land_dir.mkdir(parents=True)

    def write_land(sido, official):
        text = "고유번호,지번,토지면적\n" + "".join("{},x,{}\n".format(p, a) for p, a in official.items())
        with zipfile.ZipFile(land_dir / "AL_D195_{}_20260519.zip".format(sido), "w") as z:
            z.writestr("AL_D195_{}_20260519.csv".format(sido), text.encode("cp949"))

    def write_gov(name, deals):
        buf = io.StringIO()
        w = csv.DictWriter(buf, COLS, restval="-", quoting=csv.QUOTE_ALL, lineterminator="\n")
        w.writeheader()
        w.writerows(deals)
        (gov / name).write_bytes(('"□ 안내"\n""\n' + buf.getvalue()).encode("cp949"))

    def go(titles, exposes, deals, min_scored=0, official=(), daejeon=()):
        write_land("11", dict(official))
        write_land("30", {})
        for name, rows in (("title.jsonl", titles), ("expos_area.jsonl", exposes)):
            (gu / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        write_gov("seoul2018.csv", deals)
        # 대전에는 지분 거래 한 줄만 둔다 — 맞추기에는 안 들어가고 「가장 늦은 달」만 준다.
        write_gov("daejeon2018.csv", [deal(share="지분", ym="201812"), *daejeon])
        out = tmp_path / "out" / "20270102.csv"
        meta = B.build(str(gov), str(gu.parent), str(land_dir), str(out), TODAY, workers=1, min_scored=min_scored,
                       log=lambda *a: None)
        with io.open(out, encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f)), meta
    go.gov, go.out, go.land = gov, tmp_path / "out", land_dir
    return go


def lands(rows):
    return [r["pnu"] for r in rows]


# ── 붙이는 조건 ──────────────────────────────────────────────────────────────


def test_whole_deal_lands_on_the_only_match(world):
    rows, meta = world([title(412), title(77, area="80.00")], [], [deal()])
    assert rows == [{"found_id": "1", "pnu": pnu(412), "kind": "whole", "contract_ym": "201805", "contract_day": "7",
                     "area_m2": "500.00", "land_area_m2": "200.00", "price_won": "123000000"}]
    assert (meta["rows"], meta["whole"], meta["unit"], meta["lands"]) == (1, 1, 0, 1)


def test_unit_deal_uses_the_own_area_only(world):
    rows, _ = world([title(412), title(455, area="1.00")], [expos(412), expos(455, own="2")], [unit()])
    assert [(r["pnu"], r["kind"], r["area_m2"], r["land_area_m2"]) for r in rows] == [(pnu(412), "unit", "33.10", "")]


def test_two_lands_match_then_neither(world):
    rows, meta = world([title(412), title(455)], [], [deal()])
    assert rows == [] and meta["counts"]["whole_many"] == 1


def test_two_buildings_on_one_land_are_still_one_land(world):
    assert lands(world([title(412), title(412)], [], [deal()])[0]) == [pnu(412)]


@pytest.mark.parametrize("jibun,hit", [
    ("4**", True),
    ("5**", False),       # 첫 숫자가 다르다
    ("4*", False),        # 자릿수가 다르다
    ("4***", False),
    ("*", False),
    ("산4**", False),     # 산 번지는 숫자가 아니라 안 맞는다
])
def test_masked_lot_shape(world, jibun, hit):
    rows, _ = world([title(412)], [], [deal(jibun=jibun)])
    assert lands(rows) == ([pnu(412)] if hit else [])


@pytest.mark.parametrize("bun", [1, 4, 9])
def test_single_digit_lot_is_hidden_whole(world, bun):
    """한 자리 번지는 정부 파일이 `*` 하나로 가린다 — 첫 숫자를 못 보니 어느 한 자리 번지와도 맞는다."""
    assert lands(world([title(bun), title(41)], [], [deal(jibun="*")])[0]) == [pnu(bun)]


@pytest.mark.parametrize("other", [
    {"road": "다른로"}, {"road": ""}, {"area": "500.01"}, {"dong": "두동"},
])
def test_road_area_and_dong_must_all_match(world, other):
    assert lands(world([title(412)], [], [deal()])[0]) == [pnu(412)]       # 양성 대조
    assert world([title(412)], [], [deal(**other)])[0] == []


def test_one_road_through_two_dongs(world):
    """같은 도로·같은 넓이·같은 번지 꼴이라도 동이 다르면 다른 땅이다(통째와 칸 둘 다)."""
    other = "1199910200"
    rows, _ = world([title(412), title(455, dong="두동", bjd=other)], [expos(412), expos(455, bjd=other, dong="두동")],
                    [deal(dong="두동"), unit(dong="두동")])
    assert [(r["kind"], r["pnu"]) for r in rows] == [("whole", pnu(455, bjd=other)), ("unit", pnu(455, bjd=other))]


def test_road_tells_two_lands_apart(world):
    """동·넓이·번지 꼴이 모두 같은 두 땅을 도로명이 가른다(통째와 칸 둘 다)."""
    rows, _ = world([title(412), title(455, road="다른로")], [expos(412), expos(455, road="다른로")],
                    [deal(road="다른로"), unit(road="다른로")])
    assert [(r["kind"], r["pnu"]) for r in rows] == [("whole", pnu(455)), ("unit", pnu(455))]


def test_ledger_without_a_road_name_never_matches(world):
    assert world([title(412, road="")], [expos(412, road="")], [deal(road=""), unit(road="")])[0] == []


def test_each_ledger_line_uses_its_own_road(world):
    """길 둘에 걸친 땅 — 표제부 둘이 도로명도 넓이도 다르다. 각 줄이 제 도로명으로 붙는다(통째와 칸 둘 다)."""
    rows, _ = world([title(412, road="앞로"), title(412, road="뒷로", area="80.00")],
                    [expos(412, road="앞로"), expos(412, road="뒷로", area="9.00")],
                    [deal(road="앞로"), deal(road="뒷로", area="80.00"), unit(road="앞로"), unit(road="뒷로", area="9.00")])
    assert sorted((r["kind"], r["area_m2"]) for r in rows) == [
        ("unit", "33.10"), ("unit", "9.00"), ("whole", "500.00"), ("whole", "80.00")]


def test_another_road_of_the_same_land(world):
    """넓이가 맞는 줄의 도로명은 다르고 그 땅의 다른 표제부에만 거래의 도로명이 있으면 통째도 칸도 안 붙인다."""
    ledger = ([title(412, road="앞로"), title(412, road="뒷로", area="80.00")], [expos(412, road="앞로")])
    rows, meta = world(*ledger, [deal(road="뒷로"), unit(road="뒷로"), deal(road="앞로"), unit(road="앞로")])
    assert [(r["kind"], r["pnu"]) for r in rows] == [("whole", pnu(412)), ("unit", pnu(412))]     # 제 도로명은 붙는다
    assert (meta["counts"]["whole_unsure"], meta["counts"]["unit_unsure"]) == (1, 1)


UNSURE = {
    "통째 · 도로명 빈 땅": ([title(455, road="")], [], deal()),
    "통째 · 줄의 도로명만 다른 땅": ([title(455, road="다른로"), title(455, area="1.00")], [], deal()),
    "칸 · 줄의 도로명만 다른 땅": ([title(455, area="1.00")], [expos(455, road="다른로")], unit()),
    "칸 · 줄의 도로명만 빈 땅": ([title(455, area="1.00")], [expos(455, road="")], unit()),
    "칸 · 도로명 빈 땅": ([title(455, road="", area="1.00")], [expos(455, road="")], unit()),
    "칸 · 표제부 없는 땅": ([], [expos(455)], unit()),
    "칸 · 표제부도 도로명도 없는 땅": ([], [expos(455, road="")], unit()),
}


@pytest.mark.parametrize("name", UNSURE)
def test_an_unsure_land_blocks_the_match(world, name):
    """제대로 맞는 땅(412)이 하나 있어도, 못 가르는 다른 땅(455)이 함께 걸리면 버린다."""
    titles, exposes, d = UNSURE[name]
    rows, meta = world([title(412)] + titles, [expos(412)] + exposes, [d])
    assert rows == [] and meta["left_out"]["whole" if d["유형"] == "일반" else "unit"]["못 가르는 땅이 걸림"] == 1


@pytest.mark.parametrize("name", UNSURE)
def test_an_unsure_land_of_another_shape_does_not_block(world, name):
    """같은 못 가르는 땅이라도 번지 꼴이 다르면(다섯 백 번대) 막지 않는다."""
    def moved(rows):
        return [dict(r, pnu=pnu(555)) for r in rows]
    titles, exposes, d = UNSURE[name]
    assert lands(world([title(412)] + moved(titles), [expos(412)] + moved(exposes), [d])[0]) == [pnu(412)]


def test_an_unsure_land_on_a_known_other_road_does_not_block(world):
    """표제부가 없어도 제 줄의 도로명이 거래와 다르면 그 땅일 수 없다."""
    assert lands(world([title(412)], [expos(412), expos(455, road="다른로")], [unit()])[0]) == [pnu(412)]


def test_own_road_counts_even_if_no_title_has_it(world):
    assert lands(world([title(412, road="앞로")], [expos(412, road="뒷로")], [unit(road="뒷로")])[0]) == [pnu(412)]


def test_an_unsure_line_of_the_same_land_does_not_block(world):
    """제 도로명으로 맞은 땅에 못 가르는 줄이 하나 더 있어도 그 땅의 거래인 것은 같다(통째와 칸 둘 다)."""
    rows, _ = world([title(412), title(412, road="다른로")], [expos(412), expos(412, road="")], [deal(), unit()])
    assert [(r["kind"], r["pnu"]) for r in rows] == [("whole", pnu(412)), ("unit", pnu(412))]


def test_own_blank_line_is_unsure_even_alone(world):
    rows, meta = world([title(412)], [expos(412, road="")], [unit()])
    assert rows == [] and meta["counts"]["unit_unsure"] == 1


def test_area_is_compared_at_two_decimals(world):
    """대장은 셋째 자리까지 적힌 줄이 있고 정부 파일은 둘째 자리까지다."""
    rows, _ = world([title(412, area="500.004")], [expos(412, area="33.1049")], [deal(), unit()])
    assert [r["area_m2"] for r in rows] == ["500.00", "33.10"]


@pytest.mark.parametrize("jibun,hit", [("412", True), ("412-3", True), ("산412", False), ("산12-3", False)])
def test_open_lot_on_a_mountain_never_matches(world, jibun, hit):
    _, meta = world([title(412), title(12)], [expos(412), expos(12)], [unit(ym="202405", jibun=jibun)])
    assert meta["score"]["scored"] == hit


# ── 통째 거래의 땅 넓이 ──────────────────────────────────────────────────────


@pytest.mark.parametrize("deal_land,ledger_land,official,kept,tally", [
    ("200.00", "200", None, True, "same"),
    ("200.00", "200.1", None, True, "same"),
    ("200.00", "180", None, True, "near"),          # 딱 10%
    ("200.00", "179.9", None, False, None),
    ("200.00", "220.1", None, False, None),
    ("200.00", "0", "200.000000000", True, "same"),  # 대장이 0 이면 토지특성
    ("200.00", "", "150", False, None),
    ("200.00", "500", "205", True, "near"),          # 대장은 어긋나도 토지특성이 맞으면 싣는다
    ("200.00", "500", "900", False, None),
    ("200.00", "200", "900", True, "same"),
    ("200.00", "0", None, True, "unknown"),
    ("200.00", "0", "0", True, "unknown"),
    ("", "500", "900", True, "unknown"),
])
def test_whole_deal_checks_the_land_area(world, deal_land, ledger_land, official, kept, tally):
    rows, meta = world([title(412, land=ledger_land)], [], [deal(land=deal_land)],
                       official={pnu(412): official} if official else {})
    assert len(rows) == kept
    assert meta["left_out"]["whole"]["땅 넓이가 10% 넘게 다름"] == (not kept)
    assert meta["land_check"] == {k: int(k == tally) for k in ("same", "near", "unknown")}


def test_any_title_of_the_land_may_carry_the_land_area(world):
    assert len(world([title(412, land="900"), title(412, area="9.00", land="200")], [], [deal()])[0]) == 1


def test_unit_deal_does_not_look_at_the_land_area(world):
    assert len(world([title(412, land="9999")], [expos(412)], [unit()])[0]) == 1


def test_land_files_must_be_there(world):
    world([title(412)], [], [deal()])
    assert [f["name"] for f in B.read_land_areas(str(world.land))[1]] == [
        "AL_D195_11_20260519.zip", "AL_D195_30_20260519.zip"]
    os.rename(world.land / "AL_D195_30_20260519.zip", world.land / "AL_D195_26_20260519.zip")
    with pytest.raises(B.BuildError, match="AL_D195_30"):
        B.read_land_areas(str(world.land))


def test_two_land_files_for_one_sido_stop(world):
    """새 판을 옛 판 옆에 두면 어느 것을 쓸지 고르지 않고 멈춘다."""
    world([title(412)], [], [deal()])
    (world.land / "AL_D195_11_20261119.zip").write_bytes((world.land / "AL_D195_11_20260519.zip").read_bytes())
    with pytest.raises(B.BuildError, match="AL_D195_11_.*하나가 아닙니다"):
        B.read_land_areas(str(world.land))


@pytest.mark.parametrize("how", ["반만 온 zip", "빈 파일", "속이 깨진 zip", "칸이 모자란 줄"])
def test_broken_land_file_is_a_plain_message(world, how):
    world([title(412)], [], [deal()], official={pnu(n): "200" for n in range(1, 400)})
    path = world.land / "AL_D195_11_20260519.zip"
    raw = path.read_bytes()
    if how == "칸이 모자란 줄":
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("a.csv", "고유번호,지번,토지면적\n1,2\n".encode("cp949"))
    else:
        at = len(raw) // 2
        path.write_bytes({"반만 온 zip": raw[:at], "빈 파일": b"", "속이 깨진 zip": raw[:at] + b"#" + raw[at + 1:]}[how])
    with pytest.raises(B.BuildError, match="끝까지 읽지 못했습니다"):
        B.read_land_areas(str(world.land))


@pytest.mark.parametrize("blind,ok", [(1, True), (2, False)])
def test_too_many_whole_deals_without_a_land_area_stop(world, monkeypatch, blind, ok):
    """100건 가운데 1건(딱 1%)까지는 굽고, 2건이면 파일을 만들지 않는다."""
    monkeypatch.setattr(B, "MAX_LAND_UNKNOWN", 0.01)
    args = ([title(412), title(33, land="0", area="80.00")], [],
            [deal()] * (100 - blind) + [deal(jibun="3*", area="80.00")] * blind)
    if ok:
        assert world(*args)[1]["land_check"]["unknown"] == 1
        return
    with pytest.raises(B.BuildError, match="2건\\(2.0%\\)은 땅 넓이를 견줄 수 없습니다"):
        world(*args)
    assert not world.out.exists()


def test_the_land_area_stop_also_watches_daejeon(world, monkeypatch):
    """대전 통째 1건이 땅 넓이를 모르면 멈춘다 — 서울 200건에 묻혀(합치면 0.5%) 지나가지 않는다."""
    monkeypatch.setattr(B, "MAX_LAND_UNKNOWN", 0.01)
    gu = world.gov.parent / "bldrgst_bulk_converted_202611" / "30999"
    gu.mkdir()
    there = title(77, bjd="3099910100", land="0", area="70.00")
    there["item"]["platPlc"] = there["item"]["platPlc"].replace(GU, GU_DAEJEON)
    there["item"]["newPlatPlc"] = there["item"]["newPlatPlc"].replace(GU, GU_DAEJEON)
    (gu / "title.jsonl").write_text(json.dumps(there, ensure_ascii=False) + "\n", encoding="utf-8")
    (gu / "expos_area.jsonl").write_text("", encoding="utf-8")
    sold = dict(deal(jibun="7*", area="70.00"), 시군구=GU_DAEJEON + " 한동")
    with pytest.raises(B.BuildError, match="시도 30 의 통째 거래 1건 가운데 1건"):
        world([title(412)], [], [deal()] * 200, daejeon=[sold])


def test_newest_land_folder(tmp_path):
    for n in ("202605", "202611", ".omc"):
        (tmp_path / n).mkdir()
    assert os.path.basename(B.newest_land_dir(str(tmp_path))) == "202611"
    assert B.newest_land_dir(str(tmp_path / "없음")) is None


def test_underground_road_address_is_read():
    assert B.RE_ROAD.search("서울특별시 중구 을지로 지하 12 (을지로1가)").group(1) == "을지로"
    assert B.RE_ROAD.search("서울특별시 가짜구 가짜로44번길 7-2 (한동)").group(1) == "가짜로44번길"


@pytest.mark.parametrize("bad", ["", "0", "0.00", "-"])
def test_missing_area_is_never_a_match(world, bad):
    """대장과 거래가 둘 다 넓이를 모르면 「같다」가 아니다."""
    assert world([title(412, area=bad)], [expos(412, area=bad)], [deal(area=bad), unit(area=bad)])[0] == []


# ── 빼는 것 ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kw", [{"share": "지분"}, {"cancel": "20180601"}])
def test_share_and_cancelled_deals_are_dropped(world, kw):
    rows, meta = world([title(412)], [], [deal(**kw), deal(price="500")])
    assert [r["price_won"] for r in rows] == ["5000000"]
    assert meta["counts"]["dropped"] == 2          # 대전 지분 한 줄까지


def test_units_stop_at_202312_but_whole_buildings_go_on(world):
    rows, meta = world([title(412)], [expos(412)], [
        unit(ym="202312"), unit(ym="202401", jibun="412"), deal(ym="202401"), deal(ym="202612")])
    assert [(r["kind"], r["contract_ym"]) for r in rows] == [
        ("whole", "202612"), ("whole", "202401"), ("unit", "202312")]
    assert meta["score"]["scored"] == 1


def test_construction_year_and_floor_change_nothing(world):
    """대장과 정부 파일의 지은 해·층을 뒤죽박죽으로 바꿔도 결과 파일이 한 글자도 다르지 않다."""
    a = world([title(412)], [expos(412)], [deal(), unit()])[1]["sha256"]
    b = world([title(412, year="")], [dict(expos(412), item=dict(expos(412)["item"], flrNo="-9"))],
              [deal(year="1900", floor="77"), unit(year="", floor="B1")])[1]["sha256"]
    assert a == b


def test_code_never_names_year_or_floor_columns():
    """글자로도 본다 — 설명글 말고 코드가 쓰는 글자에 지은 해·층 칸 이름이 없다."""
    path = os.path.join(_SCRIPTS, "build_found_tx.py")
    with io.open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(n)}
    used = [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
    assert any("전용/연면적" in s for s in used)                      # 양성 대조 — 칸 이름이 실제로 잡힌다
    for s in used:
        assert "건축년도" not in s and "useAprDay" not in s and "flrNo" not in s and "층" not in s, s
    assert not {"층", "건축년도"} & set(B.USED_COLUMNS)


# ── 차례와 똑같은 줄 ─────────────────────────────────────────────────────────


def test_order_and_identical_rows(world):
    """땅 → 통째 먼저 → 최근 것부터. 똑같은 두 줄은 둘 다 남고 번호로 갈린다."""
    rows, _ = world([title(300, area="9.00"), title(412)], [expos(412)], [
        unit(ym="201801"), unit(ym="201803", day="02"), unit(ym="201803", day="20"), unit(ym="201803", day="20"),
        deal(ym="201802"), deal(jibun="3**", area="9.00")])
    assert [(r["found_id"], r["pnu"], r["kind"], r["contract_ym"], r["contract_day"]) for r in rows] == [
        ("1", pnu(300), "whole", "201805", "7"), ("2", pnu(412), "whole", "201802", "7"),
        ("3", pnu(412), "unit", "201803", "20"), ("4", pnu(412), "unit", "201803", "20"),
        ("5", pnu(412), "unit", "201803", "2"), ("6", pnu(412), "unit", "201801", "7")]


def test_numbers_do_not_depend_on_the_order_of_the_file(world):
    """같은 땅·같은 날의 거래가 정부 파일에 어떤 차례로 적혀 있어도 번호가 같다."""
    exposes = [expos(412), expos(412, area="40.00")]
    deals = [unit(area="40.00", price="9"), unit(price="8"), unit(area="40.00", price="7"), deal(land="201.00"), deal()]
    a = world([title(412)], exposes, deals)[0]
    assert [(r["area_m2"], r["land_area_m2"], r["price_won"]) for r in a] == [
        ("500.00", "200.00", "123000000"), ("500.00", "201.00", "123000000"),
        ("33.10", "", "80000"), ("40.00", "", "70000"), ("40.00", "", "90000")]
    assert world([title(412)], exposes, deals[::-1])[0] == a


# ── 채점 ─────────────────────────────────────────────────────────────────────


def graded(monkeypatch, right, wrong):
    """맞는 거래 right 건 + 진짜 번지가 455 인데 412 로 맞춰지는 거래 wrong 건."""
    return ([title(412)], [expos(412)],
            [unit(ym="202405", jibun="412")] * right + [unit(ym="202405", jibun="455-3")] * wrong)


def test_score_counts_right_and_wrong(world, monkeypatch):
    _, meta = world(*graded(monkeypatch, 3, 1))
    assert meta["score"] == {"scored": 4, "right": 3, "wrong": 1, "accuracy": 0.75}


def test_score_compares_the_sub_number_too(world):
    """412-1 을 412-2 땅에 붙였으면 틀린 것이다."""
    _, meta = world([title(412, ji=2)], [expos(412, ji=2)], [unit(ym="202405", jibun="412-1")])
    assert meta["score"]["wrong"] == 1


@pytest.mark.parametrize("right,wrong,ok", [(199, 1, True), (198, 2, False)])
def test_below_99_5_percent_writes_nothing(world, monkeypatch, right, wrong, ok):
    args = graded(monkeypatch, right, wrong)
    monkeypatch.setattr(B, "MIN_ACCURACY", 0.995)
    if ok:
        assert world(*args)[1]["score"]["accuracy"] == 0.995
        return
    with pytest.raises(B.BuildError, match="채점이 기준에"):
        world(*args)
    assert not world.out.exists()


def test_too_few_scored_writes_nothing(world, monkeypatch):
    with pytest.raises(B.BuildError, match="표본 9 ≥ 10"):
        world(*graded(monkeypatch, 9, 0), min_scored=10)
    assert not world.out.exists()


def test_real_thresholds():
    assert (B.MIN_ACCURACY, B.MIN_SCORED, B.MAX_LAND_UNKNOWN) == (0.995, 10_000, 0.01)


# ── 입력 고르기 · meta ───────────────────────────────────────────────────────


def test_meta_matches_the_file(world):
    rows, meta = world([title(412)], [], [deal(), deal(ym="201811")])
    raw = (world.out / "20270102.csv").read_bytes()
    assert meta["sha256"] == hashlib.sha256(raw).hexdigest() and meta["rows"] == len(rows) == 2
    # 서울은 201811 까지 · 대전은 201812 까지 → 둘 다 본 달은 201811.
    assert (meta["last_ym"], meta["built_on"], meta["ledger"]) == (
        "201811", "2027-01-02", "bldrgst_bulk_converted_202611")
    assert [(g["name"], g["rows"]) for g in meta["gov_files"]] == [("daejeon2018.csv", 1), ("seoul2018.csv", 2)]
    with io.open(world.out / "20270102.meta.json", encoding="utf-8") as f:
        assert json.load(f) == meta


def test_kept_old_downloads_are_not_read_and_gaps_stop(world):
    world([title(412)], [], [deal()])
    (world.gov / "seoul2018_20261103.csv").write_bytes(b"old")
    assert [os.path.basename(p) for _s, _y, p in B.gov_files(str(world.gov))] == ["daejeon2018.csv", "seoul2018.csv"]
    (world.gov / "seoul2019.csv").write_bytes(b"x")
    with pytest.raises(B.BuildError, match="daejeon2019"):
        B.gov_files(str(world.gov))


def test_deal_in_a_gu_missing_from_the_ledger_stops(world):
    d = dict(deal(), **{"시군구": "서울특별시 없는구 한동"})
    with pytest.raises(B.BuildError, match="없는구"):
        world([title(412)], [], [d])


def test_newest_ledger_is_picked_by_its_month(tmp_path):
    for n in ("bldrgst_bulk_converted_202609", "bldrgst_bulk_converted_202611", "bldrgst_bulk_converted_old"):
        (tmp_path / n).mkdir()
    assert os.path.basename(B.newest_ledger(str(tmp_path))) == "bldrgst_bulk_converted_202611"
    assert B.newest_ledger(str(tmp_path / "없음")) is None


def test_main_failure_is_exit_1(tmp_path, capsys):
    args = ["--csv-dir", str(tmp_path), "--ledger", str(tmp_path), "--out", str(tmp_path / "o.csv"), "--land-dir"]
    assert B.main(args + [str(tmp_path)]) == 1
    assert "만들지 않았습니다" in capsys.readouterr().err
    assert B.main(args + [str(tmp_path / "없음")]) == 1
    assert "토지특성 폴더가 없습니다" in capsys.readouterr().err
    assert not (tmp_path / "o.csv").exists()
