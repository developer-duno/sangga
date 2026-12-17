import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import type { RentStat, RentStatHistory } from '../types';
import {
  RENT_NEW_REGION_NOTE,
  RENT_NEW_TABLE_NOTE,
  RENT_NEW_TABLE_QUARTER,
  RENT_NEW_TABLE_TAG,
  RENT_TREND_QUARTERS,
  isRentHistoryList,
  quarterSeq,
  rentStepWidths,
  rentTrend,
  rentTrendPendingNote,
  trendGeometry,
} from './rentViz';

/** 운영 읽기 값(서울>강남>테헤란로 · 2026-10-24 — 천원/㎡). */
const COLLECTIVE = { '1': 74.6, '2': 32.48, '3': 23.54, '4': 23.73, '5': 25.0, '-1': 16.95, '6+': 22.7 };
const OFFICE = { '1': 38.99, '2': 31.4, '3': 27.09, '4': 26.6, '5': 26.51, '-1': 13.93, '11+': 28.62, '6-10': 26.8 };

const Q8 = ['2024Q3', '2024Q4', '2025Q1', '2025Q2', '2025Q3', '2025Q4', '2026Q1', '2026Q2'];

function stat(over: Partial<RentStat> = {}): RentStat {
  return {
    district_nm: '역삼역',
    rone_region_nm: '서울>강남>테헤란로',
    bld_type: '집합상가',
    quarter: '2026Q2',
    vacancy_rate: 6.74,
    rent_per_m2: 74.6,
    yield_rate: 1.91,
    ...over,
  };
}

function h(quarter: string, over: Partial<RentStatHistory> = {}): RentStatHistory {
  return {
    rone_region_nm: '서울>강남>테헤란로',
    bld_type: '집합상가',
    quarter,
    vacancy_rate: 5,
    rent_per_m2: 74,
    yield_rate: 1.5,
    income_yield_rate: 0.9,
    ...over,
  };
}

/** 8분기 · 마지막 분기 = 카드 줄 값. */
function eight(over: (q: string, i: number) => Partial<RentStatHistory> = () => ({})): RentStatHistory[] {
  return Q8.map((q, i) =>
    h(q, i === 7 ? { vacancy_rate: 6.74, rent_per_m2: 74.6, yield_rate: 1.91, ...over(q, i) } : over(q, i)),
  );
}

describe('rentStepWidths — 계단 막대 폭(%) · 세 잣대의 열쇠 규칙', () => {
  it('가장 비싼 구간이 100 · 나머지는 그 값에 비례', () => {
    const w = rentStepWidths(COLLECTIVE);
    expect(w.get('1')).toBe(100);
    expect(w.get('2')).toBeCloseTo((32.48 / 74.6) * 100, 10);
    expect(w.get('-1')).toBeCloseTo((16.95 / 74.6) * 100, 10);
    expect(w.get('6+')).toBeCloseTo((22.7 / 74.6) * 100, 10);
    expect([...w.keys()]).toEqual(['6+', '5', '4', '3', '2', '1', '-1']);
  });

  it('오피스 — 11+ · 6-10 둘 다', () => {
    expect([...rentStepWidths(OFFICE).keys()]).toEqual(['11+', '6-10', '5', '4', '3', '2', '1', '-1']);
  });

  it('★ 열쇠 겹침 — 셋 다 있으면 6+ 는 어느 층도 안 쓴다(막대 없음) · 6-10 만 있으면 11층 이상 자리는 6+', () => {
    const all = rentStepWidths({ '1': 50, '6+': 40, '6-10': 30, '11+': 20 });
    expect([...all.keys()]).toEqual(['11+', '6-10', '1']);
    const noTop = rentStepWidths({ '1': 50, '6+': 40, '6-10': 30 });
    expect([...noTop.keys()]).toEqual(['6+', '6-10', '1']);
  });

  it('모양 이상 · 0 이하 · 모르는 열쇠는 막대 없음(표와 같은 줄만)', () => {
    expect(rentStepWidths(null).size).toBe(0);
    expect(rentStepWidths([1, 2]).size).toBe(0);
    expect(rentStepWidths('x').size).toBe(0);
    const w = rentStepWidths({ '1': 40, '2': 0, '3': -1, '7': 99, '4': 'x' });
    expect([...w.entries()]).toEqual([['1', 100]]);
  });
});

describe('quarterSeq — 최근 n분기(옛 → 최근)', () => {
  it('해를 넘어간다', () => {
    expect(quarterSeq('2026Q2', 8)).toEqual(Q8);
    expect(quarterSeq('2025Q1', 2)).toEqual(['2024Q4', '2025Q1']);
  });
  it('못 읽으면 null', () => {
    expect(quarterSeq('2026Q5', 8)).toBeNull();
    expect(quarterSeq('202602', 8)).toBeNull();
    expect(quarterSeq(null, 8)).toBeNull();
    expect(quarterSeq('2026Q2', 0)).toBeNull();
  });
});

describe('trendGeometry — 그림마다 제 눈금 · 0 선 · 없는 값은 null', () => {
  it('양수만 — 위 끝 = niceCeil(최댓값) · 0 선 바닥 · 길이 비례', () => {
    const g = trendGeometry([2, 4, null, 7.65]);
    expect(g.top).toBe(10);
    expect(g.bottom).toBe(0);
    expect(g.zero).toBe(0);
    expect(g.bars[0]).toEqual({ bottom: 0, height: 20, neg: false });
    expect(g.bars[2]).toBeNull();
    expect(g.bars[3]?.height).toBeCloseTo(76.5, 10);
  });

  it('음수 — 0 선이 올라오고 음수 막대는 그 아래로', () => {
    const g = trendGeometry([1, -0.5]);
    expect(g.top).toBe(1);
    expect(g.bottom).toBe(0.5);
    expect(g.zero).toBeCloseTo(100 / 3, 10);
    expect(g.bars[1]?.neg).toBe(true);
    expect(g.bars[1]?.bottom).toBeCloseTo(0, 10);
    expect(g.bars[1]?.height).toBeCloseTo(100 / 3, 10);
  });

  it('0 은 값이다 — 높이 0 막대(null 아님) · 전부 0 이면 눈금 폭 0', () => {
    const g = trendGeometry([0, 0]);
    expect(g.bars).toEqual([
      { bottom: 0, height: 0, neg: false },
      { bottom: 0, height: 0, neg: false },
    ]);
  });
});

describe('rentTrend — 카드 줄 하나의 8분기 흐름', () => {
  it('★ 창 = 카드 줄 분기까지 8분기 · 그림 셋 · 눈금 글', () => {
    const t = rentTrend(eight(), stat())!;
    expect(t.first).toBe('2024년 3분기');
    expect(t.last).toBe('2026년 2분기');
    expect(t.charts.map((c) => c.key)).toEqual(['vacancy', 'rent', 'yield']);
    expect(t.charts.map((c) => c.scale)).toEqual(['눈금 0 ~ 10%', '눈금 0 ~ 100,000원', '눈금 0 ~ 2%']);
    expect(t.charts[0].bars).toHaveLength(RENT_TREND_QUARTERS);
    expect(t.charts[0].bars.map((b) => b.quarter)).toEqual(Q8);
    expect(t.hasGap).toBe(false);
  });

  it('★ 종류를 섞지 않는다 — 같은 조사구역의 다른 종류 줄은 안 쓴다', () => {
    const rows = [...eight(), ...Q8.map((q) => h(q, { bld_type: '오피스', vacancy_rate: 99 }))];
    const t = rentTrend(rows, stat())!;
    expect(t.charts[0].bars.every((b) => b.text !== '99%')).toBe(true);
  });

  it('★ 빠진 분기는 null 막대(→ 「–」) — 창 밖 분기는 안 쓴다', () => {
    const rows = [h('2024Q2', { vacancy_rate: 50 }), ...eight().filter((r) => r.quarter !== '2025Q1')];
    const t = rentTrend(rows, stat())!;
    const vac = t.charts[0];
    expect(vac.bars.find((b) => b.quarter === '2025Q1')?.geom).toBeNull();
    expect(vac.bars.find((b) => b.quarter === '2025Q1')?.text).toBeNull();
    expect(vac.aria).toContain('2025년 1분기 공표값 없음');
    expect(vac.scale).toBe('눈금 0 ~ 10%'); // 창 밖 50% 는 눈금에 안 든다
    expect(t.hasGap).toBe(true);
  });

  it('한 지표가 창 내내 없으면 그 그림만 뺀다', () => {
    const t = rentTrend(eight(() => ({ yield_rate: null })).map((r, i) => (i === 7 ? { ...r, yield_rate: 1.91 } : r)), stat())!;
    expect(t.charts.map((c) => c.key)).toEqual(['vacancy', 'rent', 'yield']);
    const t2 = rentTrend(eight(() => ({ vacancy_rate: null })), stat({ vacancy_rate: null }))!;
    expect(t2.charts.map((c) => c.key)).toEqual(['rent', 'yield']);
  });

  it.each([
    ['응답 없음', null, stat()],
    ['카드 줄 없음', eight(), undefined],
    ['분기를 못 읽음', eight(), stat({ quarter: '2026-2' })],
    ['같은 분기 둘', [...eight(), h('2025Q3')], stat()],
    ['마지막 분기 값이 카드 줄과 다름', eight((_q, i) => (i === 7 ? { rent_per_m2: 70 } : {})), stat()],
    // 짝 대조는 세 값 하나하나를 본다 — 하나만 달라도 버린다(보완 1 · 변이 X10: 수익률 조건을 지워도 초록이던 구멍).
    ['마지막 분기 투자수익률만 다름', eight((_q, i) => (i === 7 ? { yield_rate: 1.9 } : {})), stat()],
    ['마지막 분기 공실률만 다름', eight((_q, i) => (i === 7 ? { vacancy_rate: 6.75 } : {})), stat()],
    ['마지막 분기 줄이 없음', eight().slice(0, 7), stat()],
    ['다른 조사구역', eight().map((r) => ({ ...r, rone_region_nm: '서울>강남>신사역' })), stat()],
    ['창 안 분기가 하나', [eight()[7]], stat()],
  ])('★ %s → null(흐름만 빠진다)', (_name, rows, s) => {
    expect(rentTrend(rows as RentStatHistory[] | null, s as RentStat | undefined)).toBeNull();
  });

  it('비율·나누기를 글자로 내지 않는다 · 금지어 0', () => {
    const t = rentTrend(eight(), stat())!;
    const texts = [t.first, t.last, ...t.charts.flatMap((c) => [c.label, c.scale, c.aria])];
    for (const s of texts) {
      expect(s).not.toMatch(/배\b|비율|퍼센트|추정|시세/);
      for (const w of ['적정가격', '적정가', '평가액', '감정가', '가치평가']) expect(s).not.toContain(w);
    }
  });
});

/**
 * 부동산원 새 표(2026년 3분기부터 · 결정 0046 · 👤 2026-12-14 그림 2 「가」) — 8분기 창이 옛 표와 새 표에 **둘 다** 걸칠 때만
 * 경계(`newTableAt`)가 서고, 그림 이름(aria)에도 그 뜻이 붙는다.
 */
describe('rentTrend — 부동산원 새 표 경계 (결정 0046)', () => {
  /** `anchor` 까지 8분기 흐름 · 마지막 분기 = 카드 줄 값(`stat({ quarter: anchor })`). `skip` 분기는 줄이 없다. */
  function win(anchor: string, skip: readonly string[] = []): RentStatHistory[] {
    return quarterSeq(anchor, RENT_TREND_QUARTERS)!
      .filter((q) => !skip.includes(q))
      .map((q) => h(q, q === anchor ? { vacancy_rate: 6.74, rent_per_m2: 74.6, yield_rate: 1.91 } : {}));
  }

  it('★ 경계 걸침(2024Q4~2026Q3) — 2026Q3 칸(7번)이 첫 새 표 · 그림마다 aria 에 「2026년 3분기부터 새 표」', () => {
    const t = rentTrend(win('2026Q3'), stat({ quarter: '2026Q3' }))!;
    expect(RENT_NEW_TABLE_QUARTER).toBe('2026Q3');
    expect(t.newTableAt).toBe(7);
    expect(t.charts[0].bars[7].quarter).toBe('2026Q3');
    for (const c of t.charts) expect(c.aria, c.key).toContain('2026년 3분기부터 새 표');
  });

  it('★ 경계 칸은 값이 있는 첫 막대가 아니라 2026Q3 칸 — 2026Q3 줄이 비어도(「–」) 그 칸 앞이 경계', () => {
    const t = rentTrend(win('2027Q1', ['2026Q3']), stat({ quarter: '2027Q1' }))!;
    expect(t.charts[0].bars.map((b) => b.quarter)).toEqual([
      '2025Q2', '2025Q3', '2025Q4', '2026Q1', '2026Q2', '2026Q3', '2026Q4', '2027Q1',
    ]);
    expect(t.newTableAt).toBe(5);
    expect(t.charts[0].bars[5].geom).toBeNull();
  });

  it('빈 분기 섞임 — 경계 바로 앞(2026Q2)이 비어도 옛 표 줄이 하나라도 있으면 경계', () => {
    const t = rentTrend(win('2026Q3', ['2026Q2', '2026Q1']), stat({ quarter: '2026Q3' }))!;
    expect(t.newTableAt).toBe(7);
  });

  it.each([
    ['전부 옛 표(2024Q3~2026Q2)', win('2026Q2'), stat()],
    ['전부 새 표(2026Q3~2028Q2)', win('2028Q2'), stat({ quarter: '2028Q2' })],
    // 창은 옛 표 분기(2025Q4~2026Q2)를 품지만 그 분기들에 줄이 하나도 없다 — 이을 옛 값이 없으니 점선도 없다.
    [
      '빈 분기 섞임 — 옛 표 칸이 전부 빔',
      win('2027Q3', ['2025Q4', '2026Q1', '2026Q2']),
      stat({ quarter: '2027Q3' }),
    ],
  ])('★ %s → 경계 없음(newTableAt null · aria 에 「새 표」 없음)', (_name, rows, s) => {
    const t = rentTrend(rows, s)!;
    expect(t).not.toBeNull();
    expect(t.newTableAt).toBeNull();
    for (const c of t.charts) expect(c.aria, c.key).not.toContain('새 표');
  });

  /** 2024Q4~2026Q3 창 · 옛 표 분기(0~6번)와 새 표 분기(7번) 줄은 모두 있고 값만 `old`·`fresh` 로 비운다. */
  function split(
    old: Partial<RentStatHistory>,
    fresh: Partial<RentStat & RentStatHistory>,
  ): [RentStatHistory[], RentStat] {
    const card = stat({ quarter: '2026Q3', vacancy_rate: 6.74, rent_per_m2: 74.6, yield_rate: 1.91, ...fresh });
    const rows = (quarterSeq('2026Q3', RENT_TREND_QUARTERS) ?? []).map((q) =>
      q === '2026Q3'
        ? h(q, { vacancy_rate: card.vacancy_rate, rent_per_m2: card.rent_per_m2, yield_rate: card.yield_rate })
        : h(q, old),
    );
    return [rows, card];
  }
  const NONE = { vacancy_rate: null, rent_per_m2: null, yield_rate: null };

  it.each([
    // 줄은 옛·새 양쪽에 있다 — 옛 코드(줄 유무로 판정)는 셋 다 점선·안내를 세웠다(#420 검사 🟡1).
    ['옛 표 쪽 값만 전부 빔', split(NONE, {})],
    ['새 표 쪽 값만 전부 빔', split({}, NONE)],
    ['지표마다 한쪽이 빔(공실률은 옛만 · 임대료·수익률은 새만)', split({ rent_per_m2: null, yield_rate: null }, { vacancy_rate: null })],
  ])('★ %s → 어느 그림에도 점선 없음 · 안내 0(newTableAt null)', (_name, [rows, card]) => {
    const t = rentTrend(rows, card);
    expect(t).not.toBeNull();
    expect(t?.newTableAt).toBeNull();
    for (const c of t?.charts ?? []) {
      expect(c.newTableAt, c.key).toBeNull();
      expect(c.aria, c.key).not.toContain('새 표');
    }
  });

  it('★ 점선은 지표마다 — 옛·새 양쪽에 값이 있는 그림(공실률)만 · 안내 자리는 그 그림의 자리', () => {
    const [rows, card] = split({ rent_per_m2: null, yield_rate: null }, {});
    const t = rentTrend(rows, card);
    const charts = t?.charts ?? [];
    const at = Object.fromEntries(charts.map((c) => [c.key, c.newTableAt]));
    expect(at).toEqual({ vacancy: 7, rent: null, yield: null });
    expect(t?.newTableAt).toBe(7);
    const aria = Object.fromEntries(charts.map((c) => [c.key, c.aria]));
    expect(aria.vacancy).toContain('2026년 3분기부터 새 표');
    expect(aria.rent).not.toContain('새 표');
  });

  it('★ 공실률은 점선 없음 · 임대료만 점선 → 안내 자리는 임대료 그림의 자리(첫 그림 것이 아니다 · #428 검사 🟡2)', () => {
    const [rows, card] = split({ vacancy_rate: null, yield_rate: null }, {});
    const t = rentTrend(rows, card);
    const charts = t?.charts ?? [];
    expect(charts.map((c) => c.key)).toEqual(['vacancy', 'rent', 'yield']); // 첫 그림은 점선 없는 공실률
    const at = Object.fromEntries(charts.map((c) => [c.key, c.newTableAt]));
    expect(at).toEqual({ vacancy: null, rent: 7, yield: null });
    expect(t?.newTableAt).toBe(7);
  });

  it('안내 한 줄 · 그림 아래 작은 글 — 글자 그대로(👤 그림 2 「가」)', () => {
    expect(RENT_NEW_TABLE_NOTE).toBe(
      '2026년 3분기부터 부동산원이 조사 표를 새로 시작했습니다 — 점선 앞뒤는 다른 표의 값이라 바로 이어 보지 마세요.',
    );
    expect(RENT_NEW_TABLE_TAG).toBe('새 표 →');
    // ⛔ 우리 결함을 손님에게 떠넘기는 말이 아니라 「표가 바뀌었다」는 사실 문장이다.
    expect(RENT_NEW_TABLE_NOTE).not.toMatch(/정확하지|다를 수 있|오차/);
  });
});

describe('rentTrendPendingNote — 새 조사구역 이름(값이 한 분기뿐)의 안내 한 줄 (👤 2026-12-15)', () => {
  const REGION = '서울>여의도지역>여의도';
  const card = (over: Partial<RentStat> = {}) =>
    stat({ bld_type: '오피스', rone_region_nm: REGION, quarter: RENT_NEW_TABLE_QUARTER, ...over });
  /** 카드 줄과 값이 같은 흐름 줄(짝 대조를 통과하는 줄). */
  const row = (quarter: string, over: Partial<RentStatHistory> = {}) =>
    h(quarter, {
      bld_type: '오피스',
      rone_region_nm: REGION,
      vacancy_rate: 6.74,
      rent_per_m2: 74.6,
      yield_rate: 1.91,
      ...over,
    });

  it('★ 나오는 경우 — 흐름을 받았고 · 그 조사구역·종류에 딱 한 분기 · 그 분기 = 카드 분기 = 2026Q3 · 오피스 · 값 짝 통과', () => {
    expect(rentTrendPendingNote([row('2026Q3')], card())).toBe(RENT_NEW_REGION_NOTE);
    // 다른 조사구역·종류의 줄이 섞여 있어도 이 줄의 (조사구역, 종류)만 센다.
    const mixed = [
      row('2026Q3'),
      h('2026Q2', { rone_region_nm: '서울>강남>테헤란로', bld_type: '오피스' }),
      h('2026Q2', { rone_region_nm: REGION, bld_type: '집합상가' }),
    ];
    expect(rentTrendPendingNote(mixed, card())).toBe(RENT_NEW_REGION_NOTE);
  });

  it('글자 그대로 · 「틀릴 수 있다」류가 아니라 사실 문장(우리 결함을 손님에게 떠넘기지 않는다)', () => {
    expect(RENT_NEW_REGION_NOTE).toBe(
      '부동산원이 2026년 3분기부터 조사구역을 다시 나눠, 흐름은 다음 분기부터 보입니다',
    );
    expect(RENT_NEW_REGION_NOTE).not.toMatch(/정확하지|다를 수 있|오차/);
  });

  it.each<[string, readonly RentStatHistory[] | null, RentStat | undefined]>([
    ['흐름을 못 받음(null)', null, card()],
    ['카드 줄 없음', [row('2026Q3')], undefined],
    ['분기가 둘 이상', [row('2026Q2'), row('2026Q3')], card()],
    ['분기가 둘 이상(새 분기 줄이 맨 앞)', [row('2026Q3'), row('2026Q2')], card()],
    ['흐름에 그 조사구역 줄이 0개', [h('2026Q3', { rone_region_nm: '서울>강남>테헤란로', bld_type: '오피스' })], card()],
    ['빈 응답', [], card()],
    ['상가 종류(집합상가)', [row('2026Q3', { bld_type: '집합상가' })], card({ bld_type: '집합상가' })],
    ['상가 종류(중대형상가)', [row('2026Q3', { bld_type: '중대형상가' })], card({ bld_type: '중대형상가' })],
    ['상가 종류(소규모상가)', [row('2026Q3', { bld_type: '소규모상가' })], card({ bld_type: '소규모상가' })],
    ['분기가 2026Q3 이 아님', [row('2026Q2')], card({ quarter: '2026Q2' })],
    ['분기가 2026Q3 보다 뒤', [row('2026Q4')], card({ quarter: '2026Q4' })],
    ['한 줄뿐이나 카드 줄 분기와 다름', [row('2026Q2')], card()],
    ['값 짝 대조 어긋남(공실률)', [row('2026Q3', { vacancy_rate: 9.99 })], card()],
    ['값 짝 대조 어긋남(㎡당 임대료)', [row('2026Q3', { rent_per_m2: 1 })], card()],
    ['값 짝 대조 어긋남(투자수익률)', [row('2026Q3', { yield_rate: -3 })], card()],
  ])('★ 안 나오는 경우 — %s → null(조용히)', (_name, history, s) => {
    expect(rentTrendPendingNote(history, s)).toBeNull();
  });
});

describe('isRentHistoryList — 응답 모양', () => {
  it('정상 · 빈 배열 통과', () => {
    expect(isRentHistoryList(eight())).toBe(true);
    expect(isRentHistoryList([])).toBe(true);
  });
  it.each([
    ['객체', { code: 'PGRST202' }],
    ['값이 글자', [h('2026Q2', { yield_rate: '1' as unknown as number })]],
    ['조사구역 없음', [{ ...h('2026Q2'), rone_region_nm: null }]],
    ['분기 없음', [{ ...h('2026Q2'), quarter: undefined }]],
    // 정상 줄 여덟 + 이상한 줄 하나 — 한 줄이라도 이상하면 통째로 거부(보완 1 · 변이 X11: every → some 이 초록이던 구멍).
    ['정상 줄 + 이상한 줄 하나', [...eight(), { ...h('2026Q2'), vacancy_rate: '6.74' }]],
    ['이상한 줄이 맨 앞', [{ ...h('2024Q3'), bld_type: 3 }, ...eight()]],
  ])('%s → 거부', (_n, x) => {
    expect(isRentHistoryList(x)).toBe(false);
  });
});

/** `needle` 이 처음 나오는 자리를 감싼 @media 머리들(바깥 → 안쪽 · `floorIndustry.test` 의 같은 함수). 없으면 null. */
function mediaAt(css: string, needle: string): string[] | null {
  const src = css.replace(/\/\*[\s\S]*?\*\//g, (m) => ' '.repeat(m.length));
  const at = src.indexOf(needle);
  if (at < 0) return null;
  const stack: Array<string | null> = [];
  let head = 0;
  for (let i = 0; i < at; i += 1) {
    if (src[i] === '{') {
      const sel = src.slice(head, i).trim();
      stack.push(sel.startsWith('@media') ? sel.replace(/\s+/g, ' ') : null);
      head = i + 1;
    } else if (src[i] === '}') {
      stack.pop();
      head = i + 1;
    } else if (src[i] === ';') {
      head = i + 1;
    }
  }
  return stack.filter((s): s is string => s !== null);
}

describe('CSS 가드 — 임대 계단 막대 · 8분기 흐름(결정 0038 C · V5)', () => {
  const css = readFileSync('src/styles.css', 'utf8').replace(/\r\n/g, '\n');
  const bodyAt = (needle: string) => {
    const at = css.indexOf(needle);
    return at < 0 ? '' : css.slice(css.indexOf('{', at) + 1, css.indexOf('}', at));
  };

  it('★ 사실 색(호박) — 층 목록 면적 막대(파랑 --accent)와 다른 색', () => {
    expect(bodyAt('\n.rent__step-fill {')).toMatch(/background:\s*var\(--fact-3\)/);
    expect(bodyAt('\n.rent-trend__bar {')).toMatch(/background:\s*var\(--fact-3\)/);
    expect(bodyAt('\n.floor__fill {')).toMatch(/background:\s*var\(--accent\)/);
  });

  it('★ 휴대폰 한 칸 규칙은 screen 720 묶음에만 · 기본(넓은 화면·종이)은 셋 한 줄 · 옛 720 묶음엔 없음', () => {
    expect(mediaAt(css, '\n.rent-trend__charts {')).toEqual([]);
    expect(bodyAt('\n.rent-trend__charts {')).toMatch(/grid-template-columns:\s*repeat\(3, minmax\(0, 1fr\)\)/);
    const at = '  .rent-trend__charts {\n    grid-template-columns: minmax(0, 1fr);';
    expect(mediaAt(css, at)).toEqual(['@media screen and (max-width: 720px)']);
    const src = css.replace(/\/\*[\s\S]*?\*\//g, (m) => ' '.repeat(m.length));
    const heads: Array<string[] | null> = [];
    for (let i = src.indexOf('.rent-trend'); i >= 0; i = src.indexOf('.rent-trend', i + 1)) {
      heads.push(mediaAt(`${css.slice(0, i)}§`, '§'));
    }
    expect(heads.some((hd) => hd?.includes('@media (max-width: 720px)'))).toBe(false);
    // 양성 대조 — 옛 묶음에 넣으면 그 머리가 나온다.
    const moved = '@media (max-width: 720px) {\n  .rent-trend__charts {\n    gap: 1px;\n  }\n}\n' + css;
    expect(mediaAt(moved, '  .rent-trend__charts {\n    gap: 1px;')).toEqual(['@media (max-width: 720px)']);
  });

  it('★ 종이 — 흐름 덩어리만 avoid(카드 통째 아님)', () => {
    const at = '  .rent-trend,\n';
    expect(mediaAt(css, at)).toEqual(['@media print']);
    expect(bodyAt(at)).toMatch(/break-inside:\s*avoid/);
  });

  it('새 글자 칸은 처음부터 13px(S4)', () => {
    for (const sel of [
      '.rent-trend__cap',
      '.rent-trend__name',
      '.rent-trend__gap',
      '.rent-trend__note',
      // 결정 0046 — 새 표 안내 한 줄 · 「새 표 →」.
      '.rent-trend__break-note',
      '.rent-trend__tag',
    ]) {
      expect(bodyAt(`\n${sel} {`), sel).toMatch(/font-size:\s*13px/);
    }
  });
});
