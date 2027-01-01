import { describe, expect, it } from 'vitest';
import type { ParcelTransaction } from '../types';
import { dealSinceYear, dealTotal, foundYears, isLater, parseFoundTxs, recentDeals } from './foundTx';

/** 맞춰 찾은 거래의 읽기와 셈. 값은 지어낸 것이고 모양은 창고 함수와의 약속 그대로다. 그리기는 `TxCards.test.tsx`. */
const RAW = {
  last_ym: '202612',
  whole: [
    { ym: '202311', day: 12, area: 200, land: 150, price: 4_013_000_000 },
    { ym: '201404', day: null, area: 180, land: null, price: 2_017_000_000 },
  ],
  unit: [
    { ym: '202312', day: 3, area: 50, price: 251_500_000 },
    { ym: '200908', day: null, area: 20, price: 80_370_000 },
  ],
};
const found = parseFoundTxs(RAW)!;
const tx = (ym: string, day: number | null = 1): ParcelTransaction => ({
  floor_no: 1,
  contract_ym: ym,
  contract_day: day,
  bld_area_m2: 10,
  price_won: 1,
  unit_price: 1,
  tx_type: '집합',
});
/** 넓이가 모두 1,013㎡ 인 칸 — `man` = 1㎡ 값(만 원). */
const units = (rows: Array<[string, number]>) =>
  parseFoundTxs({ last_ym: '202612', whole: [], unit: rows.map(([ym, man]) => ({ ym, day: 1, area: 1_013, price: man * 10_000 * 1_013 })) })!.unit;

describe('parseFoundTxs', () => {
  it('★ 칸 = 층은 없고 1㎡ 값은 값 ÷ 넓이 · 통째 = 땅과 건물 넓이 · 날과 땅은 비어 올 수 있다', () => {
    expect(found.last_ym).toBe('202612');
    expect(found.whole).toEqual([
      { contract_ym: '202311', contract_day: 12, bld_area_m2: 200, land_area_m2: 150, price_won: 4_013_000_000 },
      { contract_ym: '201404', contract_day: null, bld_area_m2: 180, land_area_m2: null, price_won: 2_017_000_000 },
    ]);
    expect(found.unit[0]).toEqual({
      floor_no: null,
      contract_ym: '202312',
      contract_day: 3,
      bld_area_m2: 50,
      price_won: 251_500_000,
      unit_price: 5_030_000,
      tx_type: '집합',
      is_share: false,
    });
  });

  it('★ 적재 전(last_ym 이 null) · 모양이 다른 답 · 이상한 줄이 하나라도 있으면 null(반만 싣지 않는다)', () => {
    for (const bad of [
      null,
      [],
      'x',
      { ...RAW, last_ym: null },
      { ...RAW, whole: null },
      { last_ym: '202612', whole: [] },
      { ...RAW, unit: [{ ym: '2023-12', day: 1, area: 1, price: 1 }] },
      { ...RAW, unit: [{ ym: '202313', day: 1, area: 1, price: 1 }] },
      { ...RAW, whole: [{ ym: '202311', day: 1, area: 1, land: 1, price: 0 }] },
      { ...RAW, whole: [null] },
    ]) {
      expect(parseFoundTxs(bad), JSON.stringify(bad)).toBeNull();
    }
    // 양성 대조 — 거래가 없는 땅은 null 이 아니라 빈 목록 둘이다.
    expect(parseFoundTxs({ last_ym: '202612', whole: [], unit: [] })).toEqual({ last_ym: '202612', whole: [], unit: [] });
  });

  it('★ 2024년부터의 칸은 버린다(다른 함수가 주는 거래라 두 번 세게 된다) · 통째는 2024년 뒤도 둔다', () => {
    const f = parseFoundTxs({
      last_ym: '202612',
      whole: [{ ym: '202503', day: 1, area: 1, land: 1, price: 1 }],
      unit: [{ ym: '202401', day: 1, area: 1, price: 1 }, { ym: '202312', day: 1, area: 1, price: 1 }],
    })!;
    expect(f.unit.map((t) => t.contract_ym)).toEqual(['202312']);
    expect(f.whole).toHaveLength(1);
  });
});

describe('세 목록을 함께 세기', () => {
  it('건수 · 가장 옛 해 · 가장 최근 것', () => {
    const txs = [tx('202605'), tx('202402')];
    expect(dealTotal(txs, found)).toBe(6);
    expect(dealTotal(txs, null)).toBe(2);
    expect(dealSinceYear(txs, found)).toBe('2009');
    expect(dealSinceYear(txs, null)).toBe('2024');
    expect(dealSinceYear([], null)).toBeNull();
    expect(recentDeals(txs, found, 3).map((d) => [d.kind, d.t.contract_ym])).toEqual([['tx', '202605'], ['tx', '202402'], ['unit', '202312']]);
    expect(recentDeals([], found, 9).map((d) => d.kind)).toEqual(['unit', 'whole', 'whole', 'unit']);
    expect(recentDeals([], null, 1)).toEqual([]);
  });

  it('isLater — 같은 달인데 날을 모르면 뒤라고 하지 않는다', () => {
    expect(isLater(tx('202311'), tx('202310'))).toBe(true);
    expect(isLater(tx('202310'), tx('202311'))).toBe(false);
    expect(isLater(tx('202311', 5), tx('202311', 4))).toBe(true);
    expect(isLater(tx('202311', 5), tx('202311', 5))).toBe(false);
    expect(isLater(tx('202311', 5), tx('202311', null))).toBe(false);
    expect(isLater(tx('202311', null), tx('202311', 1))).toBe(false);
  });
});

describe('foundYears — 해마다 한 줄', () => {
  it('★ 눈금은 모든 해가 같고, 가로 1% 안의 거래는 점 하나로 모여 진해진다', () => {
    // 끝 눈금 2,500만(500만 × 5칸) → 1,000만 = 40% · 1,010만 = 40.4% 라 같은 점.
    const { axis, years } = foundYears(units([['202312', 1000], ['202311', 1010], ['202310', 2000], ['202001', 2400]]));
    expect(axis).toMatchObject({ max: 25_000_000, parts: 5 });
    expect(axis!.labels.filter((l) => !l.minor).map((l) => l.won)).toEqual([0, 10_000_000, 20_000_000]);
    expect(years.map((y) => [y.year, y.txs.length, y.range])).toEqual([['2023', 3, '1,000~2,000만'], ['2020', 1, '2,400만']]);
    // 겹친 둘 = 1 − 0.62² = 0.6156.
    expect(years[0].dots).toEqual([{ x: 40, o: 0.62 }, { x: 80, o: 0.38 }]);
    expect(years[1].dots).toEqual([{ x: 96, o: 0.38 }]);
  });

  it('★ 3천 건이 한 해에 몰려도 점은 101개를 안 넘고 건수는 그대로다', () => {
    const { years } = foundYears(units(Array.from({ length: 3000 }, (_, i) => ['201705', 100 + (i % 2300)] as [string, number])));
    expect(years).toHaveLength(1);
    expect(years[0].txs).toHaveLength(3000);
    expect(years[0].dots.length).toBeGreaterThan(50);
    expect(years[0].dots.length).toBeLessThanOrEqual(101);
  });
});
