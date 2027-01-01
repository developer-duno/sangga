/**
 * 뷰 `v_floor_stack` 한 행 = "어느 건물의 어느 층" 하나.
 *
 * 이 화면은 이 뷰 하나만 읽는다. 원본 표(parcel·building_floor·unit_business)는
 * 공개키로 잠겨 있고 뷰만 열려 있다(2026-08-08 실측) — 읽을 수 있는 최소 범위다.
 */

/** 한 층 안의 용도별 구획. 면적이 큰 순으로 온다. */
export type FloorUse = {
  use: string | null;
  detail: string | null;
  area_m2: number | null;
};

/** (PNU, 층)으로 붙은 점포. 호 단위가 아니라 층 단위라 D등급(간접 추론)이다. */
export type Store = {
  name: string | null;
  cat: string | null;
};

export type FloorRow = {
  bld_id: string;
  pnu: string;
  /** 지상 n=n / 지하 n=-n / 옥탑=99. 0은 DB 제약으로 존재하지 않는다. */
  floor_no: number;
  floor_label: string | null;
  /** 연면적 산정 제외분(계단실·물탱크실 등)을 뺀 값 — 임대 가능 면적에 가깝다. */
  floor_area_m2: number | null;
  /** 제외분까지 전부 더한 값. */
  floor_area_gross_m2: number | null;
  segment_cnt: number | null;
  /** 그 층에서 면적이 가장 큰 용도. */
  main_use: string | null;
  uses: FloorUse[] | null;
  /**
   * 화면에 보일 건물 이름. **원본 건물명이 아니다** — 서버(`building_display_nm`)가
   * ① 건물명 끝의 개인 성명을 지우고 ② 건물명이 없으면 동명칭으로 대신하되
   * '주건축물제1동' 같은 일반 라벨은 버린 결과다(2026-08-08e).
   * 둘 다 없으면 null이고, 그때만 화면이 '(이름 없는 건물)'로 적는다.
   */
  bld_nm: string | null;
  approve_date: string | null;
  is_jiphap: boolean | null;
  road_addr: string | null;
  road_contact: string | null;
  /**
   * 같은 필지에 있는 건물 동 수. 1보다 크면 점포가 건물 간 중복으로 달린다
   * — 상권정보에 호정보가 전수 결측이라 (PNU, 층)으로만 붙일 수 있기 때문이다.
   */
  bld_cnt_in_pnu: number;
  store_cnt: number | null;
  stores: Store[] | null;
  /**
   * 건물 스펙 4칸 — **층이 아니라 건물 한 채**의 값이라 같은 건물의 모든 층 행에
   * 같은 값이 실려 온다(화면은 head 행 하나만 읽는다).
   *
   * ⛔ **0 은 "0" 이 아니라 "대장에 안 적힘"이다.** 원본이 미기재를 '0' 으로 주고,
   *    롯데월드타워가 주차 0·건폐율 0 으로 들어와 있어 값으로는 둘을 못 가른다.
   *    그래서 화면은 0 을 값으로 적지 않는다 — `describeSpec`(FloorStack.tsx)
   *    한 곳에서만 뜻을 정한다.
   * ⓘ "NULL 은 0행" 은 **현재 적재분(서울·대전 30개 구)의 관찰값**이지 구조적 보장이
   *    아니다 — 적재기는 결측을 NULL 로 쓴다(load_building_ledger.py 의 `_to_float`,
   *    주차는 4종이 전부 결측일 때 `sum_parking` 이 None). [C] 전국 적재 뒤에는 다시
   *    세어 볼 것. 화면은 어차피 0·null 을 똑같이 "미상"으로 적어 어느 쪽이어도 안 깨진다.
   */
  /** 연면적 ㎡. */
  total_area_m2: number | null;
  /** 용적률 %. 정의상 100%를 훌쩍 넘는 것이 정상이다(층을 쌓을수록 커진다). */
  far: number | null;
  /** 건폐율 %. 정의상 0~100 이지만 원본에 소스 오류가 섞여 있다(최댓값 79,095% 실측). */
  bcr: number | null;
  /**
   * 주차대수 — 한 숫자가 아니라 **주차 4종의 합**이다(옥내자주·옥내기계·옥외자주·
   * 옥외기계). 일부만 적힌 대장이면 적힌 것만 더한 **부분합**이라 실제보다 작을 수
   * 있다(load_building_ledger.py 의 `sum_parking`).
   */
  parking_cnt: number | null;
  /**
   * 승용 승강기 대수 — 아래 여섯 칸(2026-10-11c · 물결 2-1)은 위 스펙 칸처럼 **건물 한 채**의 대장 원값이라
   * 같은 건물의 모든 층 행에 같은 값이 실려 온다. 0 은 0, 빈값은 null 그대로다(승강기 0 에는 대장 미기재가
   * 섞여 있고, 호수 0 은 호 구분이 없는 일반건물의 정상값이다). 뜻풀이는 `lib/format.ts` 의
   * `describeElevator`·`describeHoCnt`·`describeStructure` 와 층별 화면 머리(FloorStack) 한 곳.
   *
   * ⚠️ 여섯 다 선택 필드다 — 이 칸을 주는 마이그레이션(2026-10-11c_building_elevator_ho)이 라이브에 적용되기
   *    전에는 서버가 안 보낸다. 안 오면(undefined) 그 칸 자체가 머리에 안 선다.
   */
  elevator_ride?: number | null;
  /** 비상용 승강기 대수 — 승용과 **따로 세는 칸**(비상용이 승용보다 많은 건물도 있다). 화면은 합만 적는다. */
  elevator_emgen?: number | null;
  /**
   * 대장 호수(호실 수). 집합건물이고 주거 주용도가 아닐 때만 화면에 적는다.
   * ⚠️ `BasePrice.ho_cnt`(기준시가 가운데값을 낸 호 수)와 이름만 같고 뜻이 다르다 — 서버 칸 이름이라 바꾸지 않는다.
   */
  ho_cnt?: number | null;
  /** 구조 이름(예: 철근콘크리트구조). 빈 글자는 서버가 null 로 준다. */
  strct_nm?: string | null;
  /** 내진설계 적용 여부. false 에는 1988년 전 건물·작은 건물·미기재가 섞여 있어 화면은 true 일 때만 적는다. */
  seismic_design?: boolean | null;
  /**
   * **건물** 주용도(`building.main_use` 원값 · 표제부 `mainPurpsCdNm` — 예 '공동주택'·'제2종근린생활시설').
   * 위 `main_use`(그 **층**에서 면적이 가장 큰 용도)와 다른 칸이다. 화면은 주거(공동주택·단독주택)면 대장 호수를
   * 숨기는 데만 쓴다(👤 2026-10-12 · 2026-10-11c 에 PR② 가 더함).
   */
  bld_main_use?: string | null;
  /**
   * 이 건물이 선 **필지의 대표 좌표**(2026-08-25a). 지도 마커 자리이자, 링크로 들어온
   * 사람의 건물을 되살릴 때 쓰는 값이다.
   *
   * ⛔ 서버는 `parcel.lat/lng` **칸이 아니라** `parcel.geom` 에서 뽑는다. 검색
   *    (`search_buildings`)과 상권 판정(`list_building_districts`)이 전부 geom 을 보므로,
   *    칸을 섞으면 같은 건물인데 **들어온 길에 따라 마커 자리가 갈린다**(2026-08-14e).
   * ⓘ 한 땅에 건물이 여럿이면 그 건물들이 **같은 자리**에 찍힌다(검색도 같은 한계다).
   * ⚠️ 선택 필드다 — 마이그레이션(2026-08-25a)이 적용되기 전 서버는 이 칸을 안 준다.
   *    없으면 마커만 안 찍히고 화면은 안 깨진다.
   */
  lat?: number | null;
  lng?: number | null;
};

/**
 * 화면 각주용 집계 한 행(뷰 `v_coverage_stats`).
 *
 * v_floor_stack과 **같은 분기 기준**이라 화면의 점포 목록과 각주가 항상 같은 분기를 말한다.
 */
export type CoverageStats = {
  /** '202603' 형태의 분기 스냅샷 키. */
  snapshot_ym: string;
  /** 그 분기의 전체 점포 수. */
  store_cnt: number;
  /** 그중 층이 적히지 않아 어느 층에도 붙지 못하는 점포 수. */
  floor_missing_cnt: number;
  /** 층 결측 비율(%). 소수 첫째 자리까지. */
  floor_missing_pct: number;
};

/** 건물이 들어가 있는 상권 하나. 이름·종류만 나온다(경계 좌표는 안 나간다). */
export type DistrictHit = {
  name: string | null;
  /** '골목상권'·'발달상권'·'전통시장'·'관광특구' 4종(서울 상권분석서비스 원본 그대로). */
  type: string | null;
};

/**
 * 함수 `list_building_districts(bld_id)`의 응답.
 *
 * ⚠️ **두 가지 "상권 없음"을 구분해야 한다.**
 *  · `covered: false` — 그 지역엔 상권 경계 자료 **자체가 아직 없다**(예: 대전).
 *    상권 밖이라는 뜻이 아니라 "알 수 없다"는 뜻이다.
 *  · `covered: true` + `districts: []` — 자료는 있는데 이 건물이 **어느 경계에도 안 든다**.
 *    이건 정상 상태다(서울에도 이런 건물이 흔하다).
 * 둘을 같은 문구로 말하면 "자료가 없는 것"을 "상권 밖"이라고 단정하게 된다.
 */
export type BuildingDistricts = {
  covered: boolean;
  districts: DistrictHit[];
  /**
   * 이 지역 상권 자료의 출처 목록(예: `['서울특별시 상권분석서비스']`).
   * 공공누리 1유형(출처표시) 의무라 상권을 보여줄 때 함께 나가야 하는데, 문구를 화면에
   * 박아 두면 소스가 늘어난 날(서울시 + 소상공인시장진흥공단) **코드를 한 줄도 안 고쳤는데
   * 거짓말이 시작된다**. 그래서 서버가 자료에서 읽어 준 것을 그대로 보여준다.
   *
   * ⚠️ 물음표(선택)인 이유: 이 키를 주는 마이그레이션 전의 라이브는 안 보낸다.
   * 그때는 출처 줄만 조용히 생략한다(상권 이름은 그대로 보인다).
   */
  sources?: string[];
};

// ── 실거래 사실 표시 (Stage A · 결정 0012) ──────────────────────────────────
//
// ⚠️ 여기 오는 값은 **추정이 아니다.** 신고된 거래이거나 그것을 센 값이다. 층만 예외가 있다 — 층 칸에 호 번호 앞 숫자가
//    든 분명한 거래는 서버가 건축물대장과 맞댄 바른 층으로 준다(결정 0050 · 나머지는 신고된 층 그대로).
//    (추정 밴드 Stage B 는 결정 0041 로 화면에서 내렸다 — 이 블록에 추정을 들이지 말 것.)

/** 함수 `list_parcel_transactions(pnu)` 한 행 = 그 필지에서 일어난 거래 하나. */
export type ParcelTransaction = {
  /** 지상 n=n / 지하 n=-n / 옥탑=99. ⚠️ 2017년부터 국토부가 층을 빈 값으로 줘 null 이 흔하다. */
  floor_no: number | null;
  /** 계약 년월 '202605'. */
  contract_ym: string;
  contract_day: number | null;
  /** 전용면적(㎡). */
  bld_area_m2: number | null;
  price_won: number;
  /** 원/㎡ (DB 생성 컬럼). 면적이 없으면 null. */
  unit_price: number | null;
  /** '집합'(구분소유) / '일반'(통건물). 통건물은 지번이 마스킹돼 여기 거의 안 온다. */
  tx_type: string | null;
  /**
   * 지분 거래(건물 일부 몫만 사고판 거래 — 2026-10-08a). 목록에는 그대로 나오고 화면이
   * '지분' 꼬리표를 단다(구 단가 계산에서는 서버가 뺀다 · 참고 시세는 결정 0041 로 내렸다).
   * ⓘ 선택 칸 — 마이그레이션 전 서버는 이 칸을 안 준다(undefined = 꼬리표 없음).
   */
  is_share?: boolean;
};

/** 건물을 통째로 판 거래 하나(`get_parcel_found_txs` 의 `whole`). */
export type FoundWholeTx = {
  contract_ym: string;
  contract_day: number | null;
  /** 건물 전체 넓이(연면적 ㎡). */
  bld_area_m2: number | null;
  /** 땅 넓이(㎡). */
  land_area_m2: number | null;
  price_won: number;
};

/**
 * 함수 `get_parcel_found_txs(pnu)` 의 답을 읽은 것 — 번지가 가려진 거래를 도로명과 넓이로 맞춰 찾은 것(`parseFoundTxs`).
 * ⛔ `unit` 의 `floor_no` 는 늘 null 이지만 「층 모름」이 아니라 **층을 안 적는 거래**다 — `txs`(2024년부터)와 한 목록에 섞지 않는다.
 */
export type FoundTxs = {
  /** 맞춰 찾은 자료가 몇 월 계약분까지인가('202612'). */
  last_ym: string;
  whole: FoundWholeTx[];
  /** 칸 거래 — 2023년 12월 계약분까지만. ㎡당 값은 값 ÷ 넓이(화면이 나눈 것). */
  unit: ParcelTransaction[];
};

/**
 * 함수 `get_sigungu_tx_stats(sigungu)` 한 행 = 그 구의 층대 하나.
 *
 * 다섯 칸(지하·1층·2층·3층이상·층미상)이 **항상 같은 순서로** 온다. 표본이 없으면
 * `n: 0` 으로 오지 그 칸이 빠지지는 않는다 — 칸이 사라지면 "그 층은 아예 안 판다"처럼 읽힌다.
 */
export type SigunguTxStat = {
  floor_band: string;
  /** 중앙값을 낸 실제 표본 수. 화면은 5건 미만이면 수치를 감춘다(검증 규칙의 미표시 원칙). */
  n: number;
  median_unit_price: number | null;
  p25_unit_price: number | null;
  p75_unit_price: number | null;
  /**
   * 집계한 창의 시작 달('202408'). 화면이 "최근 24개월"이라고만 적으면 갱신을 미룬 날
   * 그 문구만 조용히 거짓말이 되므로, 실제로 어느 달부터인지를 서버가 준다.
   */
  window_from: string | null;
  /** 구 이름. 화면에 지역명을 글자로 박지 않기 위해 서버가 준다. */
  sigungu_nm: string | null;
};

/**
 * 함수 `list_sigungu_basement_tx(sigungu)` 한 행 = 그 구의 지하 상가 거래 하나(결정 0051).
 *
 * 위 `SigunguTxStat` 의 「지하」 칸과 **같은 조건**이라 줄 수가 그 칸의 `n` 과 같다(서버 상한 100).
 * 지하는 건물 몇 곳의 거래뿐이라 가운데값 대신 이 낱건을 점으로 찍는다.
 */
export type SigunguBasementTx = {
  floor_no: number;
  contract_ym: string;
  bld_area_m2: number;
  price_won: number;
  unit_price: number;
  /** 이 답 안에서 땅마다 매긴 번호(건물 수를 세는 데만 쓴다). 땅을 모르면 null. */
  building_no: number | null;
};

/**
 * 함수 `get_sigungu_tx_yearly(sigungu)` 한 행 = 그 구의 **한 해**(결정 0027).
 *
 * 집합(구분소유) 거래만 세고, **자료가 있는 해만** 온다 — 빈 해를 0 으로 채우지 않는다.
 * 채우면 "그 해에는 한 건도 안 팔렸다"가 되는데, 실제로는 우리 창고에 그 해 자료가
 * 없는 것뿐이라 없는 사실을 지어내게 된다.
 *
 * ⚠️ 위 `SigunguTxStat`(층대 5칸 · 최근 24개월 창)과 **다른 표**다. 이쪽은 연도 축이고
 *    층을 가르지 않는다 — 한 카드에 섞어 그리면 같은 구의 두 숫자가 서로 안 맞아 보인다.
 */
export type SigunguTxYearly = {
  /** '2015' — 네 글자 연도. */
  yr: string;
  /** 단가가 있어 중앙값의 근거가 된 행 수. 화면은 `TX_MIN_SAMPLE` 미만이면 수치를 감춘다. */
  n: number;
  /** 그 해 집합 거래 전부(단가 유무 무관) — 층 미상 비율의 분모다. */
  n_all: number;
  median_unit_price: number | null;
  p25_unit_price: number | null;
  p75_unit_price: number | null;
  /**
   * 그 해 단가의 **근거가 된 거래 한 건**의 건물면적 중앙값(㎡) — 위 단가와 같은 모집단에서
   * 잰 값이다(2026-09-09b).
   *
   * ⚠️ **선택 칸이다.** 마이그레이션을 적용하기 전 라이브의 함수는 이 칸을 안 준다 —
   *    그때는 이 조각만 조용히 빠지고 나머지 줄은 그대로 선다(칸이 없다고 카드를 통째로
   *    버리면, 사실 한 칸을 더하려다 있던 카드를 없애는 셈이 된다).
   * ⛔ 숫자를 거르는 칸이 아니다 — 다른 해보다 유난히 작으면 초소형 구획이 무더기로
   *    거래된 해라는 것을 사람이 알아보게 하는 사실 한 칸이다.
   */
  median_area_m2?: number | null;
  /**
   * 층이 빈 거래 수. `TX_BASEMENT_MISSING_SINCE` 부터는 지하층 거래가 층이 빈 채로 들어와
   * 이 칸에 섞여 있다 — 그래서 이 비율은 "조사가 덜 됐다"가 아니라 "지하가 섞여 있다"에
   * 가깝다(화면이 그 사실을 각주로 적는다).
   */
  floor_missing: number;
  /** 그 해에 자료가 있는 달 수. 12 미만이면 화면이 "(9~12월분)"처럼 범위를 붙인다. */
  ym_cnt: number;
  /** 그 해 자료의 첫 달('200609'). 없으면 null. */
  first_ym: string | null;
  /** 그 해 자료의 끝 달('200612'). 없으면 null. */
  last_ym: string | null;
  /** 구 이름. 화면에 지역명을 글자로 박지 않기 위해 서버가 준다. */
  sigungu_nm: string | null;
};

/**
 * 함수 `list_base_prices(p_pnu)` 한 행 = 이 필지의 어느 층 하나.
 *
 * ⚠️ **파라미터 이름이 `p_pnu` 다**(컬럼명 `pnu` 와 겹치면 SQL 안에서 어느 쪽인지 갈리지
 *    않는다). 목(mock)은 인자 **이름**을 안 보므로 `{ pnu: … }` 로 잘못 부르면 테스트는
 *    전부 초록이고 **라이브에서만** PGRST202 가 난다.
 *
 * ⛔ **이건 시세가 아니다.** 국세청이 해마다 고시하는 **세금 매길 때 쓰는 기준가격**이고,
 *    같은 화면의 구 상가 단가(신고 거래를 센 값)·부동산원 임대료와는 **다른 자로 잰 다른 값**이다.
 *    서로 나누거나 견주는 문구를 쓰지 말 것(결정 0036 결정 15 · 결정 0041).
 *
 * ⛔ **총액으로 환산하지 말 것.** 이 함수는 면적을 **아예 안 내보낸다**. 총액을 재려면
 *    전용면적만이 아니라 (전용 + 공유)를 곱해야 하는데(공용부를 빼면 적게 나온다) 그
 *    면적이 여기 없다. (면적이 정말 필요하면 서버에 새로 청해서 받는다. 화면이 지어내지 않는다.)
 *
 * ⓘ 서버가 '상가' 종류만 모아 층마다 **가운데값**을 낸다. 그래서 `ho_cnt`(그 층에서 센
 *   호 수)가 늘 함께 온다 — 값만 떼어 내보내면 절대 규칙 3(근거·표본 병기) 위반이다.
 * ⓘ 오피스텔은 주거 가격이라 섞으면 상가 값이 끌려가므로 서버가 뺀다 — 그래서 **오피스텔만
 *   있는 건물은 빈 목록**으로 온다(0원이 아니다. 화면은 그때 줄을 안 그린다).
 */
export type BasePrice = {
  /**
   * 지상 n=n / 지하 n=-n / **옥탑=99**. 층별 스택과 같은 규칙이라 `formatFloor` 로 적는다
   * — 안 거치면 옥탑이 화면에 **"99층"**으로 그려진다(전국 14행뿐이라 눈으로는 거의 못 잡는다).
   *
   * ⚠️ **null 을 허용해 둔다.** 적재기가 층 구분값 셋(지상·지하·옥탑) 밖이면 적재를 통째로
   *    멈추므로 지금은 NULL 이 안 들어온다(2026-08-27 적재 담당 확인). 그래도 컬럼이 NULL 을
   *    허용하고 함수는 `group by n.floor_no` 로 그 묶음을 그대로 내보내므로, 화면은 그 줄을
   *    조용히 버린다 — 어느 층에도 붙일 수 없는 값을 억지로 얹는 것이 곧 거짓말이다.
   */
  floor_no: number | null;
  /**
   * ㎡당 고시가격(원)의 중앙값.
   *
   * ⚠️ 이름을 **서버가 정한다** — `supabase/schema.sql` 의 `list_base_prices` 반환 칸이
   *    `median_price_per_m2` 다. 한 글자만 어긋나도 여기서는 `undefined` 가 되어 줄이
   *    **조용히 사라지고**, 목(mock)은 그 어긋남을 못 보므로 테스트는 전부 초록이다
   *    (라이브에서만 티가 나는 종류다 — 서버 쪽을 고치면 여기도 같은 커밋에서 고친다).
   */
  median_price_per_m2: number;
  /**
   * 그 중앙값을 낸 호 수.
   * ⚠️ `FloorRow.ho_cnt`(대장 호수)와 이름만 같고 뜻이 다르다 — 서버 뷰 칸 이름이라 바꾸지 않는다.
   */
  ho_cnt: number;
  /**
   * 고시일 '2026-01-01'. 그 필지의 **가장 최근 고시일자 하나**라 해가 쌓여도 섞이지 않는다
   * (서버가 최근 한 해만 골라 센다). 화면은 이 값을 그대로 적는다 — 연도를 지어내지 않는다.
   */
  notice_date: string;
};

// ── 상권 임대 동향 (결정 0024 — 부동산원 조사값 그대로) ──────────────────────
//
// ⛔ **추정이 아니다.** 한국부동산원이 분기마다 표본을 조사해 공표한 값을 그대로 나른다.
//    층별 임대료도 부동산원이 층 구간마다 공표한 값이라 그대로 온다(결정 0031 — `floor_rent`).
//    건물·층별 임대료를 우리가 계산해 추정하는 일은 검증 수단이 생기기 전까지 하지 않는다
//    (절대 규칙 5). 그래서 이 타입에 `floor_util_ratio` 가 없다(있으면 언젠가 곱하게 된다).
// ⛔ **이 건물의 임대료가 아니다.** 이 건물이 속한 **상권**을 조사한 값이다.

/** 상권 하나 × 건물 종류 하나의 조사값(함수 `list_rent_stats` 한 행). */
export type RentStat = {
  /** 우리 상권 이름('역삼역'). 어느 상권의 값인지 화면이 밝히는 데 쓴다. */
  district_nm: string | null;
  /**
   * 부동산원 쪽 조사구역 이름 전체 경로('서울>강남>테헤란로').
   *
   * ⚠️ 우리 상권 이름과 **다른 이름**이라 함께 적는다. 한 상권이 조사구역 **둘**에 이어져
   *    있을 수 있고(부동산원이 건물 종류마다 서울 권역 분할을 달리한다), 그때는 같은
   *    상권 밑에 서로 다른 조사구역의 값이 나란히 온다 — 이름이 없으면 사람은 같은 것을
   *    두 번 보는 줄 안다.
   */
  rone_region_nm: string;
  /**
   * 건물 종류 — '집합상가' · '중대형상가' · '소규모상가' · '오피스'.
   *
   * ⛔ **넷을 더하거나 평균 내지 않는다.** 모집단이 다른 네 조사라 섞는 순간 아무것도 아닌
   *    숫자가 된다. 화면은 한 번에 하나만 보여주고, 무엇을 보는 중인지 늘 글자로 적는다.
   * ⚠️ 타입을 그 넷으로 좁히지 않는다(`LhNotice.kind_nm` 과 같은 이유) — 화면은 이 글자를
   *    그대로 적기만 하므로 종류가 늘어도 안 깨진다.
   */
  bld_type: string;
  /** 조사 분기 '2026Q2'. **줄마다 다를 수 있다**(종류·조사구역마다 최신 분기를 따로 고른다). */
  quarter: string;
  /** 공실률(%). 공표값 그대로. */
  vacancy_rate: number | null;
  /**
   * ㎡당 임대료. **단위가 천원/㎡ 다**(부동산원 공표 단위 `UI_NM` 그대로 — 원본 raw 실측).
   *
   * ⛔ 서버가 미리 원으로 바꾸지 않는다. "서버 값 = 공표값"이라는 대조를 남겨 두려고 그렇게
   *    했으므로, 원 단위로 바꿔 적는 일은 화면이 하고 그 사실도 화면이 밝힌다.
   * ⓘ 기간·층 기준은 부동산원 공식 정의로 확인됐다(결정 0031): **㎡당 한 달 값**(환산임대료
   *   ÷ 전용+공용 임대면적 · 관리비·부가가치세 제외)이고, 상가는 **1층 기준**(없으면 2층) ·
   *   오피스는 **3층부터 최고층까지의 평균**이다.
   */
  rent_per_m2: number | null;
  /**
   * 투자수익률(%). **분기 값**이다(원본 `DTACYCLE_CD='QY'`).
   *
   * ⛔ 4를 곱해 연으로 바꾸지 않는다 — 공표되지 않은 값을 우리가 지어내는 일이다.
   */
  yield_rate: number | null;
  /**
   * 소득수익률(%). **분기 값**이다(결정 0031 — 마이그레이션 2026-10-04a).
   *
   * ⚠️ **선택 칸이다** — 옛 함수의 답에는 아예 없다. 숫자가 아닌 것이 오면 화면은 이 값만 뺀다.
   * ⓘ 0.00 이나 음수도 값이다(원본을 소수 둘째 자리로 반올림한 결과) — null 일 때만 "없음".
   */
  income_yield_rate?: number | null;
  /**
   * 층 구간별 ㎡당 월 임대료. **단위는 천원/㎡**(`rent_per_m2` 와 같다). 결정 0031.
   *
   * 열쇠 = `-1`·`1`~`5`·`6+`(상가 3종) · `6-10`·`11+`(오피스). 0 이하는 적재기가 열쇠를 안 만든다.
   * ⚠️ **선택 칸이다** — 옛 함수의 답에는 없다. 모양이 이상하면 화면은 그 표(또는 그 줄)만 뺀다.
   * ⛔ 이 건물의 층 임대료가 아니라 **조사 상권의 평균**이다. 층 목록의 층 줄에 붙이지 않는다.
   */
  floor_rent?: Record<string, number> | null;
};

/**
 * 함수 `list_rent_stat_history(p_pnu)` 한 줄 — 조사구역 하나 × 종류 하나 × **분기 하나**(결정 0038 C · V5 · 2026-10-24b).
 * 임대 카드 줄(`RentStat` — 최신 한 줄)과 같은 조사구역을 같은 길로 찾는다. 값은 공표값 그대로(단위도 `RentStat` 와 같다).
 * ⓘ 빠진 분기는 줄이 없다 — 화면은 그 분기를 "–" 로 둔다(0 으로 안 그린다).
 */
export type RentStatHistory = {
  /** 부동산원 조사구역 이름 전체 경로 — `RentStat.rone_region_nm` 과 짝짓는 열쇠. */
  rone_region_nm: string;
  bld_type: string;
  /** '2026Q2'. */
  quarter: string;
  vacancy_rate: number | null;
  /** 천원/㎡(공표 단위 그대로). */
  rent_per_m2: number | null;
  /** 투자수익률(%) · 분기 값. 음수도 값이다. */
  yield_rate: number | null;
  income_yield_rate: number | null;
};

// ── 업종 분포 (결정 0014 "상권 지표 계산" 1단계) ────────────────────────────
//
// ⚠️ 여기 오는 값은 **추정이 아니다.** 상권정보에 등록된 점포를 그대로 센 개수다.
//    다만 "이 건물만의 점포"가 **아니라** 이 땅 둘레(상권·반경)의 점포다 — 이 건물 것도
//    그 안에 포함되고 이웃 가게까지 함께 센다. 층별 스택의 점포 칸과 세는 대상 자체가
//    다르므로 두 숫자를 견주면 안 된다.
// ⛔ 상호명은 한 글자도 오지 않는다(서버가 개수만 낸다). 그 상태를 유지할 것.

/** 업종 한 칸. 대분류(`list_industry_mix`)와 중분류(`list_industry_detail`)가 같은 모양이다. */
export type IndustryCat = {
  /** 대분류는 2자리('I2'), 중분류는 4자리('I201'). */
  cd: string;
  nm: string | null;
  n: number;
};

/** 한 스코프(상권 하나 또는 반경)의 집계. */
export type IndustryScope = {
  /** 이 스코프의 점포 총수. `cats` 의 합과 같다. */
  total: number;
  /** 많은 순으로 온다. 같으면 코드순이라 순서가 흔들리지 않는다. */
  cats: IndustryCat[];
};

/** 상권 하나의 집계 — 위 `IndustryScope` 에 상권 이름표가 붙은 것. */
export type IndustryDistrict = IndustryScope & {
  district_id: string;
  name: string | null;
  /** `list_industry_detail` 에는 안 온다(대분류 응답에만 있다). */
  type?: string | null;
  /** 공공누리 1유형(출처표시) 의무. ⛔ 화면에 글자로 박지 말 것. */
  source_nm?: string | null;
};

/**
 * 함수 `list_industry_mix(p_pnu)` 의 응답(대분류).
 *
 * ⚠️ **`radius` 가 null 인 것과 `total: 0` 인 것은 다른 말이다.**
 *  · `null`   — 필지 좌표가 없어 **잴 수가 없었다**(모른다). 화면은 그 블록을 감춘다.
 *  · `total:0` — 재 봤더니 반경 안에 점포가 없었다(사실).
 * 둘을 같이 다루면 "모르는 것"을 "없는 것"이라 말하게 된다.
 *
 * ⚠️ `districts` 를 **더하지 말 것.** 상권이 겹치는 자리의 점포는 양쪽에 세어진다
 *    (2026-08-22 라이브 실측: 상권 안 462,858곳 중 17,946곳 = 3.9%). 합계는 부풀려진다.
 */
export type IndustryMix = {
  /** 두 블록이 함께 쓰는 분기('202606'). 화면이 기준 시점을 글자로 박지 않게 서버가 준다. */
  snapshot_ym: string | null;
  /** 반경 몇 m 로 쟀나. 화면에 '500m'를 박으면 서버가 바꾸는 날 거짓말이 된다. */
  radius_m: number;
  districts: IndustryDistrict[];
  radius: IndustryScope | null;
};

/**
 * 함수 `list_industry_detail(p_pnu, p_cat)` 의 응답(고른 대분류 안의 중분류).
 *
 * ⚠️ `cat_l_cd` 는 **물어본 값을 그대로 되돌려 준 것**이다. 사용자가 그 사이 다른 업종을
 *    고르면 늦게 도착한 답을 버려야 하는데, 이 칸이 없으면 목록이 조용히 뒤바뀐다.
 */
export type IndustryDetail = {
  snapshot_ym: string | null;
  radius_m: number;
  cat_l_cd: string;
  districts: IndustryDistrict[];
  radius: IndustryScope | null;
};

// ── 업종별 층 분포 (물결 2-2 · 결정 0036 결정 18 ⑲~㉑) ─────────────────────────
//
// ⚠️ 위 업종 분포와 같다 — **추정이 아니라** 상권정보에 등록된 점포를 층 묶음으로 센 개수이고,
//    이 건물이 아니라 이 땅 둘레(상권·반경)의 가게다.
// ⛔ 상호명은 한 글자도 오지 않는다(서버가 개수만 낸다).
// ⚠️ `radius` 가 null 인 것(좌표가 없어 못 잼)과 `total: 0` 인 것(재 봤더니 없음)은 다른 말이다.

/**
 * 층 묶음 다섯 — 서버가 **늘 다섯 열쇠를 다** 준다(없는 묶음은 0).
 * `b` = 지하 · `'3+'` = 3층 이상(옥탑 포함) · `na` = 층 미상(원본에 층이 비어 있는 가게).
 */
export type IndustryFloorBands = { b: number; '1': number; '2': number; '3+': number; na: number };

/** 한 범위(상권 하나 또는 반경)의 층 묶음. `total` = 다섯 묶음의 합(층 미상 포함). */
export type IndustryFloorScope = { total: number; bands: IndustryFloorBands };

export type IndustryFloorDistrict = IndustryFloorScope & { district_id: string; name: string | null };

/** 함수 `list_industry_floors(p_pnu, p_cat_l, p_cat_m)` 의 응답. */
export type IndustryFloors = {
  snapshot_ym: string | null;
  radius_m: number;
  /** 물어본 대분류 그대로(늦게 온 답을 버리는 근거). */
  cat_l_cd: string;
  /** 물어본 중분류 그대로 — null 이면 대분류 전체. */
  cat_m_cds: string[] | null;
  /**
   * 그 분기가 '지하인데 층 모름' 칸이 채워진 분기인가(2026-10-14b · 물결 2-2c) — true 면 숫자 없이 '지하'라고만
   * 적힌 가게가 `b` 에 들어 있다. 선택 칸: 옛 서버(칸 없음)·boolean 아닌 값은 false 로 본다(`basementUnknownCounted`).
   */
  basement_unknown_counted?: boolean;
  districts: IndustryFloorDistrict[];
  radius: IndustryFloorScope | null;
};

// ── 업종 비중 비교 (물결 2-3 · 결정 0036 결정 18 ㉓~㉖) ─────────────────────────
//
// ⚠️ 이 숫자는 **판단이 아니라 견줄 숫자**다 — 같은 시·도 같은 종류 상권들(점포 30곳 이상)의 업종 비중을
//    크기순으로 세웠을 때 한가운데 값(배지 C · 비교값). 화면은 많다·적다를 말하지 않고 나란히 적기만 한다.
// ⛔ 지역 이름은 오지 않는다(`sido_cd` 두 자리만) — 화면이 `SIDOS`(regions.ts)로 붙인다.
// ⛔ 반경 블록 비교는 없다(비교 상대가 없다) — 응답에 radius 칸이 없다.

/** 고른 모집단. `scope` 'type' = 같은 종류끼리(`district_type`) · 'all' = 그 시·도 상권 전체(`district_type` null). */
export type IndustryMedianPop = {
  scope: 'type' | 'all';
  sido_cd: string;
  district_type: string | null;
  /** 모집단 상권 수(점포 30곳 이상 상권). */
  n: number;
};

/** 대분류 하나의 가운데값(%, 소수 첫째 자리). */
export type IndustryMedianCat = { cd: string; nm: string | null; med_pct: number };

/** 속한 상권 하나. `pop` null = 이 상권 점포가 `min_total` 미만이라 비교값을 안 낸다(그때 `cats` 는 빈 배열). */
export type IndustryMedianDistrict = {
  district_id: string;
  type: string | null;
  total: number;
  pop: IndustryMedianPop | null;
  cats: IndustryMedianCat[];
};

/** 함수 `list_industry_median(p_pnu)` 의 응답. */
export type IndustryMedian = {
  snapshot_ym: string | null;
  /** 이 상권 점포가 이 수 미만이면 비교값을 안 적는다(서버 값 — 화면에 30 을 박지 않는다). */
  min_total: number;
  /** 모집단 상권이 이 수 미만인 종류는 시·도 전체로 대신한다. */
  min_pop: number;
  districts: IndustryMedianDistrict[];
};

/**
 * 함수 `list_industry_median_m(p_pnu, p_cat_l)` 의 응답(물결 2-3b · 결정 0036 결정 18 ㉗~㉚) — 고른 대분류 **안**의
 * 중분류 몫 가운데값. 모양은 형제 `IndustryMedian` 과 같되 뜻이 둘 다르다:
 *  · 상권 줄의 `total` = 그 상권의 **그 대분류** 가게 수(상세 블록 머리 `음식 120곳` 과 같은 수) · `cats` = 중분류.
 *  · 모집단 = 그 대분류 가게가 `min_total` 곳 이상인 상권(상권 전체 점포가 아니다).
 * ⛔ 그 상권에 그 대분류 가게가 0 이면 그 상권 줄이 아예 없다(상세 블록이 이미 '… 가게가 없습니다').
 */
export type IndustryMedianM = IndustryMedian & {
  /** 물어본 대분류를 되돌려 준 것 — 늦게 온 답(그 사이 다른 대분류를 고름)을 버리는 데 쓴다. */
  cat_l_cd: string;
};

/**
 * 함수 `count_nearby_permits(p_pnu)` 의 응답 — 이 땅 둘레의 **미준공 상업 계열 건축 인허가**.
 *
 * 위 업종 분포와 같은 카드에 서지만 **자로 잰 것이 다르다**: 저쪽은 지금 장사 중인 가게
 * 개수이고, 이쪽은 아직 다 안 지어진 건물 동수다. 그래서 두 숫자를 더하거나 견주면 안 된다.
 *
 * ⚠️ **추정이 아니라 공식 인허가 기록**이다. 그렇다고 "곧 완공"·"예정"이라 적지 않는다 —
 *    허가를 받고도 안 짓거나 용도가 바뀌는 일이 흔해서, 우리가 아는 사실은 "그 달 기준으로
 *    이런 허가가 살아 있다"까지다.
 * ⓘ 자료가 하나도 없으면 `total_cnt: 0` 으로 온다. 그때 화면은 그 줄만 조용히 생략한다
 *   ("없음"이라 적으면 모르는 것과 없는 것이 뒤섞인다 — 업종 분포와 같은 규칙).
 */
export type NearbyPermits = {
  /** 미준공 상업 계열 인허가 건물 수. */
  total_cnt: number;
  /**
   * 그중 **실착공**까지 간 것. 나머지(`total_cnt - started_cnt`)가 '허가만' 받은 것이다.
   *
   * ⚠️ 뜻이 부분집합이라 `total_cnt` 보다 클 수 없다. 그런데도 크게 오면 화면은 그 줄을
   *    통째로 버린다 — 쪼갤 수 없는 수를 억지로 쪼개면 '허가만 -3동'이 나온다.
   */
  started_cnt: number;
  /**
   * 그중 **기준월 말일 기준으로 허가 후 2년 넘게 착공 기록이 없는** 것(마이그레이션 2026-09-05b).
   *
   * ⛔ **"허가가 실효됐다"는 뜻이 아니다.** 원본(건축HUB 기본개요)에 실효 상태 칸이 아예
   *    없어서, 우리가 아는 것은 "그 달 자료에 착공 기록이 없다"까지다. 화면 문장도 거기까지만
   *    말한다(사장님 결재 2026-09-05).
   * ⚠️ **선택 칸이다.** 2026-09-05b 를 아직 안 올린 라이브는 이 칸을 안 준다 — 그때는 그
   *    문장만 조용히 빠지고 나머지 줄은 그대로 선다.
   * ⚠️ `total_cnt` 에서 빼는 수가 아니라 **그 안에 들어 있는 부분집합**이다. 착공한 것은
   *    세지 않으므로 `total_cnt - started_cnt` 를 넘을 수 없다.
   */
  stale_cnt?: number;
  /** 어느 달 기준으로 센 것인가('202607'). 화면이 연·월을 글자로 박지 않게 서버가 준다. */
  base_ym: string;
};

/**
 * 지금 검색할 수 있는 시군구 하나(뷰 `list_open_sigungu()` 한 행).
 *
 * ⚠️ 이 목록은 서버에서만 받는다 — 프론트에 하드코딩하면 자료 없는 구를 고를 수 있게
 * 되고, 고르면 아무것도 안 나와 "고장난 것"처럼 보인다.
 */
export type OpenSigungu = {
  sido_code: string;
  sido_nm: string;
  sigungu_code: string;
  sigungu_nm: string;
  building_cnt: number;
};

/**
 * LH(한국토지주택공사)가 낸 상가 분양·임대 공고 하나(함수 `list_lh_notices` 한 행).
 *
 * ⛔ **값(분양가·보증금·임대료)은 담지 않는다.** 조건은 공고문마다 다르고 정정 공고로
 *    바뀌기도 해서, 우리가 옮겨 적는 순간 틀릴 수 있는 값이 된다. 화면은 "무엇이 열려
 *    있는지"만 말하고 나머지는 링크로 넘긴다.
 * ⓘ 거르기·정렬은 **서버가 한다**(마감 지난 공고 제외 · 해당 시도 + 전국 공고 · 마감
 *   임박순). 화면에서 다시 거르지 않는다 — 같은 규칙이 두 곳에 있으면 언젠가 갈린다.
 */
export type LhNotice = {
  /** 공고 하나를 가리키는 열쇠. 목록의 key 로 쓴다. */
  pan_id: string;
  pan_nm: string;
  /**
   * 공고 종류. 지금은 넷이다 — '분양 입찰' · '임대 추첨' · '임대 입찰' · '공모·심사'.
   *
   * ⚠️ 타입을 그 넷으로 **좁히지 않는다.** 화면은 이 글자를 배지에 그대로 적기만 하므로
   *    새 종류가 생겨도 안 깨지는데, 좁혀 두면 런타임 검사(문자열인가)와 타입이 어긋나
   *    "검사는 통과했는데 타입은 거짓말"인 상태가 된다.
   */
  kind_nm: string;
  /**
   * 진행 상태('공고중'·'접수중' 등). 이것도 서버 글자를 그대로 적는다.
   *
   * ⚠️ **null 일 수 있다.** DB 컬럼이 nullable(text, NOT NULL 없음)이고, 수집기
   *    (`record_to_row`)가 빈 값을 NULL 로 적는다 — 즉 **원본이 이 칸을 비워 주면
   *    NULL 이 들어온다.** null 이면 화면은 그 칸만 비우고 나머지 줄은 그대로 그린다.
   *    ⓘ 지금 라이브에는 NULL 이 **0건**이다(531행 실측, 2026-09-01). 그래서 이건
   *      "지금 나는 사고"가 아니라 **잠복**이다 — 목록 검증이 `.every()` 라 그런 행이
   *      하나만 섞여도 카드가 **통째로** 사라지므로, 나기 전에 막아 둔다.
   *      (초안에는 "그런 행이 실제로 있다"고 적었는데 라이브를 안 재고 쓴 말이었다 —
   *       2026-09-01 독립 검토에서 정정.)
   */
  pan_ss: string | null;
  /** 공고일·마감일. **없을 수 있다**(마감일이 안 정해진 공고가 있다). */
  notice_date: string | null;
  close_date: string | null;
  /**
   * LH 쪽 상세 페이지. 화면은 이 주소로만 넘긴다(신청·가격을 우리가 옮겨 적지 않는다).
   *
   * ⚠️ **null 일 수 있다** — `pan_ss` 와 같은 이유(DB nullable + 원본 결측). null 이면
   *    `isHttpUrl` 이 걸러 링크를 아예 안 만든다(주소 모양이 아닌 값과 같은 처리).
   */
  dtl_url: string | null;
  /** 우리가 이 줄을 받아 둔 시각. 요약 줄에 그대로 밝힌다 — 낡음을 감추지 않는다. */
  collected_at: string;
  /**
   * **LH 가 지역을 '전국'이라 적었나**(결정 0026 · 마이그레이션 2026-09-05c).
   *
   * ⛔ '지역 칸이 비었다'는 뜻이 **아니다** — 빈 칸은 이 값이 false 로 들어온다
   *    (수집기 `map_sido` 실측). 즉 이건 결측이 아니라 **LH 가 적어 준 말**이다.
   * ⚠️ 그런데 그렇게 적힌 공고의 제목은 인천계양·부산명지처럼 **특정 도시**인 경우가
   *    대부분이다(2026-09-05 실측: 서울 39줄 중 35줄). 그래서 화면은 이 줄들을 접어
   *    두고, **제목을 보고 지역을 추측하지는 않는다**(틀린 지역표는 없느니만 못하다).
   * ⓘ **선택 칸이다** — 05c 이전 라이브는 이 값을 안 준다. 그때는 전부 지역 공고로
   *   보고 지금까지처럼 한 목록에 늘어놓는다(화면이 조용히 옛 모습으로 돌아간다).
   *   `null` 도 같은 뜻으로 받는다 — 검증기가 null 을 통과시키므로(한 줄 때문에 카드가
   *   통째로 사라지지 않게) 타입도 그 사실을 그대로 적는다.
   */
  is_nationwide?: boolean | null;
  /**
   * 같은 공고가 **나 말고 몇 줄 더 있었나**(0 이면 재게시 없음).
   *
   * 대괄호 표시([정정공고] 등)와 공백을 지운 제목이 같은 줄을 서버가 하나로 묶고,
   * 그중 최신 한 줄에 이 수를 실어 준다. 화면은 0보다 클 때만 "정정·재게시 N회"를 적는다.
   * ⓘ `is_nationwide` 와 같은 이유로 **선택 칸**이고 `null` 도 받는다(05c 이전 라이브는
   *   안 준다). null 이면 꼬리표를 안 붙인다.
   */
  dup_cnt?: number | null;
};

// ── 지도에 그리는 상권 면 (정적 파일 public/districts.geojson) ──────────────
//
// 경계는 DB에서 조회하지 않고 미리 구워 둔 파일에서 읽는다(결정 0010 §3). 상권은
// 1,687개뿐이고 거의 안 변하는데, 지도를 열 때마다 도형을 뽑으면 느리기만 하다.

/** GeoJSON 좌표 한 점. ⚠️ **[경도, 위도] 순서**다 — 카카오맵의 {lat, lng}과 반대다. */
export type Position = [number, number];

/** 폴리곤의 고리 하나. 첫 고리가 바깥 테두리이고, 뒤따르는 고리는 구멍이다. */
export type Ring = Position[];

export type DistrictGeometry =
  | { type: 'Polygon'; coordinates: Ring[] }
  | { type: 'MultiPolygon'; coordinates: Ring[][] };

/** 상권 면 하나의 속성. 굽는 스크립트(scripts/build_district_geojson.py)가 넣는 칸 그대로. */
export type DistrictProps = {
  district_id: string;
  district_nm: string | null;
  district_type: string | null;
  /**
   * 출처 문구(예: '서울특별시 상권분석서비스'). 공공누리 1유형(출처표시) 의무라
   * 지도에 함께 나가야 한다 — ⛔ 화면에 글자로 박지 말 것. 소스가 둘이 된 순간
   * (서울시 + 소상공인시장진흥공단) 코드를 안 고쳤는데 한쪽에 거짓말이 된다.
   */
  source_nm: string;
  sigungu_code: string;
  area_m2: number | null;
};

export type DistrictFeature = {
  type: 'Feature';
  properties: DistrictProps;
  geometry: DistrictGeometry;
};

export type DistrictGeoJson = {
  type: 'FeatureCollection';
  /** 굽던 시점의 라이브 상태. `post_load.py --check`가 이 값으로 파일이 낡았는지 잡는다. */
  meta: { district_cnt: number; max_computed_at: string };
  /**
   * ⚠️ **면적 내림차순**으로 구워져 있고, 이 순서가 곧 그리는 순서다(결정 0010 §5).
   * 뒤집으면 좁은 골목상권이 넓은 발달상권에 덮여 보이지 않는다. 정렬하지 말 것.
   */
  features: DistrictFeature[];
};

/** 검색 결과 한 줄 = 건물 하나(층 여러 개를 접은 것). */
export type BuildingHit = {
  bld_id: string;
  pnu: string;
  /**
   * 화면에 보일 건물 이름. `FloorRow.bld_nm`과 **같은 규칙**(서버 `building_display_nm`)이다
   * — 개인 성명은 지워지고, 건물명이 없으면 동명칭이 대신 온다(일반 라벨은 제외).
   * 검색도 이 값 하나만 보므로 **보이는 것 = 검색되는 것**이 항상 일치한다.
   */
  bld_nm: string | null;
  road_addr: string | null;
  /**
   * 지번(구주소) 한 줄. 예: '서울특별시 강남구 역삼동 823-4'.
   *
   * 실무에서 지번으로 찾는 일이 많아 검색 대상에 넣었다(2026-08-11). 화면에도
   * 같이 보여줘야 "823-4로 검색했는데 왜 이 건물이 나왔나"를 알 수 있다.
   *
   * ⚠️ 선택 필드다 — 마이그레이션(2026-08-11_search_by_jibun)이 라이브에 적용되기
   *    전에는 서버가 이 칸을 안 준다. 없으면 그냥 안 보이면 된다(화면은 안 깨진다).
   */
  jibun_addr?: string | null;
  /**
   * 이 건물이 선 필지의 좌표(`parcel.geom`에서 뽑은 것). 지도에 마커를 찍는 데만 쓴다.
   *
   * ⚠️ 선택 필드다 — `jibun_addr`와 같은 이유다. 이 칸을 주는 마이그레이션
   *    (2026-08-14e_search_with_coords)이 라이브에 적용되기 전에는 서버가 안 보낸다.
   *    없으면 마커만 안 찍히면 된다(지도도 화면도 안 깨진다).
   *
   * ⚠️ 건물이 아니라 **필지** 좌표다. 한 땅에 여러 동이 있으면 같은 점을 가리킨다.
   */
  lat?: number | null;
  lng?: number | null;
  bld_cnt_in_pnu: number;
  /** 옥탑을 포함한 전체 층 수(뷰 한 행 = 한 층). */
  floor_cnt: number;
  /**
   * 옥탑(99)을 **뺀** 최저·최고 층. 옥탑은 층수가 몇이든 99 하나로 합쳐지므로
   * 여기에 섞으면 "지하 7층 ~ 옥탑"이 되어 지상 최고층(19층)이 사라진다.
   * 층이 옥탑밖에 없으면 둘 다 null.
   */
  min_floor: number | null;
  max_floor: number | null;
  /** 옥탑 층이 따로 있는가. 범위 뒤에 "+ 옥탑"으로 붙인다. */
  has_roof: boolean;
  /**
   * 검색어에 걸린 **전체** 건물 수. 서버 함수 `search_buildings`가 모든 행에 같은 값으로
   * 실어 보낸다 — 목록은 상위 일부만 오므로 "몇 개 중 몇 개"를 정직하게 말하려면 이게 필요하다.
   */
  total_cnt?: number;
  /**
   * 소유 구조 세 칸 — `building` 표 원값 그대로(2026-10-09a · 결정 0036 결정 5). 이름·형은
   * 층별 행(`FloorRow`)의 같은 칸과 같다: 사용승인일은 'YYYY-MM-DD' 글자, null 은 null,
   * 주차 0 은 0. '미상'으로 읽을지는 화면이 정한다 — 역할 = 중개사일 때 검색 결과 줄의 소유 구조
   * 한 줄(`lib/format.ts` 의 `describeOwnership` · 2026-10-11 물결 1-A2(iii)): null 은 '미상',
   * 세 칸이 모두 undefined(옛 서버)면 줄 없음.
   *
   * ⚠️ 선택 필드다 — `jibun_addr`·`lat` 와 같은 이유다. 이 칸을 주는 마이그레이션
   *    (2026-10-09a_search_ownership_cols)이 라이브에 적용되기 전에는 서버가 안 보낸다.
   */
  is_jiphap?: boolean | null;
  approve_date?: string | null;
  parking_cnt?: number | null;
  /**
   * 대장 호수·승강기 두 칸 — `building` 표 원값 그대로(2026-10-11c · 물결 2-1). 이름·형은 층별 행(`FloorRow`)의
   * 같은 칸과 같다: 0 은 0, null 은 null. 뜻풀이는 `lib/format.ts` 의 `describeHoCnt`·`describeElevator` 한 곳.
   *
   * ⚠️ 선택 필드다 — 이 칸을 주는 마이그레이션(2026-10-11c_building_elevator_ho)이 라이브에 적용되기 전에는
   *    서버가 안 보낸다(둘 다 안 오면 소유 구조 줄에서 그 조각이 빠진다).
   */
  ho_cnt?: number | null;
  elevator_ride?: number | null;
  elevator_emgen?: number | null;
  /** 건물 주용도(`building.main_use` 원값 — 층별 행의 `bld_main_use` 와 같다). 주거면 대장 호수 조각을 숨긴다. */
  bld_main_use?: string | null;
};

/**
 * 함수 `list_district_buildings(p_district_id, p_limit, p_offset[, p_cat_m])`의 한 줄 = **땅 하나**.
 *
 * ⛔ `store_cnt` 는 "이 건물의 점포"가 아니라 **"이 땅의 점포"** 다. 층별 화면의 점포 칸과
 *    **세는 대상이 다르므로**(거기는 그 건물의 층에 붙은 점포) 화면 문구가 이것을 흐리면
 *    두 화면이 서로 다른 말을 하는 것처럼 보인다.
 */
export type DistrictLand = {
  pnu: string;
  /** 이 **땅**의 점포 수(최신 분기). 0 이 정상일 수 있다. 업종 칩을 골라도 늘 땅 전체다. */
  store_cnt: number;
  /**
   * 그중 창업자가 고른 업종(칩의 짝 중분류 — 인자 `p_cat_m`) 점포 수(2026-10-11a · 물결 2-2b).
   * 칩 '전체'(인자를 안 보냄)면 null.
   *
   * ⚠️ 선택 필드다 — 이 칸을 주는 마이그레이션(2026-10-11a_district_buildings_industry)이 라이브에
   *    적용되기 전에는 서버가 안 보낸다.
   */
  cat_store_cnt?: number | null;
  /** 이 땅에 선 동 수(층 자료가 있는 것만). 1 보다 크면 "같은 땅에 N동"을 적는다. */
  bld_cnt_in_pnu: number;
  /** 대표 동(연면적이 가장 큰 것). 아래 칸들은 검색 결과(`BuildingHit`)와 같은 모양이다. */
  bld_id: string;
  bld_nm: string | null;
  road_addr: string | null;
  jibun_addr: string | null;
  lat: number | null;
  lng: number | null;
  floor_cnt: number;
  min_floor: number | null;
  max_floor: number | null;
  has_roof: boolean;
  /** 상한에 잘리기 전 전체 규모. 모든 행에 같은 값으로 온다. */
  total_parcel_cnt: number;
  total_bld_cnt: number;
};

/**
 * 함수 `list_parcel_buildings(p_pnu)`의 한 줄 = 그 땅에 선 **동 하나**.
 *
 * ⓘ `dong_nm` 이 따로 있는 이유는 한 땅의 동들이 건물명을 공유하기 때문이다
 *   (롯데호텔 4동 전부 '롯데호텔 및 백화점' — 본관동·신관동·부속건물 2동으로만 갈린다).
 */
export type ParcelBuilding = {
  bld_id: string;
  bld_nm: string | null;
  dong_nm: string | null;
  total_area_m2: number | null;
  floor_cnt: number;
  min_floor: number | null;
  max_floor: number | null;
  has_roof: boolean;
};

// ── 상호명으로 찾기 (결정 0028) ──────────────────────────────────────────────

/**
 * 함수 `search_stores(q, lim, sigungu, p_offset)` 의 한 줄 = **땅 하나**.
 *
 * ⛔ 건물이 아니라 **땅(필지)** 이다 — `DistrictLand` 와 같은 이유다(점포는 필지 단위로만
 *    셀 수 있다). 그래서 `match_store_cnt` 는 "이 **건물**의 가게"가 아니라 **"이 땅의 가게"**
 *    이고, 층별 화면의 점포 칸과 **세는 대상이 다르다**. 화면 문구가 이것을 흐리면 두 화면이
 *    서로 다른 말을 하는 것처럼 보인다.
 *
 * ⛔ **앞 12칸(`pnu` ~ `has_roof`)은 `BuildingHit` 과 같은 모양**이라 그대로 층별 화면으로
 *    넘길 수 있다(대표 동 = 연면적 최대). 단 옮겨 담을 때 칸을 하나씩 옮긴다
 *    (`storeToHit`) — 통째로 넘기면 `match_store_cnt` 가 건물 상태에 얹혀 흘러다닌다.
 *
 * ⚠️ **거의 모든 칸이 null 일 수 있다.** 검색어가 너무 넓으면 서버가 `too_broad=true` 인
 *    **한 줄만** 보내는데, 그 줄은 `total_parcel_cnt`·`total_store_cnt` 말고는 전부 비어 있다.
 *    모양 검사에서 이 칸들을 필수로 잡으면 그 한 줄 때문에 **목록 전체가 거부된다**
 *    (LH 공고에서 실제로 났던 사고 — `.every()` 구조라 한 줄이 통째를 날린다).
 */
export type StoreHit = {
  /**
   * 땅 열쇠.
   *
   * ⛔ **`too_broad` 한 줄에서는 null 로 온다**(서버가 `null::char(19)` 를 보낸다) — 모양
   *    검사가 문자열만 받으면 그 한 줄 때문에 목록 전체가 거부돼 안내가 사라진다.
   *    글자로 못 박아 둔 것은 보통 줄이 이 값에 기대기 때문이다(`key`·`storeToHit`).
   */
  pnu: string;
  /** 대표 동. ⚠️ 이 땅에 건물 기록이 없으면 null 이라 층별 화면으로 갈 수 없다. */
  bld_id: string | null;
  bld_nm: string | null;
  road_addr: string | null;
  jibun_addr: string | null;
  lat: number | null;
  lng: number | null;
  bld_cnt_in_pnu: number | null;
  floor_cnt: number | null;
  min_floor: number | null;
  max_floor: number | null;
  has_roof: boolean | null;
  /** 검색어에 걸린 상호 **원문**(서버가 최대 3개). 화면에 그대로 적는다. */
  matched_names: string[] | null;
  /** 이 **땅**에서 검색어에 걸린 가게 수. `matched_names` 보다 크면 "외 N곳". */
  match_store_cnt: number | null;
  /** 상한에 잘리기 전 전체 규모. 모든 행에 같은 값으로 온다. */
  total_parcel_cnt: number;
  total_store_cnt: number;
  /** 참이면 이 줄은 결과가 아니라 **"너무 넓다"는 답**이다(정확히 한 줄만 온다). */
  too_broad: boolean;
  /**
   * 점포 자료의 기준 분기 'YYYYMM'. 화면 도장("2026년 6월 기준 점포 자료")에 쓴다.
   *
   * ⛔ 화면에 분기를 글자로 박지 않는다 — 새 분기를 적재하는 순간 화면만 옛 분기를 말한다.
   * ⚠️ **전역** 최신 분기다(지역별로 어긋나면 그 지역 가게가 통째로 안 나온다) —
   *    `v_floor_stack` 에서 물려받은 알려진 결함이다.
   */
  store_snapshot_ym: string | null;
};

// ── 이 자료는 언제 것인가 (2026-09-05d) ──────────────────────────────────────
//
// ⛔ 여기 오는 값은 **화면이 아는 것이 하나도 없다.** 자료 이름·기준 종류·주기까지 전부
//    서버가 준다 — 화면에 글자로 박아 두면 자료가 하나 늘거나 주기가 바뀌는 날 화면만
//    옛말을 한다(각주 숫자를 `v_coverage_stats` 로 옮긴 것과 같은 이유).

/** 함수 `get_data_freshness()`의 한 줄 = 자료 한 갈래. */
export type DataFreshnessRow = {
  /** 자료 이름('점포·업종 (상권정보)'). 화면이 그대로 적는다. */
  src: string;
  /**
   * 기준값이 **무엇인가** — '분기' · '계약월' · '판' · '기준월' · '고시일' · '적재일' ·
   * '계산일' · '수집일' · '공시 연도'(2026-10-12b — 그전 필지 줄은 '갱신일' · 2026-10-15a — 건축물대장 줄은
   * 그전 '적재일'이 '판'이 됐다).
   *
   * ⚠️ 타입을 그 아홉으로 **좁히지 않는다**(`LhNotice.kind_nm` 과 같은 이유). 화면은
   *    이 글자를 그대로 적고, 값을 어떻게 읽을지만 값의 모양 네 갈래(분기·달·날짜·연도)로 가른다.
   */
  basis_kind: string;
  /**
   * 기준값 그 자체 — '202606' · '2026Q2' · '2026-08-27' · '2026'(공시 연도).
   *
   * ⚠️ **null 일 수 있다.** 그 자료가 아직 한 행도 없다는 뜻이고, 그때도 줄은 그대로
   *    나온다(화면이 '자료 없음'이라 적는다). 줄을 빼면 "그런 자료를 안 쓴다"로 읽힌다.
   */
  basis: string | null;
  /**
   * 다음 갱신 예정일('2026-10-31'). 서버가 **규칙으로 계산**한 값이다.
   *
   * ⛔ **null 이 정상인 자료가 있다** — 상권 경계·LH 는 정해진 주기가 없다(필지는 2026-10-12b ·
   *    실거래·건축물대장은 2026-10-15a 부터 주기가 있다). 없는 주기를 지어내면 "늦었다"는 거짓 신호가 뜬다.
   */
  next_expected: string | null;
  /** 사람 말로 적은 주기('분기마다 …'). 이것도 서버가 준다. */
  cadence: string;
};

// ── 호실 구성표 (결정 0032) ──────────────────────────────────────────────────
//
// ⛔ 층 종류는 **서버 한 곳**(`list_unit_floor_summary`·`list_floor_units` 의 같은 판정식)이
//    정한다. 화면은 받은 값을 글로 옮기기만 한다 — 화면이 따로 판정하면 요약과 목록이 갈린다.

/**
 * 층 종류. `commercial`·`mixed` 만 호 목록을 준다(서버가 막는다).
 * `mixed` 는 상가+오피스텔과 상가+주거를 **가르지 않는다** — 그래서 섞임 안내도 둘을 골라 말하지 않는다.
 */
export type UnitFloorKind = 'commercial' | 'mixed' | 'residential' | 'officetel' | 'unknown';

/** 함수 `list_unit_floor_summary(p_bld_id)` 한 줄 = 층 하나. */
export type UnitFloorSummary = {
  /** 층. **null 이면 "층 미상" 호실 묶음**이다(어느 층 줄에도 붙일 수 없다). */
  floor_no: number | null;
  /** 그 층의 호실 줄 수(복층 호실은 걸친 층마다 한 번씩 센다). */
  unit_cnt: number;
  /**
   * 전용면적 가운데값·최소·최대(㎡). ⛔ `residential`·`officetel`·`unknown` 층은 **셋 다 null**
   * (한두 세대뿐인 층이면 그 집 크기가 공개 주소로 나간다 — 서버가 막는다).
   */
  median_area_m2: number | null;
  min_area_m2: number | null;
  max_area_m2: number | null;
  floor_kind: UnitFloorKind;
};

/** 함수 `list_floor_units(p_bld_id, p_floor_no, p_limit, p_offset)` 한 줄 = 호실 하나. */
export type FloorUnit = {
  /** 호 이름 — 대장 **원문 그대로**. null·'' 둘 다 올 수 있다(화면이 "(호 이름 없음)"). */
  ho: string | null;
  /** 전용면적(㎡). 공용 제외 — 분양면적이 아니다. */
  excl_area_m2: number | null;
  /** 쪽 나누기 전 그 층 전체 호실 수(모든 줄에 같은 값). */
  total_cnt: number;
};

// ── 상권 개업·폐업 (서울시 공표 · 결정 0033) ────────────────────────────────
//
// ⛔ **공표값 그대로다.** 서울시 상권분석서비스(점포-상권)가 분기마다 상권 × 업종으로 공표한
//    점포 수·개업·폐업을 서버가 상권마다 더해 준다. 상권 전체 비율도 서버가 서울시 산식
//    (개업·폐업 점포 ÷ 유사 업종 점포 × 100)으로 낸다 — 화면은 다시 나누지 않는다.
// ⛔ **이 건물의 값이 아니다.** 이 건물이 속한 **서울시 상권 전체**의 값이다.
// ⓘ 분기 표기는 서울시 꼴 그대로 다섯 자리(연도 넷 + 분기 하나 · Q 없음)다.

/** 함수 `list_district_openclose` 의 줄 상태. 앞 셋은 건물 단위로 **한 줄만** 온다. */
export type OpenCloseStatus = 'no_coord' | 'not_seoul' | 'outside_seoul_district' | 'ok' | 'no_data';

/**
 * 상권 하나 × 분기 하나의 합(그 상권의 업종 행 전부를 더한 것).
 *
 * ⛔ 유사 업종 점포 수 합이 30 곳이 안 되면 두 비율이 **null** 이다(개수만 온다).
 * ⓘ 개수 칸은 늘 수다(열쇠가 없거나 수가 아니면 화면 모양 검사가 카드째 거부한다). 비율 둘만 null 이 될 수 있다.
 */
export type OpenCloseQuarter = {
  quarter: string;
  similr_induty_stor_co: number;
  stor_co: number;
  frc_stor_co: number;
  opbiz_stor_co: number;
  clsbiz_stor_co: number;
  opbiz_rt: number | null;
  clsbiz_rt: number | null;
};

/** 그 상권 최신 분기의 업종 한 줄. 비율은 **서울시 공표값 그대로**(100 을 넘는 값도 있다). */
export type OpenCloseIndustry = {
  svc_induty_cd: string;
  svc_induty_cd_nm: string | null;
  similr_induty_stor_co: number;
  stor_co: number;
  frc_stor_co: number;
  opbiz_stor_co: number;
  clsbiz_stor_co: number;
  opbiz_rt: number | null;
  clsbiz_rt: number | null;
};

/** 상위 10 업종 밖의 합. 업종이 열 개 이하이면 서버가 null 을 준다. */
export type OpenCloseOther = {
  industry_count: number;
  similr_induty_stor_co: number;
  stor_co: number;
  frc_stor_co: number;
  opbiz_stor_co: number;
  clsbiz_stor_co: number;
  opbiz_rt: number | null;
  clsbiz_rt: number | null;
};

/** 함수 `list_district_openclose(p_pnu)` 한 줄. */
export type DistrictOpenClose = {
  status: OpenCloseStatus;
  /** 상권 줄(`ok`·`no_data`)에만 있다. 건물 단위 상태 줄에서는 null. */
  district_id: string | null;
  district_nm: string | null;
  district_type: string | null;
  /** 그 상권이 창 안에서 **실제로 가진** 최신 분기. 창의 최신과 다를 수 있다. `no_data` 면 null. */
  latest_quarter: string | null;
  /** 최신 → 옛. 창 안에서 그 상권에 빠진 분기는 **아예 없다**(채우지 않는다). */
  quarters: OpenCloseQuarter[] | null;
  industries: OpenCloseIndustry[] | null;
  other_industries: OpenCloseOther | null;
  /** 표 전체 기준 최근 분기 창(최신 → 옛). **모든 줄에 같은 값**이다. */
  window_quarters: string[];
};

/**
 * 함수 `list_district_openclose_all(p_pnu)` 한 줄(결정 0038 H · V6) — 위 `DistrictOpenClose` 와 같은 모양인데
 * 창(`window_quarters`)이 **표 전체 분기 전부**이고 그 개수 칸 하나가 더 붙는다.
 */
export type DistrictOpenCloseAll = DistrictOpenClose & {
  /** 표 전체 분기 수 = `window_quarters` 의 길이. **모든 줄에 같은 값**이다. 단추 「전부 보기 (N분기)」의 N. */
  total_quarters: number;
};

// ── 서울 상권 추정매출 · 상권 인구 (결정 0045 PR③) ──────────────────────
// ⛔ **공표값 그대로다.** 서울시 상권분석서비스가 분기마다 상권 단위로 공표한 값이다 — 이 건물의 값이 아니다.
// ⛔ 추정매출 `amt`·`co` 는 **분기(3개월) 합계**(원 · 건), 길단위인구 숫자는 **3개월간 인구수**(명)다 — 화면이 나누지 않는다.
// ⓘ 상태(`status`)·분기 꼴(다섯 자리 · Q 없음)은 개업·폐업 함수와 같다.

/** 추정매출 상권 합 한 분기 — 그 상권 업종 행 전부의 당월 매출 금액 합(`amt` · 원)·건수 합(`co` · 건) = 분기(3개월) 합계. */
export type DistrictSalesQuarter = { quarter: string; amt: number; co: number };

/**
 * 추정매출 업종 한 줄(그 상권 최신 분기). `top` 줄에만 주중·주말 금액이 온다(화면은 이번에 안 그린다).
 */
export type DistrictSalesIndustry = {
  /** 서울시 서비스 업종 코드(`CS100001` 꼴). */
  cd: string;
  nm: string | null;
  amt: number;
  co: number;
  mdwk_amt?: number | null;
  wkend_amt?: number | null;
};

/**
 * 함수 `list_district_sales(p_pnu)` 한 줄.
 * ⓘ 건물 단위 상태 줄(`no_coord`·`not_seoul`·`outside_seoul_district`)과 `no_data` 줄은 `latest_quarter`·`trend`·`top`·
 *   `rest_*`·`industries` 가 null 이다(`no_data` 는 `district_*` 만 있다). `ok` 줄만 숫자 칸이 다 찬다.
 */
export type DistrictSales = {
  status: OpenCloseStatus;
  district_id: string | null;
  district_nm: string | null;
  district_type: string | null;
  /** 그 상권이 창 안에서 **실제로 가진** 최신 분기. 창의 최신과 다를 수 있다. */
  latest_quarter: string | null;
  /** 표 전체 기준 최근 분기 창(최신 → 옛). **모든 줄에 같은 값**이다. */
  window_quarters: string[];
  /** 최신 → 옛. 창 안에서 그 상권에 빠진 분기는 **아예 없다**. */
  trend: DistrictSalesQuarter[] | null;
  /** 최신 분기 업종 상위 5(금액 큰 순). */
  top: DistrictSalesIndustry[] | null;
  /** 상위 5 밖 업종 수·금액 합·건수 합(0업종이면 0). */
  rest_cnt: number | null;
  rest_amt: number | null;
  rest_co: number | null;
  /** 최신 분기 업종 전부(같은 차례 · 상한 100). */
  industries: DistrictSalesIndustry[] | null;
};

/** 길단위인구 숫자 칸(3개월간 인구수 · 명). 연령 칸은 이번에 안 그린다. */
export type DistrictPopFlow = {
  tot: number;
  ml: number;
  fml: number;
  tmzon_00_06: number;
  tmzon_06_11: number;
  tmzon_11_14: number;
  tmzon_14_17: number;
  tmzon_17_21: number;
  tmzon_21_24: number;
  mon: number;
  tues: number;
  wed: number;
  thur: number;
  fri: number;
  sat: number;
  sun: number;
  [k: string]: number | null;
};

/** 상주인구 숫자 칸(명 · 가구). */
export type DistrictPopResident = {
  tot: number;
  ml: number;
  fml: number;
  tot_hshld?: number | null;
  apt_hshld?: number | null;
  non_apt_hshld?: number | null;
  [k: string]: number | null | undefined;
};

/** 직장인구 숫자 칸(명). */
export type DistrictPopWorker = {
  tot: number;
  ml: number;
  fml: number;
  [k: string]: number | null | undefined;
};

/**
 * 함수 `list_district_pop(p_pnu)` 한 줄.
 * ⓘ 건물 단위 상태 줄은 `district_*` 부터 전부 null. 상권 줄(`ok`)은 셋 중 그 상권에 자료가 없는 것만 그 칸(분기·값)이 null —
 *   셋 다 없으면 `no_data`. 상주·직장 값은 표지의 최신 분기 행에서만 온다 — 옛 분기에서 끊긴 상권이면 값이 null 이고
 *   `*_last_quarter` 만 온다.
 */
export type DistrictPop = {
  status: OpenCloseStatus;
  district_id: string | null;
  district_nm: string | null;
  district_type: string | null;
  /** 길단위인구 표 전체 최신 분기(모든 상권 줄에 같은 값). */
  flow_table_quarter: string | null;
  /** 그 상권 길단위인구의 가장 최근 분기. */
  flow_quarter: string | null;
  flow: DistrictPopFlow | null;
  /** 상주인구 값이 마지막으로 바뀐 분기(표 전체 하나 — 「YYYY년 기준」). 그 상권 값이 없으면 null. */
  resident_value_quarter: string | null;
  /** 그 상권이 가진 마지막 상주인구 분기. */
  resident_last_quarter: string | null;
  resident: DistrictPopResident | null;
  worker_value_quarter: string | null;
  worker_last_quarter: string | null;
  worker: DistrictPopWorker | null;
};

/**
 * 함수 `list_nearby_subway(p_pnu)` 의 줄 상태(결정 0045 PR⑥ · 위부터 배타). 빈 상태 넷(no_coord → not_seoul → no_data →
 * no_station)은 한 줄 · 역 묶음이 있으면 묶음마다 ok.
 */
export type NearbySubwayStatus = 'no_coord' | 'not_seoul' | 'no_data' | 'no_station' | 'ok';

/** 시간대 여섯 칸(4~7 · 7~10 · 10~14 · 14~17 · 17~21 · 21~다음 날 4시) — 칸마다 하루 평균 승차·하차(서버 값 그대로). */
export type NearbySubwayBins = Record<
  'h04_07' | 'h07_10' | 'h10_14' | 'h14_17' | 'h17_21' | 'h21_04',
  { on: number; off: number }
>;

/**
 * 함수 `list_nearby_subway(p_pnu)` 한 줄(결정 0045 PR⑥ · 마이그 2026-11-02a 의 반환 칸 그대로).
 * ⓘ 빈 상태 줄은 status 만 값(no_station 만 가장 가까운 역 셋 — 1.5km 안일 때만) · ok 줄인데 창 안 승하차가 없는 묶음
 *   (서울시 자료 밖 노선)은 `has_data` false · `on_daily`·`off_daily`·`bins` null.
 * ⛔ 역 승하차 수이지 이 건물의 값이 아니다.
 */
export type NearbySubway = {
  status: NearbySubwayStatus;
  group_id: number | null;
  station_nm: string | null;
  lines: string[] | null;
  lines_with_data: string[] | null;
  dist_m: number | null;
  has_data: boolean | null;
  /** 'YYYYMM' — 창(표 전체 최근 달 기준 12개월)의 첫 달·끝 달. */
  window_from: string | null;
  window_to: string | null;
  /** 창 안 그 묶음이 가진 달 수. */
  months_n: number | null;
  on_daily: number | null;
  off_daily: number | null;
  bins: NearbySubwayBins | null;
  nearest_nm: string | null;
  nearest_lines: string[] | null;
  nearest_dist_m: number | null;
};

/**
 * 함수 `get_district_census_pop(p_pnu)` 의 줄 상태(결정 0045 PR⑤). 건물 단위 셋(no_coord → not_daejeon →
 * outside_daejeon_district — 한 줄만)이거나, 상권마다 ok / no_data(결과표에 그 상권 줄 없음).
 */
export type DistrictCensusPopStatus = 'no_coord' | 'not_daejeon' | 'outside_daejeon_district' | 'ok' | 'no_data';

/**
 * 함수 `get_district_census_pop(p_pnu)` 한 줄(결정 0045 PR⑤ · 마이그 2026-11-01b 의 반환 칸 그대로).
 * ⓘ 건물 단위 상태 줄은 `district_*` 부터 숫자 칸이 전부 null · no_data 줄은 숫자 칸이 null(0 이 아니다) ·
 *   `ok` 가 아니면 숫자 칸은 null. 표지 칸 셋(`received_on`·`base_year`·`bnd_base_date`)은 모든 줄에 같다.
 * ⛔ 상권 안 합계(어림)이지 이 건물의 값이 아니다 · 사업체 수(est)는 안 온다.
 */
export type DistrictCensusPop = {
  status: DistrictCensusPopStatus;
  district_id: string | null;
  district_nm: string | null;
  district_type: string | null;
  area_m2: number | null;
  /** 상권과 조금이라도 겹친 집계구 수. */
  n_overlap: number | null;
  /** 상권 안에 통째로 든 집계구 수. */
  n_full: number | null;
  /** 상권 넓이 가운데 집계구가 덮은 비율(%) — 서버 값 그대로. */
  cover_pct: number | null;
  pop: number | null;
  pop_lo: number | null;
  pop_hi: number | null;
  hh: number | null;
  hh_lo: number | null;
  hh_hi: number | null;
  emp: number | null;
  emp_lo: number | null;
  emp_hi: number | null;
  /** 사람이 받은 날 'YYYY-MM-DD'. */
  received_on: string | null;
  /** 통계 연도(네 자리). */
  base_year: number | null;
  /** 집계구 경계 기준일 'YYYY-MM-DD'. */
  bnd_base_date: string | null;
};

/** 대전 동네 폐업 한 분기(결정 0044) — 그 동의 그 분기 폐업 합. 폐업이 없던 분기도 0 으로 온다. */
export type DaejeonClosureQuarter = { quarter: string; clsbiz_co: number };

/** 대전 동네 폐업 업종 한 줄 — 최근 4분기 합(1 이상 · 많은 순). 업종 이름은 표준산업분류 소분류 그대로. */
export type DaejeonClosureIndustry = { induty_nm: string; clsbiz_co: number };

/**
 * 함수 `get_daejeon_dong_closure(p_pnu)` 한 줄(결정 0044) — 그 건물이 선 행정동의 대전시 공표 폐업 건수.
 * ⓘ 화면이 받는 것은 `ok`·`no_dong` 둘(대전 필지에만 부른다) — `ok` 가 아니면 숫자 칸은 null.
 */
export type DaejeonDongClosure = {
  status: 'ok' | 'no_dong';
  dong_nm: string | null;
  /** 사람이 대전시 사이트에서 받은 날 'YYYY-MM-DD'. */
  received_on: string | null;
  /** 창 전부(옛 → 새 · 최근 8분기까지). */
  quarters: DaejeonClosureQuarter[] | null;
  /** 큰 숫자·업종 표가 더한 분기(창의 끝 · 최근 4분기까지 · 옛 → 새). */
  sum_quarters: string[] | null;
  clsbiz_sum: number | null;
  industries: DaejeonClosureIndustry[] | null;
};

/**
 * 함수 `get_parcel_land_price(p_pnu)` 한 줄 — 이 땅의 개별공시지가(결정 0036 결정 7).
 * ⛔ 공시가격이지 시세가 아니다 · 땅값만이다(건물 값이 아니다). 값이 없으면 서버가 0줄을 준다.
 */
export type ParcelLandPrice = {
  /** 원/㎡(정수). 0 도 값이다. */
  land_price: number;
  /** 공시 기준연도. */
  land_price_year: number;
};

/**
 * 함수 `list_floor_industry(p_pnu)` 한 줄 — 이 땅의 점포를 (층, 소진공 대분류)로 센 수(결정 0038 D · V4).
 * ⓘ 층 목록 줄의 「점포 N」(`v_floor_stack.store_cnt`)과 같은 행 집합(같은 땅 · 같은 보여 주는 분기 · 같은 층 번호)이라
 *   층 목록에 있는 층이면 그 층 줄들의 합이 그 층의 store_cnt 다. 점포는 땅 단위 — 같은 땅 여러 동이면 동마다 같은 답(D등급).
 */
export type FloorIndustryRow = {
  /** 지상 n=n / 지하 n=-n / 옥탑=99. **null = 층 모름 묶음(na)** — 원본에 층이 없거나 읽을 수 없거나 숫자 없는 '지'. */
  floor_no: number | null;
  /** 소진공 대분류 코드(I2 음식 · G2 소매 · M1 과학·기술 · P1 교육 · L1 부동산 …). 비어 있으면 null. */
  cat_l_cd: string | null;
  cat_l_nm: string | null;
  /** 그 (층, 대분류)의 점포 수 — 1 이상(0 인 줄은 서버가 안 준다). */
  store_cnt: number;
};

// ── 이 자리 가게 이력 (결정 0045 PR④) ──────────────────────────────────────

/**
 * 함수 `get_store_history(p_pnu, p_limit, p_offset)` 한 줄 — 칸 이름은 마이그 2026-11-01a 함수 반환 **글자 그대로**.
 * ⛔ **그 땅(필지)의 점포 줄**이지 건물 값이 아니다 · D등급(우리가 이어 붙인 사슬) · `seen_cnt` 는 영업 기간이 아니다.
 * ⓘ `status` 'no_data' 줄(그 땅에 줄이 없음 — 한 줄뿐)은 가게 칸 일곱(`floor_no`~`truncated`)이 전부 null 이고
 *   `total_cnt`·`current_cnt` 가 0 이다. 'ok' 줄은 `floor_no`(층 모름이면 null) 말고는 null 이 없다.
 * ⓘ `total_cnt`·`current_cnt`·`history_first_ym`·`history_last_ym` 은 모든 줄에 같은 값(그 땅 전체 · 표지).
 *   분기 꼴은 'YYYYMM'(분기말 달 — 201712 = 2017년 4분기).
 */
export type StoreHistoryRow = {
  status: 'ok' | 'no_data';
  /** 마지막 분기의 층 — 지하 음수 · 옥탑 99 · 모름 null(0 은 오지 않는다). */
  floor_no: number | null;
  /** 마지막 분기의 상호(원문). no_data 면 null. */
  biz_name: string | null;
  first_ym: string | null;
  last_ym: string | null;
  /** 자료에 보인 분기 수(1 이상). no_data 면 null. */
  seen_cnt: number | null;
  is_current: boolean | null;
  /** 처음 보인 분기가 결과표의 첫 분기인가 — 그 전은 읽지 않았다(「N분기 이상」). */
  truncated: boolean | null;
  /** 그 땅 줄 전체 수(넘기기와 무관). */
  total_cnt: number;
  /** 그 땅에서 지금 보이는 줄 수. */
  current_cnt: number;
  /** 결과표의 첫 분기(표지 first_ym). */
  history_first_ym: string;
  /** 결과표의 마지막 분기(표지 last_ym). */
  history_last_ym: string;
};
