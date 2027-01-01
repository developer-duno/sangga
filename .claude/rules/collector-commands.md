---
paths:
  - "scripts/collectors/**"
  - "scripts/build_*.py"
  - "scripts/load_*.py"
  - "scripts/post_load.py"
  - "scripts/publish_*.py"
  - "scripts/backup_raw.py"
  - "scripts/backtest_*.py"
---

# 수집·적재·빌드·표지 명령 · 매달·분기·연 갱신 절차 (수집기·적재기·빌드 스크립트를 열면 자동으로 읽힌다)

> 루트 `CLAUDE.md` 에서 옮긴 글(2026-12-08 문서 다이어트 — 사장님 결정 「상가만 정리」). **글자는 그대로이고 위치만 옮겼다.** 고칠 때는 여기를 고친다 — 루트 CLAUDE.md 에는 목차와 가리킴만 있다.

## 수집·적재·빌드·표지 명령

> ⛔ 운영 순서·디스크 판정 줄(⚠️·⛔ 주석 17줄)은 루트 `CLAUDE.md` 「명령」 절에 있다.

```bash
python scripts/collectors/collect_lh_notices.py --dry-run   # LH 상가 공고 수집 미리보기 (DB 쓰기 0)
python scripts/collectors/collect_lh_notices.py             # LH 상가 공고 적재 (upsert — 끝나면 안내대로 기준선 상수를 올릴 것)
python scripts/collectors/collect_transactions.py --sigungu-code <구> --months 216 --end-ym 202408   # 과거 백필(2006-09~2024-08) — 2026-09-09 서울·대전 30구 완료, 재실행은 이어받기
python scripts/collectors/collect_transactions.py --sigungu-code <구> --recollect-months 6 --end-ym <이번 달>   # ★ 매달 — 최근 6개월 중 done 칸만 pending 으로 되돌려 다시 받는다(failed 는 --retry-failed 몫 · attempts 그대로 · N 1~24 · --dry-run 은 되돌리지 않고 '다시 받을 달 N개(그중 done M개)'만 · F5 2026-10-15)
python scripts/backtest_openclose.py            # 결정 0033 R3 개업·폐업 정답지(소진공 202603→202606 vs 서울시 20262) — DB·외부 호출 0 · shapely 필요(`python -m pip install shapely`) → docs/backtest/개업폐업-정답지-v1.md·-상권별.csv 를 덮어쓴다(재실행하면 md 3번째 줄 생성 시각만 바뀐다)
python -m ruff check scripts/ tests/            # 파이썬 린트
python scripts/collectors/collect_building_ledger.py --dry-run   # 수집 예산 확인(API 0콜)
python scripts/collectors/collect_building_ledger.py             # 건축물대장 수집 (이어받기)
python scripts/collectors/load_building_ledger.py                # raw → DB 적재
python scripts/collectors/collect_vworld_land.py --dry-run       # 브이월드 토지특성 예산 확인(API 0콜)
python scripts/collectors/collect_vworld_land.py --limit 50      # 토지특성 수집 (이어받기, 필지당 1콜)
python scripts/collectors/load_vworld_land.py --dry-run          # raw → parcel 갱신 미리보기(DB 쓰기 0)
python scripts/collectors/load_vworld_bulk.py --dry-run          # 전국 일괄 CSV(zip 17개) → parcel 미리보기(DB 쓰기 0)
python scripts/collectors/load_vworld_bulk.py                    # 전국 일괄 CSV 적재 — ⚠️ parcel에 있는 PNU만 채운다
python scripts/collectors/load_sangkwon_snapshot.py --sigungu-code all --dry-run   # 상권정보 전국 모드 미리보기
python scripts/collectors/load_sangkwon_snapshot.py --sigungu-code all            # ★ 새 분기 적재는 전국 모드로 — 표지는 전국 모드에서만 올라간다(결정 0035 · 시·도 파일이 빠지면 안 올리고 exit 1)
# ↑ 끝에 '다 들어온 분기' 표지를 적는다(전국 모드만 · 결정 0035) — 화면은 이어서 post_load.py 가 요약표를 구운 뒤 표지를 올려야 바뀐다
python scripts/collectors/fetch_bldrgst_bulk.py --list             # 건축HUB 일괄 파일 목록 (다운로드 0)
python scripts/collectors/fetch_bldrgst_bulk.py --kind title --probe  # 크기·형식만 확인 (저장 0)
python scripts/collectors/fetch_bldrgst_bulk.py --kind title      # 표제부 zip 받기 (646MB, 로그인 불필요)
python scripts/collectors/convert_bldrgst_bulk.py --dry-run       # zip → raw JSONL 변환 미리보기(쓰기 0)
python scripts/collectors/convert_bldrgst_bulk.py                 # 변환 (기본 범위 11,30 = 서울+대전) — ⚠️ 기본 입력 폴더가 202606 으로 박혀 있다 → 새 판은 `--src-dir data/raw/bldrgst_bulk/<YYYYMM> --out-dir data/raw/bldrgst_bulk_converted_<YYYYMM>`(2026-10-14)
# ↑ 변환 후에는 기존 적재기를 시군구 폴더마다 돌린다 (코드 수정 0):
#   python scripts/collectors/load_building_ledger.py --raw-dir data/raw/bldrgst_bulk_converted/11680 --snapshot-ym 202606
python scripts/collectors/fetch_bldrgst_bulk.py --kind permit-basis   # ★ 건축인허가 기본개요 zip 받기 (438MB, 분류 01 — 월간·3개월만 보관)
python scripts/collectors/load_arch_permits.py --dry-run              # 인허가 → arch_permit 미리보기 (DB 쓰기 0, 관문 5종 리포트)
python scripts/collectors/load_arch_permits.py                        # ★ 미준공+2023이후만 적재 (한 트랜잭션 — 월 1회 수동, 결정 0023)
python scripts/collectors/fetch_seoul_district.py --probe          # 서울 상권영역 크기·좌표계만 확인(저장 0)
python scripts/collectors/fetch_seoul_district.py                  # 상권영역 zip 받기 (2.07MB, 로그인 불필요)
python scripts/collectors/load_seoul_district.py --dry-run         # SHP → district 미리보기 (DB 쓰기 0)
python scripts/collectors/load_seoul_district.py                   # 적재 (1,650개, 한 트랜잭션 — 실패 시 통째 롤백)
# ↑ pyshp 필요: python -m pip install pyshp  (순수 파이썬, GDAL 불필요. CI 에는 안 깔려 있고 안 깔아도 된다)
python scripts/collectors/fetch_sbiz_district.py --probe           # 소진공 주요상권현황 크기·메타만 확인(저장 0)
python scripts/collectors/fetch_sbiz_district.py                   # 전국 주요상권 CSV 받기 (30.5MB, 로그인 불필요)
python scripts/collectors/load_sbiz_district.py --dry-run          # CSV → district 미리보기 (DB 쓰기 0, 기본 대전만)
python scripts/collectors/load_sbiz_district.py                    # 대전 37개 적재 — ⚠️ 서울(11)은 코드가 거부한다(정본 이원화 방지)
python scripts/collectors/load_nts_base_price.py --dry-run         # 국세청 기준시가 zip → 미리보기 (DB 쓰기 0, 관문 4종 리포트)
python scripts/collectors/load_nts_base_price.py                   # ★ 호실 249만 행 적재 (한 트랜잭션 — 관문 걸리면 통째 롤백, 결정 0021)
# ↑ 원본 = data/raw/nts_base_price/ zip (포털 3036455). 국세청 고시는 연 1회(다음 2027-03 예정) —
#   자동 감시 없음(결정 0021): 매년 3월 사람이 재다운로드 → 재적재 → post_load.py
python scripts/build_rone_map.py --seed scripts/seeds/district_rone_map.csv    # ★ 매핑 seed 고쳤으면 커밋 전 이 관문(exit 0)
python scripts/collectors/collect_rone.py --dry-run --end-qid <분기> --quarters 1   # 미리보기 — ⚠️ `--dry-run` 도 `collect_progress` 에 pending 씨앗을 쓴다(collect_transactions 와 같다)
python scripts/collectors/collect_rone.py --end-qid <분기> --quarters 1             # R-ONE API → raw JSONL (이어받기 · 4유형×6지표 · 표 번호는 분기마다 고른다 — 202602 까지 옛 표 · 202603 부터 새 표(`statbl_id_for`) · 장부에 failed 로 남은 분기는 `--retry-failed` 를 붙인다(요청한 분기의 failed 만 · 시도 5번 미만만 — 단 202403 뒤 분기의 1쪽 INFO-200 은 시도로 안 세고 상한에 걸렸어도 되돌린다 · 2쪽째부터 온 INFO-200 은 센다) · 끝에 `[확인] … 전부 INFO-200` 이 뜨면 공표 전이거나 표 번호가 또 바뀐 것 · pending 이 없을 때 「failed N개가 남아 있습니다」가 뜨면 다 걷은 것이 아니다)
python scripts/collectors/load_rone.py --dry-run                   # raw → rent_stat 미리보기(DB 쓰기 0) — 종류마다 「짝 표 이름 중 최신 분기에 없는 것 N개」를 본다(그 상권은 화면에 앞 분기 값이 남는다 · 원본에 분기가 하나뿐이면 「비교할 앞 분기 없음」) · 어느 (종류, 분기)든 여섯 지표 가운데 빠진 것이 있으면 exit 1 로 멈춘다
python scripts/collectors/load_rone.py                             # rent_stat 적재 → 끝나면 post_load.py · --check (⚠️ 게시 시기 근거가 없다 — 알려진한계 §3) · ⚠️ 새 분기는 `--bld-type` 없이 상가 세 종류를 한 번에 — 카드의 「자료: 부동산원 ○분기 조사」 날짜는 전체 최신 분기 하나라, 집합상가만 넣으면 다른 두 종류 줄이 앞 분기 값인데 새 분기로 적힌다
python scripts/collectors/collect_seoul_openclose.py --dry-run --end-quarter <분기> --quarters 22  # API 1회로 행수 + 장부 읽기만 (DB 쓰기 0)
python scripts/collectors/collect_seoul_openclose.py --end-quarter <분기> --quarters 22           # API → data/raw/seoul_openclose/api/ (이어받기 · 최신 분기부터 · 22분기 ≈ 1,700회)
python scripts/collectors/load_seoul_openclose.py --dry-run        # raw(API jsonl·연도 zip) → 관문 7(⒜~⒢) 리포트 (DB·파일 쓰기 0)
python scripts/collectors/load_seoul_openclose.py                  # district_openclose 분기 단위 교체 (한 트랜잭션) → post_load.py · --check
# ↑ 키가 막힌 날의 대비책 = fetch_seoul_openclose_zip.py --year <연도> (연 1회 zip · 인증키 없음)
python scripts/collectors/collect_seoul_trdar.py --service all --dry-run --end-quarter <분기> --quarters 22   # 서비스마다 API 1회 + 장부 읽기만 (DB·파일 쓰기 0 · 개업·폐업 수집기와 같다)
python scripts/collectors/collect_seoul_trdar.py --service all --end-quarter <분기> --quarters 22             # → data/raw/seoul_trdar/<service>/ (매출·길단위 = 분기 이어받기 · 상주·직장 = 서울시가 분기 인자를 무시해 쪽 이어받기 뒤 분기 파일로 나눔)
python scripts/collectors/load_seoul_trdar.py --dry-run           # 관문 ⒜~⒣ + 서비스마다 최근 분기·값 바뀐 분기 표 (DB·파일 쓰기 0)
python scripts/collectors/load_seoul_trdar.py                     # 네 표 분기 단위 교체 + 표지 seoul_trdar_release (한 트랜잭션) → post_load.py · --check → backup_raw.py
# ↓ 대전 동네 폐업(결정 0044 — 대전시 상권분석 서비스 행정동 월별 폐업 · 분기마다 사람이 사이트에서 2025-01 부터 지난달까지 전부(한 달 한 파일) 받아 data/raw/daejeon_8989/<받은 날>/ 에 둔다 · 폴더 이름 = 받은 날)
python scripts/collectors/load_daejeon8989_closure.py --raw-dir data/raw/daejeon_8989/<받은 날> --dry-run   # 관문·땅→동 지도·넣을 줄·창 미리보기 (DB·파일 쓰기 0 · openpyxl 필요)
python scripts/collectors/load_daejeon8989_closure.py --raw-dir data/raw/daejeon_8989/<받은 날>             # 가게 업종 33종 · 2025-01 이후만 통째 교체 + 받은 날 (한 트랜잭션) → post_load.py · --check (씨앗에 없는 업종이면 멈춘다 — scripts/seeds/daejeon8989_industries.csv)
python scripts/build_store_history.py --reproduce-c   # 조사 C 재현(대전 42분기 · 통과/실패 · 약 3~5분 · DB 0)
python scripts/build_store_history.py   # ★ 새 분기 전국 모드 적재 뒤 — zip 43개(202609 부터 44개)를 읽어 data/derived/store_history/<오늘>.csv(+meta · 약 15분 · DB 0 · git 에 안 넣는다)
python scripts/collectors/load_store_history.py --dry-run   # 관문 ⒜~⒥ + 요약 (DB·파일 쓰기 0)
python scripts/collectors/load_store_history.py             # store_history 통째 교체 + 표지 store_history_release (한 트랜잭션 · 관문 ⒦ = 결과표 마지막 분기 ≠ snapshot_release.loaded_ym 이면 롤백) → post_load.py · --check
# ↓ 되찾은 옛 거래(2027-01-02a · 번지가 가려진 거래를 도로명으로 대장과 맞댄 것). 운영 순서: 받기 → 빌드 → 적재 --dry-run → 실적재 → post_load.py · --check
python scripts/collectors/fetch_rtms_csv.py --year <해> --dry-run   # 무엇을 받을지만 (바깥 호출 0 · 파일 쓰기 0)
python scripts/collectors/fetch_rtms_csv.py --year <해>             # 서울·대전 그해 파일 둘 → data/raw/rtms_csv/ (열쇠 없음 · 옛 판은 받은 날을 붙여 남긴다 · 줄이 10% 넘게 줄면 저장 안 함)
python scripts/build_found_tx.py                          # 2006~올해 파일 전부 + 가장 새 대장 변환본 + 토지특성 공식 zip(data/raw/vworld_bulk/<판>) → data/derived/found_tx/<오늘>.csv(+meta · 약 30초 · DB 0) · 채점이 99.5%·1만 건에 못 미치면 exit 1
python scripts/collectors/load_found_tx.py --dry-run      # 관문 ⒜~⒣ + 요약 (DB·파일 쓰기 0)
python scripts/collectors/load_found_tx.py                # tx_found 통째 교체 + 표지 tx_found_release (한 트랜잭션 · 관문 ⒤ = 통째나 칸 어느 한쪽이라도 지금보다 10% 넘게 줄면 롤백) → post_load.py · --check
# ↓ 「내려 달라」는 요청이 온 땅 — 따지지 않고 바로 내린다. 세 줄을 차례로: 보고 → 넣고 → 다시 본다. 넣는 순간 안 나가고 다음 적재 뒤에도 안 나온다. note 에 이름·연락처를 적지 않는다.
python scripts/dbx.py -c "select api.get_parcel_found_txs('<땅 번호 19자리>')"   # ① 넣기 전 — 거래 목록이 나와야 맞는 땅이다("whole" 과 "unit" 이 둘 다 [] 면 땅 번호가 틀렸거나 이미 내려간 땅 — 넣지 말고 번호부터 다시)
python scripts/dbx.py -c "insert into tx_found_hidden (pnu, note) values ('<땅 번호 19자리>', 'request <날짜>') on conflict (pnu) do nothing"   # ②
python scripts/dbx.py -c "select api.get_parcel_found_txs('<땅 번호 19자리>')"   # ③ 넣은 뒤 — "whole" 과 "unit" 이 둘 다 [] 여야 내려간 것이다
python scripts/build_sgis_district_pop.py --dry-run   # 받은 날 폴더(data/raw/sgis_census/<요청번호>_<YYYY-MM-DD>) 를 읽어 대전 37 상권 요약만 (파일 쓰기 0 · DB 는 상권 도형 읽기만 · shapely·pyshp 필요)
python scripts/build_sgis_district_pop.py             # → data/derived/sgis_district_pop/<받은 날 YYYYMMDD>.csv(+meta · 약 25초 · git 에 안 넣는다) · --compare-seoul <서울시 상주인구 tsv> 면 서울 1,650 대조도
python scripts/collectors/load_sgis_district_pop.py --dry-run   # 관문 ⒜~⒣ + 요약 (DB·파일 쓰기 0)
python scripts/collectors/load_sgis_district_pop.py             # district_census_pop 통째 교체 + 표지 sgis_census_release (한 트랜잭션 · DB 안 관문 ⒤ 상권 집합 · ⒥ 받은 날 앞으로만) → post_load.py · --check
python scripts/collectors/collect_seoul_subway.py --dry-run --end-month <YYYYMM>   # 호출 1회(그 달 행 수) + 장부 읽기만 (DB·파일 쓰기 0) — 게시 확인
python scripts/collectors/collect_seoul_subway.py --end-month <YYYYMM> --master-too  # → data/raw/seoul_subway/{master,ridership}/ (달 하나 = 호출 1 · 이어받기 · 처음 한 벌 202101~ ≈ 70달 + 마스터 1)
python scripts/collectors/load_seoul_subway.py --dry-run          # 관문 ⒜~⒢ + 달마다 조인률·skip·0 값 역 리포트 (DB·파일 쓰기 0 · 짝표 씨앗 scripts/seeds/subway_*_map.csv)
python scripts/collectors/load_seoul_subway.py                    # 마스터 upsert + 승하차 달 단위 교체 (한 트랜잭션 · DB 안 관문 ⒣) → post_load.py · --check → backup_raw.py
python scripts/load_rone_map.py --dry-run                          # seed → district_rone_map 미리보기(DB 쓰기 0)
python scripts/load_rone_map.py                                    # 매핑 적재 (검증 관문 3종 내장 — 걸리면 통째 롤백)
python scripts/build_district_geojson.py --dry-run                  # 지도용 상권 파일 미리보기(행수·크기만, 파일 안 씀)
python scripts/build_district_geojson.py                           # ★ district 를 적재했으면 → public/districts.geojson 굽고 **커밋**
python scripts/build_sitemap.py --dry-run       # 사이트맵·구 허브 미리보기 — 대상 건물(이름(글자 하나 이상 · 10-19) + 비주거 층 · 스크립트 맨 위 TARGET_WHERE) 수·파일 수·허브 수만 (DB 읽기만 · 쓰기 0 · 결정 0037·0043)
python scripts/build_sitemap.py                 # ★ 건축물대장·호실을 다시 적재했으면(post_load 뒤) → public/sitemap*.xml + 구 허브 public/hub/<sgg>.json(같은 대상 · 결정 0043) 다시 굽고 **함께 커밋**(시험이 허브 ↔ 사이트맵을 대조) → 배포 뒤 indexnow_ping.py --from-sitemap … (⚠️ 대상 고르기에 찬 캐시 약 10분 — 2026-10-10 실측 · 스크립트가 그 접속만 제한을 15분으로 늘린다)
python scripts/publish_snapshot.py --show        # 분기 표지(다 들어온 분기 · 보여 주는 분기) + 점포 표 분기별 행수 + 요약표 여섯의 분기 (읽기만)
python scripts/publish_snapshot.py --ym <분기>   # 표지 두 칸을 그 분기로(되돌리기·RPC 실패 대응 · 점포 표에 있는 분기만) → 이어서 post_load.py
python scripts/publish_ledger_release.py --show             # 건축물대장 판 표지(판·적은 시각) + 열린 구마다 '표지 뒤에 적재됐나' (읽기만 · 2026-10-15a)
python scripts/publish_ledger_release.py --ym <판> --dry-run # 판정만(쓰기 0) — ⓐ 모양 ⓑ 앞으로만(같은 판이면 쓰기 0 · exit 0) ⓒ 지난달까지 ⓓ 열린 구 전부의 max(building.updated_at) 이 지금 표지를 적은 시각 뒤
python scripts/publish_ledger_release.py --ym <판>          # ★ 대장 새 판을 30구 다 넣은 뒤 — 신선도 표 건축물대장 줄이 이 판을 말한다(판 + 3개월 − 하루). ⚠️ ⓓ 는 손대지 않은 구가 남았는지만 본다 — 한 구 도중 실패는 못 보니 30구 적재가 모두 exit 0 인지 먼저 본다(`--building-only` 칸 채우기는 적재 시각을 안 실어 ⓓ 를 지나가지 않는다 — 단 DB 에 없던 건물이 새로 들어가면 그 행엔 기본값(지금 시각)이 찍혀 그 구는 넣음으로 보인다)
```

## post_load.py --check 가 더 보는 것

| | 규칙 | 어기면 |
|---|---|---|
| 🔎 | **자료를 적재했으면 `python scripts/post_load.py` 한 번.** 이 하나에 vacuum(analyze)·요약표(정본은 스크립트의 `REFRESH_MVS` 목록) 갱신·신선도 점검이 다 들어 있다(요약표만 손으로 갱신하면 나머지가 조용히 빠진다). ⚠️ **권한 점검(공개키가 읽거나 고칠 수 있는 것)과 옛 문(public) 닫힘 유지 확인은 여기서 안 돈다 — `--check` 에서만** 돈다. 적재 뒤에는 `post_load.py` 와 `post_load.py --check` 를 **둘 다** 돌린다. **`--check` 는 그 밖에도 다섯을 더 본다**(2026-09-27 P7 · 별관은 2026-10-05) — 느려짐(지난 점검 이후 평균이 기준을 넘었나 — ⚠️ `--check` 는 돌 때마다 기준점을 그 시각으로 새로 저장한다)·정본 색인 존재/유효·정본↔라이브 함수 일치·새 요약표 낡음(2026-10-03 #199 부터 행수가 아니라 **양쪽 차집합** — 표에만 있는 필지·표에 빠진 필지를 센다 · `--check` 없는 갱신 흐름도 끝에 이 표를 다시 잰다)·**별관(TOAST) 쫓겨남**(별관을 쓰는 public·api 표에서 256바이트 미만 값이 별관에 있으면 [주의] — 큰 옆 칸 탓에 쫓겨난 작은 값이라 그 칸을 훑는 쿼리가 느려진다 · 종료 코드에 영향 없음 · 2026-09-27 #164 의 재발 감시). ✅ **정본 색인 점검은 이제 양쪽을 본다**(2026-10-02 #188) — 정본 색인이 라이브에 없거나 못 쓰거나 **INCLUDE 칸이 다르면 [사고]**, 라이브에만 남은 색인(제약이 만든 것·확장 소유 표의 것은 뺀다)은 **[주의]**(종료 코드에 영향 없음). ⚠️ 색인 열·식·WHERE 조건·색인 방식의 차이는 여전히 못 본다(이름과 INCLUDE 가 같으면 [정상]) · [주의] 줄은 종료 코드 0 이라 **눈으로 본다** · **새 상권 분기는 post_load 가 표지(`snapshot_release`)를 올려야 화면에 보인다**(결정 0035) | 새로 넣은 건물이 **검색에 안 나온다**. 지도·구 단가·각주 결측률도 옛 자료를 계속 말한다. 전부 에러가 아니라 조용한 누락이라 아무도 모른다 |

> 🔎 **실거래의 바른 층**(`mv_tx_floor_fix` · 결정 0050 · 2026-12-31b 운영 적용 끝 · 갈래를 더한 2026-12-31c 도 2027-01-01 운영 적용 끝) — `post_load.py` 는 갱신 바로 뒤 「실거래의 바른 층 N건(땅 M곳) — 갈래별: 호 번호 N건 · 면적 N건 · 손 목록 N건」 한 줄(0건이면 [주의] · 호 번호나 면적 갈래 하나만 0건이어도 [주의])과 「바른 층을 잃은 거래 N건」(0 이 아니면 [주의])을 찍는다. 12-31 실측 호 번호 466건(12-31c 뒤에는 면적 125건 · 손 목록 15건이 더해진다 — 2026-12-31 운영에서 읽기로 잼 — 굽는 식 전체 68.6초(제한 300초 · 지하 이름 조건을 더하기 전 식) · 호 번호 466 · 면적 125 · 손 15). **손으로 확인한 거래가 표에서 빠지면** 그 번호를 적어 [주의]를 낸다(신고된 층 · 면적 · 대장의 호가 확인한 때와 달라진 것이다 — 다시 확인해 정의의 손 목록과 `TX_FLOOR_FIX_HAND_IDS` 를 같이 고친다). 국세청 기준시가(`nts_base_price`)도 이 표의 재료라 기준시가를 넣은 뒤에도 돌린다. 잃은 거래가 있으면 건축물대장이 바뀐 것이니 까닭을 본다(종료 코드 0 이라 눈으로 본다). `--check` 는 실거래에 없는 거래 번호가 이 표에 남아 있으면 [낡음] · exit 1. 이미 바른 층이 있는 거래와 땅·적힌 층·면적이 같은데 표에 없으면 [주의](면적 갈래의 지분 거래와 손 목록의 짝은 일부러 안 넣은 것이라 안 센다). ⛔ 그런 짝이 없는 처음 보는 거래를 아직 안 구운 것은 `--check` 도 못 본다 — 실거래나 건축물대장을 넣었으면 `post_load.py` 를 꼭 돌린다.

## 📅 매달·분기·연 갱신 절차

> 📅 **매달 할 일**(F3·F5 · 2026-10-15) — 신선도 표가 두 줄에 날짜를 건다(실거래 = 계약월 + 2개월 − 하루 · 건축물대장 = 판 + 3개월 − 하루). 넘기면 그물 6호가 이슈를 연다.
> ① **실거래**: 30구 `collect_transactions.py --sigungu-code <구> --recollect-months 6 --end-ym <이번 달>` → 30구 `load_transactions.py --sigungu-code <구>`(⚠️ 구 인자가 없으면 강남만 적재) → `post_load.py`.
> ①-2 **되찾은 옛 거래**(2027-01-02a · ① 을 마친 뒤 이어서): `fetch_rtms_csv.py --year <올해>`(1·2월에는 `--year <지난해>` 도 한 번 더 — 신고는 계약 뒤 30일까지 들어온다 · ⚠️ 새해 첫 달에 대전이 「줄이 0개입니다」로 exit 1 이면 아직 신고가 없는 것이다 — 서울 파일만 생겼으면 이름을 `seoul<올해>_wait.csv` 로 바꿔 두고(안 그러면 빌드가 「빠진 해」로 멈춘다) 지난해 파일까지로 구운 뒤, 다음 달에 둘 다 다시 받는다) → `build_found_tx.py`(「채점」 줄이 99.5% 이상인지) → `load_found_tx.py --dry-run` → `load_found_tx.py` → `post_load.py` · `post_load.py --check`(「[정상] 되찾은 옛 거래」) → `backup_raw.py`. ② 로 새 대장 판을 받은 달에는 ② 뒤에 빌드부터 다시 한다(맞대는 상대가 바뀐다).
> ② **건축물대장**: 매달 20일 무렵 새 판(N월 판 = (N+1)월 20일 게시) → 적재 **전** 디스크 판정(지금 사용량 + 약 +320MB(10-14 실측 5,464 → 5,783MB) + WAL 여유 1GB 가 디스크의 85% 미만일 때만 — 넘으면 확장부터) → `fetch_bldrgst_bulk.py --kind title` · `flr_ouln` · `expos_area` → `convert_bldrgst_bulk.py --src-dir data/raw/bldrgst_bulk/<판> --out-dir data/raw/bldrgst_bulk_converted_<판>` → **적재 전에 변환본 줄이 깨지지 않았는지 확인**(변환기가 종류마다 찍은 「→ 통과 N행」 = 30구 파일의 줄 수 합 · 적재기를 `--dry-run` 으로 돌려 「[경고] 파싱 불가로 건너뛴 줄」이 없는지 — 깨진 줄이 있으면 살아 있어야 할 층 빈 호도 지워진다) → 30구 `load_building_ledger.py --raw-dir …/<구> --snapshot-ym <상권 분기>`(30구 모두 「적재 완료: building …」 줄이 찍혔는지 본다 — 종료 코드만으로는 못 가린다: 그 줄 뒤의 §5.6 조인률 보고가 시간 초과로 실패해도 1 이다(10·11월 판이 그랬다) · 요약의 「층 이름으로 채운 호」 줄은 번호 0 · 이름에만 층이 적힌 호를 채운 수 — 2026-12-31 적재기 수정 뒤 첫 적재에서 30구 합 약 3,070 이 기대값이고, 끝의 「이름으로 채워 옛 줄을 지운 호」는 첫 적재에서 30구 합 약 3,050 · 다시 돌리면 0 이다. **첫 적재에서는 이 합을 눈으로 본다** — 서버가 권한 문제로 0줄을 지우고 정상 응답을 주면 오류 없이 0 으로 끝난다. 층별 화면에서 「층 미상」 호가 제 층으로 옮겨 간다. ⛔ **「적재 완료」 줄이 없으면 그 구를 다시 돌린다** — 「옛 줄 N개가 남았습니다」로 끝났으면 한 호가 두 줄이고, 다시 돌리면 지워진다. 안 돌리고 넘어가도 다음 달 판에서 그 줄이 여전히 번호 0 이면 그때 지워지고, 그 사이 정부가 번호를 채운 호만 옛 줄이 남을 수 있다) → `publish_ledger_release.py --ym <판>` → `post_load.py` · `post_load.py --check` → `build_sitemap.py` → 커밋 → 배포 뒤 `indexnow_ping.py --from-sitemap public/sitemap-buildings-1.xml` · 한 번 더 `indexnow_ping.py --from-sitemap public/sitemap-hubs.xml`(구 허브 · 결정 0043) → `backup_raw.py`(포털은 최근 3개월치만 남긴다).
> ③ **지하철**(결정 0045 PR⑥ · 신선도 18번 줄 = 기준월 + 2개월의 5일): 매달 5일 무렵 서울시가 전월분 게시 → `collect_seoul_subway.py --dry-run --end-month <지난달>`(행 수 0 이면 아직 미게시 — 기다린다) → `collect_seoul_subway.py --end-month <지난달>` → `load_seoul_subway.py --dry-run` → 실적재 → `post_load.py` · `post_load.py --check` → `backup_raw.py`. ⚠️ 전월분은 3일 무렵 작업(JOB_YMD)이라 5일 전엔 미게시(INFO-200 → pending 유지)가 정상 · 관문 ⒟(조인률 90%·미매칭 ≤ 10)가 멈추면 먼저 `--master-too` 로 역사마스터를 다시 받아 dry-run(새 역·개명 역이 붙는다) · 그래도 남으면 `scripts/seeds/subway_station_map.csv` 의 skip 줄이 마스터에 새로 생긴 역을 영영 빼는지 본다(skip 씨앗이 마스터 대조보다 먼저 돈다 · 맹점 검사 11-02) · 지난 달을 다시 넣을 땐 `--months` 없이 전체(사라진 역 참조 raise 를 푼다) · `--master-too` 로 받은 새 마스터에서 역 이름이 바뀌거나 빠지면 **옛 달**(적재기는 raw 전 달을 다시 넣는다)이 관문 ⒟ 에 걸린다 → 옛 이름은 `scripts/seeds/subway_station_map.csv` 의 map 줄로 새 역에 잇는다(당고개→불암산 꼴 · 2026-11-04 적대검증 🟡).
> ④ **건축 인허가**(2026-12-26 더함 — 신선도 표의 「건축 인허가」 줄 · 대장과 같은 날 새 판): **받기부터** `fetch_bldrgst_bulk.py --kind permit-basis` → `data/raw/arch_permit/<판>/` 이 생겼는지 → `load_arch_permits.py --dry-run`(「기준월」 줄이 새 판인지 · 관문 통과) → `load_arch_permits.py` → `post_load.py` · `post_load.py --check` → `backup_raw.py`. ⚠️ 받지 않고 적재기를 돌리면 폴더의 가장 새 파일(지난 판)을 다시 넣고 성공으로 끝난다.

> 📅 **분기마다**(결정 0045 PR④) — 상권 새 분기 전국 모드 적재 → `build_store_history.py`(가게 이력 빌드) → `load_store_history.py`(이력 적재) → `post_load.py` — 이 차례를 어기면 `--check` 가 [주의]·화면이 「…까지입니다」. 상권 적재와 **같은 날 이어서** 한다(「물결 3 적재는 상권 적재와 같은 날 넣지 않는다」의 예외 · 그물 1호 이슈 본문도 이 순서 · 2026-11-01 2단 맹점 검사 정정).

> 📅 **연 1회 — SGIS**(결정 0045 PR⑤) — 신선도 17번 줄(받은 날 + 12개월)이 「지났습니다」면 SGIS 자료제공에서 집계구 통계·경계를 다시 신청 → `data/raw/sgis_census/<요청번호>_<받은 날>/` → `build_sgis_district_pop.py` → `load_sgis_district_pop.py --dry-run` → 실적재 → `post_load.py` · `--check` → `backup_raw.py`.

> 💾 **원본 백업은 자동이 아니다.** 새 분기 zip을 받았거나 대량 수집을 마쳤으면 `backup_raw.py`를
> 직접 한 번 돌린다. 과거 분기 zip은 포털에서 내려가면 **재수집이 불가능**하다(절대 규칙 6).
