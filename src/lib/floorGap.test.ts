import { describe, it, expect } from 'vitest';
import type { BasePrice, FloorRow, RentStat, SigunguTxStat } from '../types';
import {
  FLOOR_GAP_FOOT,
  FLOOR_GAP_SUMMARY,
  GAP_NONE,
  baseHeadNote,
  baseSub,
  floorGapHeads,
  floorGapRows,
  floorGapShowable,
  pickRentRow,
  rentKeysOf,
} from './floorGap';
import { txBandOf } from './txViz';

/**
 * 「층별 공표값 나란히」 짝짓기(결정 0036 결정 15 · 물결 1-C2 · 결정 0041).
 *
 * 지키는 것: ① 세 자료를 **원래 값 그대로** 나른다(나누기·비율 0 — 값 글자를 정확히 단언하므로
 * 나누기가 하나라도 끼면 여기서 빨강) ② 층 → 층대·층 구간 열쇠 ③ 빠진 자료는 그 칸만 '–'.
 */

function floor(floorNo: number, over: Partial<FloorRow> = {}): FloorRow {
  return {
    bld_id: '1168010100100010000_1',
    pnu: '1168010100100010000',
    floor_no: floorNo,
    floor_label: null,
    floor_area_m2: 300,
    floor_area_gross_m2: 340,
    segment_cnt: 1,
    main_use: '소매점',
    uses: [],
    bld_nm: '테스트빌딩',
    approve_date: '2003-05-14',
    is_jiphap: true,
    road_addr: '서울 강남구 테헤란로 1',
    road_contact: null,
    bld_cnt_in_pnu: 1,
    store_cnt: 2,
    stores: [],
    total_area_m2: 1234.5,
    far: 350.5,
    bcr: 59.9,
    parking_cnt: 12,
    ...over,
  };
}

function base(floorNo: number, won: number, ho = 12): BasePrice {
  return { floor_no: floorNo, median_price_per_m2: won, ho_cnt: ho, notice_date: '2026-01-01' };
}

function tx(band: string, n: number, median: number | null = 3_800_000): SigunguTxStat {
  return {
    floor_band: band,
    n,
    median_unit_price: median,
    p25_unit_price: null,
    p75_unit_price: null,
    window_from: '202410',
    sigungu_nm: '강남구',
  };
}

function rent(over: Partial<RentStat> = {}): RentStat {
  return {
    district_nm: '역삼역',
    rone_region_nm: '서울>강남>테헤란로',
    bld_type: '집합상가',
    quarter: '2026Q2',
    vacancy_rate: 3.5,
    rent_per_m2: 74.6,
    yield_rate: 0.82,
    floor_rent: { '11+': 30.1, '6-10': 33.2, '5': 40, '2': 50.5, '1': 74.6, '-1': 28 },
    ...over,
  } as RentStat;
}

const FLOORS = [floor(99), floor(12), floor(7), floor(2), floor(1), floor(-1), floor(-2)];
const TX = [tx('지하', 0, null), tx('1층', 213), tx('2층', 4), tx('3층이상', 57, 2_100_000), tx('층미상', 9)];

describe('txBandOf · rentKeysOf — 층을 각 자료의 묶음으로', () => {
  it('구 실거래 층대 — 옥탑(99)은 3층이상(Stage A 정의) · 지하는 지하', () => {
    expect([-2, -1, 1, 2, 3, 12, 99].map(txBandOf)).toEqual([
      '지하', '지하', '1층', '2층', '3층이상', '3층이상', '3층이상',
    ]);
  });

  it('부동산원 열쇠 — 6~10층은 6-10(없으면 6+) · 11층 이상은 11+(없으면 6+) · 옥탑·지하 2층 이하는 없음', () => {
    expect(rentKeysOf(-1)).toEqual(['-1']);
    expect(rentKeysOf(-2)).toEqual([]);
    expect(rentKeysOf(99)).toEqual([]);
    expect(rentKeysOf(3)).toEqual(['3']);
    expect(rentKeysOf(8)).toEqual(['6-10', '6+']);
    expect(rentKeysOf(15)).toEqual(['11+', '6+']);
  });
});

describe('floorGapRows — 층마다 세 칸', () => {
  it('층 목록 차례 그대로 · 세 값은 공표값 그대로(나누기 0)', () => {
    const rows = floorGapRows(
      FLOORS,
      [base(2, 3_812_000, 7), base(1, 5_000_000), base(-1, 1_200_000, 3)],
      TX,
      [rent()],
    );
    expect(rows.map((r) => r.label)).toEqual(['옥탑', '12층', '7층', '2층', '1층', '지하 1층', '지하 2층']);

    const one = rows.find((r) => r.floorNo === 1)!;
    // 기준시가 작은 글 = 「호 N개 가운데값 · 고시일」(결정 0041 ㉤ — 내린 밴드 카드에서 옮겨 온 글).
    expect(one.base).toEqual({ value: '500만', sub: '호 12개 가운데값 · 2026년 1월 1일 고시' });
    expect(one.tx).toEqual({ value: '㎡당 380만', sub: '1층 · 213건' });
    expect(one.rent).toEqual({ value: '74.6', sub: '상권 평균 · 1층' });

    // 2층 — 구 실거래 표본 4건이라 값 대신 표본 부족(기존 실거래 카드와 같은 상수 5).
    const two = rows.find((r) => r.floorNo === 2)!;
    expect(two.base.value).toBe('381만');
    expect(two.tx).toEqual({ value: '표본 부족 (4건)', sub: null });
    expect(two.rent).toEqual({ value: '50.5', sub: '상권 평균 · 2층' });

    // 7층 — 6-10 열쇠 · 12층 — 11+ 열쇠 · 둘 다 3층이상 층대.
    expect(rows.find((r) => r.floorNo === 7)!.rent).toEqual({ value: '33.2', sub: '상권 평균 · 6~10층' });
    expect(rows.find((r) => r.floorNo === 12)!.rent).toEqual({ value: '30.1', sub: '상권 평균 · 11층 이상' });
    expect(rows.find((r) => r.floorNo === 12)!.tx.value).toBe('㎡당 210만');

    // 옥탑 — 실거래는 3층이상 층대 · 부동산원은 구간이 없어 '–'.
    const roof = rows.find((r) => r.floorNo === 99)!;
    expect(roof.tx.value).toBe('㎡당 210만');
    expect(roof.rent.value).toBe(GAP_NONE);

    // 지하 2층 — 부동산원 구간 없음 · 기준시가 없음 · 실거래 지하 0건 → 표본 부족.
    const b2 = rows.find((r) => r.floorNo === -2)!;
    expect(b2.base.value).toBe(GAP_NONE);
    expect(b2.rent.value).toBe(GAP_NONE);
    expect(b2.tx.value).toBe('표본 부족 (0건)');
  });

  it('★ 지하는 구 표본이 5건을 넘어도 가운데값을 적지 않는다(결정 0051 — 건물 몇 곳의 거래뿐)', () => {
    const rows = floorGapRows([floor(1), floor(-1)], null, [tx('지하', 10, 11_000_000), tx('1층', 10, 11_000_000)], null);
    expect(rows.map((r) => r.tx.value)).toEqual(['㎡당 1,100만', '가운데값 없음']);
    expect(rows[1].tx.sub).toBe('지하 · 10건');
    // 문턱 — 5건이면 「가운데값 없음」, 4건은 그대로 「표본 부족」.
    const under = (n: number) => floorGapRows([floor(-1)], null, [tx('지하', n, 11_000_000)], null)[0].tx;
    expect(under(5)).toEqual({ value: '가운데값 없음', sub: '지하 · 5건' });
    expect(under(4)).toEqual({ value: '표본 부족 (4건)', sub: null });
  });

  it('6-10 열쇠가 없는 상가 조사면 6+ 로', () => {
    const rows = floorGapRows([floor(8), floor(15)], null, null, [rent({ floor_rent: { '6+': 41, '1': 70 } })]);
    expect(rows.map((r) => r.rent)).toEqual([
      { value: '41', sub: '상권 평균 · 6층 이상' },
      { value: '41', sub: '상권 평균 · 6층 이상' },
    ]);
  });

  it('자료가 null(못 받음)이면 그 칸만 전부 –', () => {
    const rows = floorGapRows([floor(1)], null, null, null);
    expect(rows[0].base.value).toBe(GAP_NONE);
    expect(rows[0].tx.value).toBe(GAP_NONE);
    expect(rows[0].rent.value).toBe(GAP_NONE);
  });

  it('부동산원은 임대 카드의 기본 종류 · 서버 차례 첫 조사구역 하나만 쓴다(종류를 섞지 않는다)', () => {
    const rows = [
      rent({ bld_type: '오피스', rone_region_nm: '오피스구역', floor_rent: { '1': 99 } }),
      rent({ rone_region_nm: '첫 집합구역', floor_rent: { '1': 70 } }),
      rent({ rone_region_nm: '둘째 집합구역', floor_rent: { '1': 80 } }),
    ];
    expect(pickRentRow(rows)?.rone_region_nm).toBe('첫 집합구역');
    expect(floorGapRows([floor(1)], null, null, rows)[0].rent.value).toBe('70');
  });
});

describe('floorGapHeads — 칸 머리(서버 값으로만)', () => {
  it('구 이름 · 창 시작 달 · 조사구역 · 종류 · 분기', () => {
    const h = floorGapHeads(TX, [rent()], false);
    expect(h.base).toBe('국세청 기준시가 · 원/㎡ · 이 건물');
    expect(h.tx).toBe('구 상가 실거래 단가 · 강남구 · 2024년 10월부터');
    expect(h.rent).toBe(
      '부동산원 임대료(월) · 천원/㎡ · 서울>강남>테헤란로 집합상가 평균 — 이 건물 값 아님 (2026년 2분기 조사)',
    );
  });

  it('조사 대상 아님·좌표 없음이면 임대 카드와 같은 글', () => {
    expect(floorGapHeads(null, [], false).rent).toBe('부동산원 임대료(월) · 천원/㎡ · 부동산원 조사 대상 상권이 아닙니다');
    expect(floorGapHeads(null, [], true).rent).toBe(
      '부동산원 임대료(월) · 천원/㎡ · 위치 정보가 없어 속한 상권을 찾지 못했습니다',
    );
  });
});

/**
 * ⛔ 비율 금지 가드(결정 15 · 0031) — 탐지는 이 작은 함수 하나로, 가드 본체와 양성 대조가 같은 함수를 지난다.
 * 잡는 꼴: `%`·`％`·'퍼센트' · 숫자 뒤 '배'(「1.8배」「2 배」).
 * 못 보는 것: 나누기 기호(`÷`·`/`)로 적은 식 · 숫자 없이 글자로 쓴 비교('절반'·'반값'·'두 배') — 값 글자를
 * 정확히 단언하는 시험(위 floorGapRows)이 나누기가 끼면 값이 바뀌어 대신 잡는다.
 */
function hasRatio(text: string): boolean {
  return /[%％]|퍼센트|\d\s*배/.test(text);
}

describe('⛔ 비율 표기 0 — %·배 가 안 나온다', () => {
  it('양성 대조 — 탐지 함수가 흔한 꼴과 변형 꼴을 실제로 잡는다', () => {
    expect(hasRatio('2층은 1층의 68%')).toBe(true);
    expect(hasRatio('2층은 1층의 68％')).toBe(true);
    expect(hasRatio('68 퍼센트')).toBe(true);
    expect(hasRatio('1층은 2층의 1.8배')).toBe(true);
    expect(hasRatio('2 배')).toBe(true);
    // 반대 짝 — 정상 글은 안 걸린다('배지'·'B등급' 같은 낱말 포함).
    expect(hasRatio('㎡당 380만 (1층 · 213건) · A등급 배지')).toBe(false);
  });

  it('요약·발·머리·칸 글 어디에도 % 가 없다', () => {
    const rows = floorGapRows(FLOORS, [base(1, 5_000_000)], TX, [rent()]);
    const h = floorGapHeads(TX, [rent()], false);
    const all = [
      FLOOR_GAP_SUMMARY,
      FLOOR_GAP_FOOT,
      h.base,
      h.tx,
      h.rent,
      ...rows.flatMap((r) => [r.base, r.tx, r.rent].flatMap((c) => [c.value, c.sub ?? ''])),
    ].join('\n');
    expect(hasRatio(all)).toBe(false);
  });

  it('접힌 요약에는 값(숫자)이 없다', () => {
    expect(/[0-9]/.test(FLOOR_GAP_SUMMARY)).toBe(false);
  });
});

describe('경계 — 부동산원 열쇠 6·10·11층 · 표본 n=5(=TX_MIN_SAMPLE)', () => {
  const FR = { '11+': 30.1, '6-10': 33.2, '6+': 41, '5': 40 };
  it('6층·10층은 6-10 · 11층은 11+ (5층은 5)', () => {
    const rows = floorGapRows([floor(11), floor(10), floor(6), floor(5)], null, null, [rent({ floor_rent: FR })]);
    expect(rows.map((r) => [r.floorNo, r.rent.sub])).toEqual([
      [11, '상권 평균 · 11층 이상'],
      [10, '상권 평균 · 6~10층'],
      [6, '상권 평균 · 6~10층'],
      [5, '상권 평균 · 5층'],
    ]);
  });

  it('표본 5건이면 값을 적고 4건이면 표본 부족', () => {
    const five = floorGapRows([floor(1)], null, [tx('1층', 5, 1_000_000)], null)[0].tx;
    const four = floorGapRows([floor(1)], null, [tx('1층', 4, 1_000_000)], null)[0].tx;
    expect(five).toEqual({ value: '㎡당 100만', sub: '1층 · 5건' });
    expect(four).toEqual({ value: '표본 부족 (4건)', sub: null });
  });
});

describe('floorGapShowable — 값 든 칸이 하나라도 있으면 선다 (결정 0041 E2)', () => {
  it('★ 기준시가만 있는 건물도 선다 · 구 실거래만 · 부동산원만 있어도 선다', () => {
    expect(floorGapShowable(floorGapRows([floor(1)], [base(1, 5_000_000)], null, null))).toBe(true);
    expect(floorGapShowable(floorGapRows([floor(1)], null, TX, null))).toBe(true);
    expect(floorGapShowable(floorGapRows([floor(1)], null, null, [rent()]))).toBe(true);
    // 표본 부족(값 아님)이 섞여도 기준시가 한 칸이면 선다.
    expect(floorGapShowable(floorGapRows([floor(2)], [base(2, 5_000_000)], TX, null))).toBe(true);
  });

  it('★ 셋 다 비면 숨김 — null · 빈 배열 · 모든 층 – · 표본 부족뿐', () => {
    expect(floorGapShowable(floorGapRows([floor(1)], null, null, null))).toBe(false);
    expect(floorGapShowable(floorGapRows([floor(1)], [], [], []))).toBe(false); // 빈 배열 = null 처럼
    // 옥탑만 있는 건물 — 부동산원은 구간이 없어 전부 '–'.
    expect(floorGapShowable(floorGapRows([floor(99)], null, null, [rent()]))).toBe(false);
    // 표본 부족뿐인 실거래는 값이 아니다.
    expect(floorGapShowable(floorGapRows([floor(2)], null, TX, null))).toBe(false);
    // 「가운데값 없음」뿐이어도 마찬가지다(작은 글에 건수가 있어도).
    expect(floorGapShowable(floorGapRows([floor(-1)], null, [tx('지하', 10, 11_000_000)], null))).toBe(false);
  });
});

describe('baseHeadNote — 기준시가 빈 칸의 이유 한 줄 (👤 2026-10-18 ②)', () => {
  it('★ 빈 배열 = 상가 기준시가 없음 · 실패 = 불러오지 못함 · 둘을 섞지 않는다', () => {
    // 오피스텔만 고시된 건물도 빈 배열이다(서버가 상가만 준다) — 「고시 대상 아님」이라 하면 틀린다(보완 2차 C1).
    expect(baseHeadNote([], false)).toBe('이 건물에는 국세청이 고시한 상가 기준시가가 없습니다(오피스텔 호실은 주거 가격이라 싣지 않습니다)');
    expect(baseHeadNote([], false)).not.toContain('고시 대상');
    expect(baseHeadNote(null, true)).toBe('기준시가를 불러오지 못했습니다');
    // 실패가 이긴다(실패면 빈 답 여부와 무관하게 「모른다」).
    expect(baseHeadNote([], true)).toBe('기준시가를 불러오지 못했습니다');
    expect(baseHeadNote([], false)).not.toBe(baseHeadNote(null, true));
  });

  it('아직 안 옴(null · 실패 아님)·값이 있으면 줄이 없다', () => {
    expect(baseHeadNote(null, false)).toBeNull();
    expect(baseHeadNote([base(1, 5_000_000)], false)).toBeNull();
  });
});

describe('baseSub — 기준시가 칸 작은 글 (결정 0041 ㉤)', () => {
  it('고시일이 있으면 「호 N개 가운데값 · YYYY년 M월 D일 고시」 · 못 읽으면 서버 글자 그대로 · 없으면 호 수만', () => {
    expect(baseSub(base(1, 5_000_000, 1))).toBe('호 1개 가운데값 · 2026년 1월 1일 고시');
    expect(baseSub({ ...base(1, 5_000_000, 3), notice_date: '2026.1.1' })).toBe('호 3개 가운데값 · 2026.1.1 고시');
    expect(baseSub({ ...base(1, 5_000_000, 1_234), notice_date: '' })).toBe('호 1,234개 가운데값');
  });
});
