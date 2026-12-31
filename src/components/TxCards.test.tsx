// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/react';
import type { ParcelTransaction, SigunguBasementTx, SigunguTxStat } from '../types';
import { ParcelDeals, SigunguFloorPrices } from './TxCards';

/**
 * 거래 칸 · 구 단가 칸(결정 0051 · 👤 41~43). 자리·겹 셈은 `txViz.test.ts`, 실제 크기·색·종이는 E2E 「BX」가 본다.
 */
afterEach(cleanup);

function tx(over: Partial<ParcelTransaction> = {}): ParcelTransaction {
  return {
    floor_no: 2,
    contract_ym: '202610',
    contract_day: 3,
    bld_area_m2: 200.48,
    price_won: 1_120_000_000,
    unit_price: 5_590_000,
    tx_type: '집합',
    is_share: false,
    ...over,
  };
}

const text = (c: HTMLElement, sel: string) => c.querySelector(sel)?.textContent ?? null;
const texts = (c: HTMLElement, sel: string) => [...c.querySelectorAll(sel)].map((e) => e.textContent);

describe('이 땅 거래 칸', () => {
  it('큰 값 = 가장 최근 거래 · 층·넓이·㎡당 문장 · 설명 줄은 처음에 그 거래', () => {
    const { container: c } = render(<ParcelDeals txs={[tx(), tx({ floor_no: 1, contract_ym: '202607', price_won: 420_000_000, unit_price: 10_370_000, bld_area_m2: 40.49 })]} />);
    expect(text(c, '.deal__lead')).toBe('가장 최근 거래, 2026년 10월');
    // 「2026년 / 10월」로 줄이 갈리지 않게 한 덩이(`.deal__nb` = nowrap).
    expect(text(c, '.deal__lead .deal__nb')).toBe('2026년 10월');
    expect(text(c, '.deal__big')).toBe('11억 2,000만원');
    expect(text(c, '.deal__big + p')).toBe('2층 200.5㎡(61평)의 값이고, ㎡당 559만원입니다.');
    expect(text(c, '.deal__tip')).toBe('2026년 10월, 2층 200.5㎡(61평). 11억 2,000만원, ㎡당 559만원');
    expect(c.querySelector('.deal__tip .deal__key')).not.toBeNull();
    expect(texts(c, '.deal__li')).toEqual(['10월2층11억 2,000만200.5㎡(61평)㎡당 559만', '7월1층4억 2,000만40.5㎡(12평)㎡당 1,037만']);
  });

  it('★ 지분은 큰 값·그림·「거래 N건」에서 빠지고 따로 접힌 묶음에 있다 — 가장 최근이 지분이어도', () => {
    const { container: c } = render(<ParcelDeals txs={[tx({ is_share: true, price_won: 110_000_000, floor_no: 20 }), tx(), tx({ contract_ym: '202512' })]} />);
    expect(text(c, '.deal__big')).toBe('11억 2,000만원');
    expect(texts(c, '.fstack__nm')).toEqual(['2층']);
    expect(c.querySelectorAll('.fstack__dot')).toHaveLength(2);
    expect(texts(c, '.deal__sub:not(.deal__sub--print)')).toEqual(['층마다 ㎡당 얼마였나', '거래 2건']);
    expect(texts(c, '.deal__more')).toEqual(['일부 몫만 판 거래 1건']);
    const box = document.getElementById(c.querySelector('.deal__more')!.getAttribute('aria-controls')!)!;
    // 접혀 있어도 DOM 에는 있다(종이) — 화면에서만 숨는 이름표.
    expect(box.className).toBe('list__folded');
    expect(box.textContent).toContain('1억 1,000만');
    expect(box.textContent).toContain('한 가게를 여럿이 나눠 가진 몫만 팔린 거래입니다. ㎡당 값이 낮게 나와 층 그림에서는 뺐습니다.');
    fireEvent.click(c.querySelector('.deal__more')!);
    expect(box.className).toBe('');
  });

  it('지분뿐인 건물 — 큰 값·그림 없이 지분 묶음이 펼친 채 서고 「층 그림」을 말하지 않는다 · 넓은 화면에서도 한 단', () => {
    const { container: c } = render(<ParcelDeals txs={[tx({ is_share: true })]} />);
    expect(c.querySelector('.deal__big')).toBeNull();
    expect(c.querySelector('.fstack')).toBeNull();
    expect(c.querySelector('.deal__more')!.getAttribute('aria-expanded')).toBe('true');
    expect(c.querySelector('.list__folded')).toBeNull();
    expect(c.textContent).toContain('㎡당 값이 낮게 나옵니다.');
    expect(c.textContent).not.toContain('층 그림');
    expect(c.querySelector('.deal__two, .deal__stick')).toBeNull();
  });

  it('★ 가장 최근 거래만 노란 큰 점 · 점을 누르면 설명 줄이 그 거래로 바뀐다 · 그림은 낭독기에서 뺀다', () => {
    const { container: c } = render(<ParcelDeals txs={[tx(), tx({ floor_no: 5, contract_ym: '202503', price_won: 280_000_000, bld_area_m2: 53.76, unit_price: 5_210_000 }), tx({ floor_no: null })]} />);
    expect(c.querySelectorAll('.fstack__dot--new')).toHaveLength(1);
    expect(c.querySelector('.fstack__dot--new')!.closest('.fstack__row')!.textContent).toBe('2층1건');
    expect(c.querySelector('.fstack__row--unknown .fstack__dot--hollow')).not.toBeNull();
    fireEvent.click(c.querySelector('.fstack__row .fstack__dot')!);
    expect(text(c, '.deal__tip')).toBe('2025년 3월, 5층 53.8㎡(16평). 2억 8,000만원, ㎡당 521만원');
    expect(c.querySelector('.deal__tip .deal__key')).toBeNull();
    expect(c.querySelectorAll('.fstack__dot--on')).toHaveLength(1);
    expect(c.querySelector('.deal__fig')!.getAttribute('aria-hidden')).toBe('true');
    expect([...c.querySelectorAll('.fstack__dot')].every((d) => d.getAttribute('tabindex') === '-1')).toBe(true);
    // 점 위에는 숫자를 쓰지 않는다(결정 41).
    expect(texts(c, '.fstack__dot').join('')).toBe('');
  });

  it('★ 가장 최근 점은 그 줄의 맨 뒤에 그린다(겹치면 위에 선다)', () => {
    const { container: c } = render(<ParcelDeals txs={[tx(), tx(), tx()]} />);
    const dots = [...c.querySelectorAll('.fstack__plot .fstack__dot')];
    expect(dots.map((d) => d.classList.contains('fstack__dot--new'))).toEqual([false, false, true]);
  });

  it('★ 서버 상한(100건)은 지분을 넣은 수로 가른다 — 지분이 섞여 「거래 N건」이 100보다 적어도 잘렸다고 적는다', () => {
    const list = (n: number) => Array.from({ length: n }, (_, i) => tx({ is_share: i % 20 === 5 }));
    const { container: c, unmount } = render(<ParcelDeals txs={list(100)} />);
    expect(texts(c, '.deal__sub')[1]).toBe('거래 95건 (일부 몫 포함 최근 100건까지)');
    unmount();
    expect(render(<ParcelDeals txs={list(99)} />).container.querySelector('.deal__cap')).toBeNull();
  });

  it('잘림 말은 섞였을 때만 「일부 몫 포함」 — 지분이 없으면 빼고, 지분뿐이면 화면 단추에도 적는다', () => {
    const list = (is_share: boolean) => Array.from({ length: 100 }, () => tx({ is_share }));
    const { container: c, unmount } = render(<ParcelDeals txs={list(false)} />);
    expect(texts(c, '.deal__sub')[1]).toBe('거래 100건 (최근 100건까지)');
    unmount();
    expect(text(render(<ParcelDeals txs={list(true)} />).container, '.deal__more')).toBe('일부 몫만 판 거래 100건 (최근 100건까지)');
  });

  it('★ ㎡당 값이 없는 거래가 섞이면 몇 건에 점이 없는지 그림 아래에 적는다 · 없으면 그 줄이 없다', () => {
    const note = '㎡당 값이 없는 거래 1건은 점이 없습니다';
    const { container: c, unmount } = render(<ParcelDeals txs={[tx(), tx({ unit_price: null })]} />);
    expect(text(c, '.deal__fig')).toContain(note);
    expect(c.querySelectorAll('.fstack__dot')).toHaveLength(1);
    unmount();
    expect(render(<ParcelDeals txs={[tx()]} />).container.textContent).not.toContain('점이 없습니다');
  });

  it('해마다 묶고 처음 10건 — 나머지 묶음의 첫 해가 앞과 같으면 종이에서 되풀이하지 않는 이름표', () => {
    const { container: c } = render(<ParcelDeals txs={[...Array.from({ length: 12 }, () => tx()), tx({ contract_ym: '202501' })]} />);
    expect(texts(c, '.deal__yr')).toEqual(['2026년', '2026년', '2025년']);
    expect([...c.querySelectorAll('.deal__yr')].map((e) => e.classList.contains('deal__yr--again'))).toEqual([false, true, false]);
    expect(text(c, '.deal__more')).toBe('나머지 3건 보기');
  });

  it('집합이 아닌 거래만 종류를 적는다 · 모르면 모른다고 적는다', () => {
    const { container: c } = render(<ParcelDeals txs={[tx(), tx({ tx_type: '일반' }), tx({ tx_type: null })]} />);
    expect(texts(c, '.deal__s')).toEqual(['200.5㎡(61평)', '200.5㎡(61평) 일반', '200.5㎡(61평) 거래유형 미상']);
  });

  it('㎡당 값이 없으면 문장·설명 줄에서 그 조각을 빼고 「—」로 두고 그림은 안 세운다', () => {
    const { container: c } = render(<ParcelDeals txs={[tx({ unit_price: null, bld_area_m2: null })]} />);
    expect(text(c, '.deal__big + p')).toBe('2층의 값입니다.');
    expect(text(c, '.deal__v')).toBe('㎡당 —');
    expect(c.querySelector('.fstack')).toBeNull();
    // 그림이 없어도 큰 값이 있으니 두 단 그대로(한 단은 지분뿐일 때만).
    expect(c.querySelector('.deal__two')).not.toBeNull();
  });
});

function stats(over: Record<string, Partial<SigunguTxStat>> = {}): SigunguTxStat[] {
  const base: Record<string, [number, number, number, number]> = {
    지하: [10, 975, 1100, 1111],
    '1층': [200, 1475, 2051, 3513],
    '2층': [155, 1118, 1529, 2249],
    '3층이상': [179, 776, 1601, 2212],
    층미상: [352, 649, 1529, 2957],
  };
  return Object.entries(base).map(([floor_band, [n, a, b, d]]) => ({
    floor_band,
    n,
    p25_unit_price: a * 10_000,
    median_unit_price: b * 10_000,
    p75_unit_price: d * 10_000,
    window_from: '202412',
    sigungu_nm: '강남구',
    ...over[floor_band],
  }));
}

const UNDER: SigunguBasementTx[] = [962, 1141, 1111, 1111, 1111, 1111, 854, 453, 1089, 1014].map((u, i) => ({
  floor_no: -1,
  contract_ym: '202607',
  bld_area_m2: 13,
  price_won: 125_000_000,
  unit_price: u * 10_000,
  building_no: i < 7 ? 1 : i < 8 ? 2 : 3,
}));

describe('구 상가의 층마다 단가 칸', () => {
  it('1층 가운데값 크게 · 지상 세 줄 = 막대 + 가운데값 줄 + 값·건수 · 지하 = 점 하나씩 + 범위 + 건물 수', () => {
    const { container: c } = render(<SigunguFloorPrices stats={stats()} basement={UNDER} />);
    expect(text(c, '.deal__q')).toBe('강남구 상가는 층마다 얼마였나요?');
    expect(text(c, '.deal__lead')).toBe('1층 거래 200건의 가운데값');
    expect(text(c, '.deal__big')).toBe('㎡당 2,051만원');
    expect(texts(c, '.fstack__row')).toEqual(['3층 이상1,601만179건', '2층1,529만155건', '1층2,051만200건', '지하453~1,141만건물 3곳, 10건']);
    expect(c.querySelectorAll('.fstack__bar')).toHaveLength(3);
    expect(c.querySelectorAll('.fstack__med')).toHaveLength(3);
    expect(c.querySelectorAll('.fstack__row--earth .fstack__dot')).toHaveLength(10);
    expect(c.textContent).toContain('지하는 건물 3곳의 거래 10건을 점으로 하나씩 찍었습니다. 강남구 전체의 지하 값은 아닙니다.');
    expect(c.textContent).toContain('가운데값은 ㎡당 1,529만원입니다. 2017년부터는 지하층 거래가 층이 빈 채로');
    expect(texts(c, '.deal__sub')).toEqual(['층이 안 적힌 거래 352건']);
    expect(c.textContent).toContain('강남구 상가 거래 896건(2024년 12월 계약분부터, 일부 몫만 판 거래는 뺌). A등급 · 실거래 집계');
  });

  it('★ 지하 가운데값(1,100만)은 낱건이 있든 없든 어디에도 없다 — 못 받으면 건수만', () => {
    for (const b of [UNDER, null, [], UNDER.slice(0, 6)]) {
      const { container: c, unmount } = render(<SigunguFloorPrices stats={stats()} basement={b} />);
      expect(c.textContent).not.toContain('1,100만');
      if (b !== UNDER) {
        // 낱건이 요약표 건수보다 적게 와도(서버 상한) 일부만 찍지 않는다.
        expect(text(c, '.fstack__row--earth')).toBe('지하10건');
        expect(c.textContent).not.toContain('점으로 하나씩');
      }
      unmount();
    }
  });

  it('지하가 0건이면 띠를 지우지 않고 「층이 적힌 지하 거래 없음」', () => {
    const { container: c } = render(<SigunguFloorPrices stats={stats({ 지하: { n: 0, median_unit_price: null } })} basement={null} />);
    expect(text(c, '.fstack__row--earth')).toBe('지하층이 적힌 지하 거래 없음');
  });

  it('5건 미만 지상 층은 「표본 부족」 · 1층이 그러면 큰 값 줄이 없다', () => {
    const { container: c } = render(<SigunguFloorPrices stats={stats({ '1층': { n: 4 } })} basement={null} />);
    expect(text(c, '.fstack__row:nth-child(3)')).toBe('1층표본 부족4건');
    expect(c.querySelector('.deal__big')).toBeNull();
    expect(c.querySelector('.deal__lead')).toBeNull();
    expect(c.textContent).not.toContain('2,051만');
    // 양성 대조 — 5건이면 선다.
    const five = render(<SigunguFloorPrices stats={stats({ '1층': { n: 5 } })} basement={null} />);
    expect(text(five.container, '.deal__big')).toBe('㎡당 2,051만원');
  });

  it('값을 내는 층이 하나도 없으면 막대·눈금 글 없이 줄만', () => {
    const none = Object.fromEntries(['1층', '2층', '3층이상', '층미상', '지하'].map((k) => [k, { n: 2 }]));
    const { container: c } = render(<SigunguFloorPrices stats={stats(none)} basement={null} />);
    expect(c.querySelector('.fstack__bar, .fstack__med, .fstack__axis')).toBeNull();
    expect(texts(c, '.fstack__row')).toHaveLength(4);
    expect(c.textContent).not.toContain('막대는');
  });

  it('땅을 모르는 지하 거래가 섞이면 건물 수를 말하지 않는다', () => {
    const { container: c } = render(<SigunguFloorPrices stats={stats()} basement={UNDER.map((t, i) => (i === 0 ? { ...t, building_no: null } : t))} />);
    expect(text(c, '.fstack__row--earth')).toBe('지하453~1,141만10건');
    expect(c.textContent).toContain('지하는 거래 10건을 점으로');
  });
});
