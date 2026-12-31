import { describe, it, expect } from 'vitest';
import type { ParcelTransaction, SigunguBasementTx, SigunguTxStat } from '../types';
import {
  TX_DENSE_ROWS,
  TX_DOT_LAYERS,
  basementView,
  dealAreaText,
  dealFloorText,
  dealPlot,
  groupByYear,
  packDots,
  splitShares,
  txAxis,
  txBandAxis,
  txBandMark,
  txLabelWidth,
  txNoValueText,
  txStatShowsValue,
} from './txViz';
import { TX_MIN_SAMPLE } from './appConstants';

/**
 * 실거래 카드 그림(결정 0051) — 그림이 깨져도 글자 시험은 초록이다. 값 → 자리·겹·높이를 숫자로 못 박는다.
 */

function stat(over: Partial<SigunguTxStat> = {}): SigunguTxStat {
  return {
    floor_band: '1층',
    n: 213,
    median_unit_price: 22_500_000,
    p25_unit_price: 13_800_000,
    p75_unit_price: 37_300_000,
    window_from: '202408',
    sigungu_nm: '강남구',
    ...over,
  };
}

function tx(over: Partial<ParcelTransaction> = {}): ParcelTransaction {
  return {
    floor_no: 1,
    contract_ym: '202605',
    contract_day: 12,
    bld_area_m2: 84.3,
    price_won: 320_000_000,
    unit_price: 3_800_000,
    tx_type: '집합',
    ...over,
  };
}

/** 구 단가 칸의 축 끝. */
const txBandAxisMaxWon = (...a: Parameters<typeof txBandAxis>) => txBandAxis(...a)?.max ?? null;

describe('txBandAxis — 구 단가 칸의 축 끝', () => {
  it('값을 내는 줄의 p75·가운데값 최댓값을 만원 단위로 올린다', () => {
    // p75 3,730만 → 4,000만(1,000만 × 4칸).
    expect(txBandAxisMaxWon([stat()])).toBe(40_000_000);
    const low = { median_unit_price: 10_000_000, p25_unit_price: 5_000_000 };
    expect(
      txBandAxisMaxWon([stat({ ...low, p75_unit_price: 19_046_000 }), stat({ ...low, n: 9, p75_unit_price: 12_000_000 })]),
    ).toBe(20_000_000);
  });

  it('표본 부족(5건 미만) 줄은 축에 안 넣는다 · 값을 내는 줄이 없으면 null', () => {
    const low = { median_unit_price: 10_000_000, p25_unit_price: 5_000_000 };
    expect(
      txBandAxisMaxWon([stat({ ...low, p75_unit_price: 19_000_000 }), stat({ ...low, n: 4, p75_unit_price: 90_000_000 })]),
    ).toBe(20_000_000);
    expect(txBandAxisMaxWon([stat({ n: 4 }), stat({ n: 0, median_unit_price: null })])).toBeNull();
    expect(txBandAxisMaxWon([])).toBeNull();
  });

  it('p75 가 없으면 가운데값으로 올린다', () => {
    expect(txBandAxisMaxWon([stat({ median_unit_price: 7_000_000, p75_unit_price: null })])).toBe(7_500_000);
  });
});

describe('txBandMark — 층대 줄 하나의 띠', () => {
  it('p25~p75 띠 + 가운데값 눈금 — 같은 축 위 %', () => {
    const m = txBandMark(stat(), 50_000_000);
    expect(m.kind).toBe('band');
    if (m.kind !== 'band') return;
    expect(m.left).toBeCloseTo(27.6, 9);
    expect(m.width).toBeCloseTo(47.0, 9);
    expect(m.x).toBeCloseTo(45.0, 9);
  });

  it('문턱 = 표본 5건 — 4건은 "–"(0 으로 안 그린다) · 5건은 띠', () => {
    expect(TX_MIN_SAMPLE).toBe(5);
    expect(txBandMark(stat({ n: 4 }), 50_000_000)).toEqual({ kind: 'none' });
    expect(txBandMark(stat({ n: 5 }), 50_000_000).kind).toBe('band');
    expect(txBandMark(stat({ n: 0, median_unit_price: null, p25_unit_price: null, p75_unit_price: null }), 50_000_000)).toEqual({
      kind: 'none',
    });
  });

  it('가운데값이 없거나 축이 없으면 "–"', () => {
    expect(txBandMark(stat({ median_unit_price: null }), 50_000_000)).toEqual({ kind: 'none' });
    expect(txBandMark(stat(), null)).toEqual({ kind: 'none' });
  });

  it('사분위가 없거나 폭 0·뒤집힘이면 띠 없이 눈금만', () => {
    expect(txBandMark(stat({ p25_unit_price: null }), 50_000_000)).toEqual({ kind: 'tick', x: 45 });
    expect(txBandMark(stat({ p25_unit_price: 22_500_000, p75_unit_price: 22_500_000 }), 50_000_000)).toEqual({
      kind: 'tick',
      x: 45,
    });
    expect(txBandMark(stat({ p25_unit_price: 40_000_000, p75_unit_price: 10_000_000 }), 50_000_000)).toEqual({
      kind: 'tick',
      x: 45,
    });
  });
});

describe('txStatShowsValue — 층대가 값을 내나(구 단가 칸 · 층별 공표값 · 역할 요약이 함께 쓴다)', () => {
  it('표본 5건 이상 + 가운데값 · 4건이거나 값이 없으면 아니다', () => {
    expect(txStatShowsValue(stat({ n: 5 }))).toBe(true);
    expect(txStatShowsValue(stat({ n: 4 }))).toBe(false);
    expect(txStatShowsValue(stat({ median_unit_price: null }))).toBe(false);
  });

  it('값을 안 내는 까닭 글 — 5건부터 「가운데값 없음」 · 4건까지 「표본 부족」', () => {
    expect(txNoValueText(stat({ floor_band: '지하', n: 5 }))).toBe('가운데값 없음');
    expect(txNoValueText(stat({ floor_band: '지하', n: 4 }))).toBe('표본 부족');
  });

  it('★ 지하는 표본이 몇이든 값을 안 낸다(결정 42) — 띠도 축도', () => {
    const under = stat({ floor_band: '지하', n: 500, p75_unit_price: 990_000_000 });
    expect(txStatShowsValue(under)).toBe(false);
    expect(txBandMark(under, 50_000_000)).toEqual({ kind: 'none' });
    expect(txBandAxisMaxWon([under])).toBeNull();
    expect(txBandAxisMaxWon([stat(), under])).toBe(40_000_000);
  });
});

describe('txAxis — 가로 눈금', () => {
  /** 눈금 전부(만 원). */
  const ticks = (man: number, ref = 170) => txAxis([man * 10_000], ref)?.labels.map((l) => l.won / 10_000);
  /** 화면에 글로 적는 눈금(만 원). */
  const shown = (man: number, ref: number) =>
    txAxis([man * 10_000], ref)
      ?.labels.filter((l) => !l.minor)
      .map((l) => l.won / 10_000);

  it('★ 셋이나 네 칸 · 끝이 가장 큰 값에 가장 가깝다(메인 보기 둘)', () => {
    expect(ticks(1_141)).toEqual([0, 400, 800, 1_200]);
    expect(ticks(3_513)).toEqual([0, 1_000, 2_000, 3_000, 4_000]);
    expect(ticks(1_201)).toEqual([0, 500, 1_000, 1_500]);
    expect(ticks(620)).toEqual([0, 250, 500, 750]);
  });

  it('최댓값이 딱 끝 값이면 그 값이 끝 · 1만만 넘어도 다음 끝', () => {
    for (const end of [300, 400, 600, 750, 800, 1_000, 1_200, 1_500, 1_600, 2_000]) expect(ticks(end)?.at(-1)).toBe(end);
    expect(ticks(2_001)?.at(-1)).toBe(3_000);
  });

  it('아주 작은 값 — 눈금은 만 원 단위 정수만(2.5만 간격 없음) · 아주 큰 값도 셋이나 네 칸', () => {
    expect(ticks(0.3)).toEqual([0, 1, 2, 3]);
    expect(ticks(7)).toEqual([0, 2, 4, 6, 8]);
    expect(ticks(23)).toEqual([0, 10, 20, 30]);
    expect(ticks(987_654)).toEqual([0, 250_000, 500_000, 750_000, 1_000_000]);
    for (let man = 1; man < 60_000; man = Math.ceil(man * 1.07)) {
      const t = ticks(man)!;
      expect([4, 5]).toContain(t.length);
      expect(t.at(-1)!).toBeGreaterThanOrEqual(man);
      // 끝이 값의 1.5배를 넘지 않는다(점이 왼쪽에 몰리지 않게) — 간격을 1만 아래로 못 줄이는 6만 미만은 뺀다.
      if (man >= 6) expect(t.at(-1)! / man).toBeLessThanOrEqual(1.5);
      expect(t.every(Number.isInteger)).toBe(true);
    }
  });

  it('그릴 값이 없으면 null', () => {
    expect(txAxis([], 170)).toBeNull();
    expect(txAxis([0], 170)).toBeNull();
    expect(txAxis([Number.NaN], 170)).toBeNull();
  });

  it('글은 칸에 겹치지 않는 것만 — 전부 → 하나 걸러(네 칸) → 0 과 끝 · 선은 그대로', () => {
    expect(shown(1_141, 170)).toEqual([0, 400, 800, 1_200]);
    expect(shown(3_513, 170)).toEqual([0, 2_000, 4_000]);
    expect(shown(3_513, 118)).toEqual([0, 2_000, 4_000]);
    expect(shown(1_141, 118)).toEqual([0, 1_200]);
    expect(txAxis([11_410_000], 118)?.parts).toBe(3);
  });
});

describe('packDots — 겹치는 점은 위아래로 비킨다', () => {
  it('떨어진 점은 모두 가운데 · 같은 자리는 가운데 → 위 → 아래로 한 겹(13px)씩', () => {
    expect(packDots([0, 50, 100], 170)).toEqual([0, 0, 0]);
    expect(packDots([50, 50, 50, 50], 170)).toEqual([0, -13, 13, -26]);
  });

  it('★ 7겹까지만 쌓는다 — 여덟째부터는 겹치게 두고 높이는 그대로', () => {
    const ys = packDots(Array.from({ length: 30 }, () => 40), 170);
    expect(TX_DOT_LAYERS).toBe(7);
    expect([...new Set(ys)].sort((a, b) => a - b)).toEqual([-39, -26, -13, 0, 13, 26, 39]);
    expect(ys).toHaveLength(30);
  });

  it('큰 점(가장 최근 거래) 옆은 조금 더 비킨다', () => {
    // 13px 떨어진 두 점 — 작은 점끼리는 나란히, 큰 점 옆이면 한 겹 비킨다.
    const xs = [0, (13 / 170) * 100];
    expect(packDots(xs, 170)).toEqual([0, 0]);
    expect(packDots(xs, 170, 0)).toEqual([0, -13]);
  });
});

function under(over: Partial<SigunguBasementTx> = {}): SigunguBasementTx {
  return { floor_no: -1, contract_ym: '202607', bld_area_m2: 13, price_won: 125_000_000, unit_price: 9_620_000, building_no: 1, ...over };
}

describe('basementView — 구의 지하 거래 낱건', () => {
  it('★ 강남 10건(운영 값) — 가장 좁은 칸(360px 휴대폰 88px)에서도 가려지는 점이 없다', () => {
    const units = [962, 1141, 1111, 1111, 1111, 1111, 854, 453, 1089, 1014];
    // 구 칸 눈금의 끝은 1층 p75(3,513만)로 정해진 4,000만.
    const v = basementView(units.map((u) => under({ unit_price: u * 10_000 })), 40_000_000);
    for (const width of [88, 118, 197]) {
      const gaps = v.dots.flatMap((a, i) => v.dots.slice(i + 1).map((b) => Math.hypot(((a.x - b.x) / 100) * width, a.y - b.y)));
      // 점 지름 14px(흰 테 2px 포함) — 가운데끼리 13px 이상이면 흰 테만 맞닿는다.
      expect(Math.min(...gaps), `${width}px`).toBeGreaterThanOrEqual(12.99);
    }
    // 위아래 끝의 점이 띠 안에 다 들어간다.
    expect(v.height).toBeGreaterThanOrEqual(2 * Math.max(...v.dots.map((d) => Math.abs(d.y))) + 14);
  });

  it('점은 거래 수만큼 · 범위는 낮은~높은 값 · 건물 수는 서로 다른 번호', () => {
    const v = basementView(
      [under({ unit_price: 4_530_000 }), under({ unit_price: 11_410_000, building_no: 2 }), under({ building_no: 2 })],
      20_000_000,
    );
    expect(v.dots.map((d) => Number(d.x.toFixed(2)))).toEqual([22.65, 57.05, 48.1]);
    expect(v.range).toBe('453~1,141만');
    expect(v.buildings).toBe(2);
    expect(v.height).toBe(76);
  });

  it('값이 하나면 범위 표시 없이 그 값 · 땅을 모르는 거래가 섞이면 건물 수는 말하지 않는다', () => {
    expect(basementView([under()], 20_000_000).range).toBe('962만');
    expect(basementView([under(), under({ building_no: null })], 20_000_000).buildings).toBeNull();
  });
});

describe('splitShares · groupByYear — 거래 가르기와 해 묶기', () => {
  it('★ 지분만 따로 · 옛 서버(칸 없음)·false 는 보통 거래 · 차례 그대로', () => {
    const list = [tx({ price_won: 1, is_share: true }), tx({ price_won: 2 }), tx({ price_won: 3, is_share: false }), tx({ price_won: 4, is_share: true })];
    const { deals, shares } = splitShares(list);
    expect(deals.map((t) => t.price_won)).toEqual([2, 3]);
    expect(shares.map((t) => t.price_won)).toEqual([1, 4]);
  });

  it('계약한 해마다 묶는다', () => {
    const g = groupByYear([tx({ contract_ym: '202610' }), tx({ contract_ym: '202601' }), tx({ contract_ym: '202412' })]);
    expect(g.map((x) => [x.year, x.txs.length])).toEqual([
      ['2026', 2],
      ['2024', 1],
    ]);
    expect(groupByYear([])).toEqual([]);
  });
});

describe('dealFloorText · dealAreaText', () => {
  it('지하 · 옥탑 · 층 모름(0 도 모름 — 절대 규칙 4)', () => {
    expect([-2, 99, 7, null, 0].map(dealFloorText)).toEqual(['지하 2층', '옥탑', '7층', '층 모름', '층 모름']);
  });
  it('넓이는 평까지 붙여 적는다', () => {
    expect(dealAreaText(200.48)).toBe('200.5㎡(61평)');
    expect(dealAreaText(null)).toBe('—');
  });
});

describe('dealPlot — 층마다 한 줄', () => {
  it('★ 위가 고층(옥탑이 맨 위) · 땅 밑은 그 아래 · 층 모름은 맨 아래 · 건수', () => {
    const p = dealPlot([-1, 3, null, 99, -2, 1, 1].map((floor_no) => tx({ floor_no })));
    expect(p?.rows.map((r) => [r.floor, r.zone, r.n])).toEqual([
      [99, 'sky', 1],
      [3, 'sky', 1],
      [1, 'sky', 2],
      [-1, 'earth', 1],
      [-2, 'earth', 1],
      [null, 'unknown', 1],
    ]);
  });

  it('거래가 하나뿐이어도 눈금이 선다', () => {
    const p = dealPlot([tx({ unit_price: 9_620_000 })]);
    expect(p?.axis.max).toBe(10_000_000);
    expect(p?.rows[0].dots[0].x).toBeCloseTo(96.2);
  });

  it('가로 = ㎡당 값(0 ~ 최댓값 올림) · 점은 목록의 차례를 안다(0 = 가장 최근)', () => {
    const p = dealPlot([tx({ unit_price: 5_590_000 }), tx({ unit_price: 10_370_000 })]);
    expect(p?.axis.max).toBe(12_000_000);
    expect(p?.rows[0].dots.map((d) => [d.i, Number(d.x.toFixed(2))])).toEqual([
      [0, 46.58],
      [1, 86.42],
    ]);
  });

  it('큰 점은 가장 최근 거래다 — 13px 떨어진 옆 점은 그것만 비킨다', () => {
    // 축 750만 · 그림 칸 기준 170px — 57.75만 차이가 13.09px. 큰 점이 첫째면 둘째만, 셋째면 셋째가 비킨다.
    const p = dealPlot([5_000_000, 5_577_500, 6_155_000].map((unit_price) => tx({ unit_price })));
    expect(p?.rows[0].dots.map((d) => d.y)).toEqual([0, -13, 0]);
  });

  it('㎡당 값이 없는 거래는 0 에 찍지 않는다 — 줄의 건수에는 든다 · 전부 없으면 null', () => {
    const p = dealPlot([tx(), tx({ unit_price: null })]);
    expect(p?.rows[0]).toMatchObject({ n: 2, dots: [{ i: 0 }] });
    expect(p?.skipped).toBe(1);
    expect(dealPlot([tx({ unit_price: null })])).toBeNull();
    expect(dealPlot([])).toBeNull();
  });

  it('줄 높이 — 보통 46 · 층이 11줄 이상이면 30 · 겹친 만큼 커진다', () => {
    const floors = (n: number) => dealPlot(Array.from({ length: n }, (_, i) => tx({ floor_no: i + 1 })))?.rows.map((r) => r.height);
    expect(new Set(floors(TX_DENSE_ROWS - 1))).toEqual(new Set([46]));
    expect(new Set(floors(TX_DENSE_ROWS))).toEqual(new Set([30]));
    expect(dealPlot(Array.from({ length: 20 }, () => tx()))?.rows[0].height).toBe(39 * 2 + 34);
  });
});

describe('txLabelWidth — 호실 크기 칸이 쓰는 글자 폭 어림', () => {
  it('글자 수에 따라 늘고 넉넉하다(13px 숫자 ≈ 7.2px → 8 로)', () => {
    expect(txLabelWidth('900만')).toBe(4 + 8 * 3 + 14);
    expect(txLabelWidth('1,000만')).toBe(4 + 8 * 4 + 4 + 14);
  });
});
