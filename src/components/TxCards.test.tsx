// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render } from '@testing-library/react';
import type { ParcelTransaction, SigunguBasementTx, SigunguTxStat } from '../types';
import { ParcelDeals, SigunguFloorPrices } from './TxCards';

/**
 * 거래 칸 · 구 단가 칸(결정 0051 · 👤 41~43 · 47 · 48). 자리·겹 셈은 `txViz.test.ts`, 실제 크기·색·종이는 E2E 「BX」가 본다.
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

/** 구 값을 못 받은 채의 거래 칸 — 구와 견주는 시험은 `ParcelDeals` 를 직접 부른다. */
const Deals = ({ txs }: { txs: ParcelTransaction[] }) => <ParcelDeals bldCnt={1} txs={txs} stats={null} basement={null} />;

const text = (c: HTMLElement, sel: string) => c.querySelector(sel)?.textContent ?? null;
const texts = (c: HTMLElement, sel: string) => [...c.querySelectorAll(sel)].map((e) => e.textContent);

describe('이 땅 거래 칸', () => {
  it('큰 값 = 가장 최근 거래 · 층·넓이·1㎡ 값 문장 · 목록은 최근 것부터', () => {
    const { container: c } = render(<Deals txs={[tx(), tx({ floor_no: 1, contract_ym: '202607', price_won: 420_000_000, unit_price: 10_370_000, bld_area_m2: 40.49 })]} />);
    expect(text(c, '.deal__lead')).toBe('가장 최근 거래, 2026년 10월');
    // 「2026년 / 10월」로 줄이 갈리지 않게 한 덩이(`.deal__nb` = nowrap).
    expect(text(c, '.deal__lead .deal__nb')).toBe('2026년 10월');
    expect(text(c, '.deal__big')).toBe('11억 2,000만원');
    expect(text(c, '.deal__big + p')).toBe('2층 200.5㎡(61평)의 값입니다. 넓이 1㎡에 559만원이었습니다.');
    // 「1㎡에 / 559만원」으로 갈리지 않게 한 덩이.
    expect(texts(c, '.deal__big + p .deal__nb')).toContain('1㎡에 559만원이었습니다.');
    expect(texts(c, '.deal__li')).toEqual(['10월2층11억 2,000만200.5㎡(61평)1㎡에 559만', '7월1층4억 2,000만40.5㎡(12평)1㎡에 1,037만']);
  });

  it('★ 건물이 한 채인 땅만 「이 건물」 — 둘 이상이거나 몇 채인지 모르면 범례도 문장도 「이 땅」(거래는 땅에 붙어 있다)', () => {
    for (const [bldCnt, place] of [[1, '이 건물'], [2, '이 땅'], [null, '이 땅']] as const) {
      const { container: c, unmount } = render(<ParcelDeals txs={[tx(), tx({ floor_no: 1 })]} stats={null} basement={null} bldCnt={bldCnt} />);
      expect(text(c, '.deal__key li')).toBe(`${place}의 거래 한 건`);
      expect(texts(c, '.deal__say b')).toEqual([`${place} 2층`, `${place} 1층`]);
      expect(c.textContent).not.toContain(place === '이 땅' ? '이 건물' : '이 땅');
      unmount();
    }
  });

  it('★ 쉼표 든 수는 큰 값·줄·문장 어디서나 한 덩이(nowrap) — 사파리 엔진은 「1, / 037만」으로 가른다', () => {
    const { container: c } = render(<Deals txs={[tx({ floor_no: 1, unit_price: 10_370_000 }), tx({ floor_no: 1, contract_ym: '202512', unit_price: 3_360_000 })]} />);
    expect(texts(c, '.deal__big .deal__nb')).toEqual(['2,000만원']);
    expect(texts(c, '.fstack__n .deal__nb')).toEqual(['1,037만']);
    expect(texts(c, '.deal__say .deal__nb')).toEqual(['1㎡에 336만원에서', '1,037만원']);
  });

  it('★ 지분은 큰 값·그림·「거래 N건」에서 빠지고 따로 접힌 묶음에 있다 — 가장 최근이 지분이어도', () => {
    const { container: c } = render(<Deals txs={[tx({ is_share: true, price_won: 110_000_000, floor_no: 20 }), tx(), tx({ contract_ym: '202512' })]} />);
    expect(text(c, '.deal__big')).toBe('11억 2,000만원');
    expect(texts(c, '.fstack__nm')).toEqual(['2층 2건']);
    expect(c.querySelectorAll('.fstack__plot .fstack__dot')).toHaveLength(2);
    expect(texts(c, '.deal__sub:not(.deal__sub--print)')).toEqual(['층마다 1㎡에 얼마였나요?', '거래 2건, 최근 것부터']);
    expect(texts(c, '.deal__more')).toEqual(['일부 몫만 판 거래 1건', '이 값은 어디서 왔나요?']);
    const box = document.getElementById(c.querySelector('.deal__more')!.getAttribute('aria-controls')!)!;
    // 접혀 있어도 DOM 에는 있다(종이) — 화면에서만 숨는 이름표.
    expect(box.className).toBe('list__folded');
    expect(box.textContent).toContain('1억 1,000만');
    expect(box.textContent).toContain('한 가게를 여럿이 나눠 가진 몫만 판 거래입니다. 값이 낮게 나와 층 그림에서는 뺐습니다.');
    fireEvent.click(c.querySelector('.deal__more')!);
    expect(box.className).toBe('');
  });

  it('지분뿐인 건물 — 큰 값·그림 없이 지분 묶음이 펼친 채 서고 「층 그림」을 말하지 않는다 · 넓은 화면에서도 한 단', () => {
    const { container: c } = render(<Deals txs={[tx({ is_share: true })]} />);
    expect(c.querySelector('.deal__big')).toBeNull();
    expect(c.querySelector('.fstack')).toBeNull();
    expect(c.querySelector('.deal__more')!.getAttribute('aria-expanded')).toBe('true');
    expect(c.querySelector('.list__folded .deal__li')).toBeNull();
    expect(c.textContent).toContain('값이 낮게 나옵니다.');
    expect(c.textContent).not.toContain('층 그림');
    expect(c.querySelector('.deal__two, .deal__stick')).toBeNull();
  });

  it('★ 가장 최근 거래만 노란 큰 점 · 층 모름은 빈 점 · 점과 막대는 낭독기에서 빼고 줄의 글만 읽힌다', () => {
    const { container: c } = render(<Deals txs={[tx(), tx({ floor_no: 5, contract_ym: '202503', unit_price: 5_210_000 }), tx({ floor_no: null, contract_ym: '202501' })]} />);
    expect(c.querySelectorAll('.fstack__plot .fstack__dot--new')).toHaveLength(1);
    expect(texts(c, '.fstack__row')).toEqual(['5층 1건521만', '2층 1건559만', '층 모름 1건559만']);
    expect(c.querySelector('.fstack__plot .fstack__dot--new')!.closest('.fstack__row')!.textContent).toBe('2층 1건559만');
    expect(c.querySelector('.fstack__row--unknown .fstack__dot--hollow')).not.toBeNull();
    expect([...c.querySelectorAll('.fstack__plot')].every((e) => e.getAttribute('aria-hidden') === 'true')).toBe(true);
    // 점 위에는 숫자를 쓰지 않는다(결정 41) · 점은 누르는 것이 아니다(👤 48).
    expect(texts(c, '.fstack__dot').join('')).toBe('');
    expect(c.querySelector('button.fstack__dot')).toBeNull();
    expect(texts(c, '.deal__key li')).toEqual(['이 건물의 거래 한 건', '가장 최근 거래']);
  });

  it('★ 층을 누르면 문장과 목록이 그 층만 · 다시 누르거나 「모든 층 보기」면 전부 · 처음엔 아무것도 안 눌린 채 가장 최근 거래의 층 문장', () => {
    const { container: c } = render(
      <Deals txs={[tx(), tx({ floor_no: 1, unit_price: 3_360_000 }), tx({ floor_no: 1, unit_price: 10_370_000 }), tx({ floor_no: null, unit_price: 6_000_000 })]} />,
    );
    const row = (name: string) => [...c.querySelectorAll<HTMLElement>('button.fstack__row')].find((b) => b.textContent!.startsWith(name))!;
    const on = () => [...c.querySelectorAll('button.fstack__row[aria-pressed="true"]')].map((b) => b.textContent!.split(' ')[0]);
    const say = () => texts(c, '.deal__say > p:not(.deal__say-off)');
    const seen = () => [...c.querySelectorAll('.deal__li')].filter((e) => !e.closest('.list__folded')).map((e) => e.querySelector('.deal__f')!.textContent);
    const title = () => [...c.querySelectorAll('.deal__lh')].filter((e) => !e.closest('.list__folded')).map((e) => e.textContent);
    expect(on()).toEqual([]);
    expect(say()).toEqual(['이 건물 2층 거래는 1건이고, 1㎡에 559만원이었습니다.']);
    expect(title()).toEqual(['거래 4건, 최근 것부터']);

    fireEvent.click(row('1층'));
    expect(on()).toEqual(['1층']);
    expect(say()).toEqual(['이 건물 1층 거래는 2건이고, 1㎡에 336만원에서 1,037만원 사이였습니다.']);
    expect(title()).toEqual(['1층 거래 2건모든 층 보기']);
    expect(seen()).toEqual(['1층', '1층']);
    // 종이에는 전부 — 고른 동안에도 전체 목록이 DOM 에 있다(고른 층만 모은 쪽은 `.deal__some` — 종이에서 뺀다).
    expect([...c.querySelectorAll('.deal__li')].filter((e) => !e.closest('.deal__some'))).toHaveLength(4);

    fireEvent.click(row('1층'));
    expect(on()).toEqual([]);
    expect(seen()).toHaveLength(4);

    fireEvent.click(row('층 모름'));
    expect(on()).toEqual(['층']);
    expect(seen()).toEqual(['층 모름']);
    fireEvent.click(c.querySelector('.deal__all')!);
    expect(on()).toEqual([]);
    expect(seen()).toHaveLength(4);
    expect(c.querySelector('.deal__some, .deal__all')).toBeNull();
    // 누른 단추가 사라지므로 초점은 목록 제목으로.
    expect(document.activeElement?.textContent).toBe('거래 4건, 최근 것부터');
  });

  it('고른 층도 처음 10건 + 나머지 접기 · 층을 바꾸면 접힌 채로 다시 선다', () => {
    const { container: c } = render(<Deals txs={[...Array.from({ length: 12 }, () => tx({ floor_no: 1 })), ...Array.from({ length: 11 }, () => tx())]} />);
    const more = () => text(c, '.deal__some .deal__more');
    fireEvent.click(c.querySelectorAll('button.fstack__row')[1]);
    expect(more()).toBe('나머지 2건 보기');
    fireEvent.click(c.querySelector('.deal__some .deal__more')!);
    fireEvent.click(c.querySelectorAll('button.fstack__row')[0]);
    expect(more()).toBe('나머지 1건 보기');
    expect(c.querySelector('.deal__some .deal__more')!.getAttribute('aria-expanded')).toBe('false');
  });

  it('★ 구 값이 오면 막대와 견줄 문장이 붙고, 구 단가 칸은 접혀서 이 칸 안에 그대로 든다', () => {
    const { container: c } = render(<ParcelDeals bldCnt={1} txs={[tx({ floor_no: 1, unit_price: 10_000_000 }), tx({ floor_no: -1 })]} stats={stats()} basement={UNDER} />);
    const fig = c.querySelector<HTMLElement>('.deal__fig')!;
    expect(fig.querySelectorAll('.fstack__plot .fstack__bar')).toHaveLength(1);
    expect(texts(fig, '.deal__key li')[2]).toBe('강남구 같은 층 상가 거래의 절반이 모인 곳(3층부터는 한데 묶음)');
    expect(texts(fig, '.deal__say > p')).toEqual([
      '이 건물 1층 거래는 1건이고, 1㎡에 1,000만원이었습니다. 강남구의 1층 상가 거래 200건은 절반이 1㎡에 1,475만원에서 3,513만원 사이였습니다.',
      '이 건물 지하 1층 거래는 1건이고, 1㎡에 559만원이었습니다. 강남구 지하 거래 10건은 건물 3곳에서만 나와 견줄 값을 적지 않습니다.',
    ]);
    const gu = [...c.querySelectorAll('.deal__more')].find((b) => b.textContent === '강남구 상가 전체의 층별 값')!;
    expect(gu.getAttribute('aria-expanded')).toBe('false');
    const box = document.getElementById(gu.getAttribute('aria-controls')!)!;
    expect(box.className).toBe('list__folded');
    expect(text(box, '.deal__q')).toBe('강남구 상가는 층마다 얼마였나요?');
    expect(box.querySelectorAll('.fstack__row--earth .fstack__dot')).toHaveLength(10);
  });

  it('막대가 하나도 없으면 범례의 막대 줄도 없다 · 지분뿐이면 구 칸을 품지 않는다', () => {
    const { container: c, unmount } = render(<ParcelDeals bldCnt={1} txs={[tx({ floor_no: -1 })]} stats={stats()} basement={UNDER} />);
    expect(texts(c, '.deal__fig .deal__key li')).toEqual(['이 건물의 거래 한 건', '가장 최근 거래']);
    unmount();
    const only = render(<ParcelDeals bldCnt={1} txs={[tx({ is_share: true })]} stats={stats()} basement={UNDER} />).container;
    expect(only.textContent).not.toContain('상가 전체의 층별 값');
    expect(only.querySelector('.fstack')).toBeNull();
  });

  it('★ 출처와 A등급은 접힘 밖에 늘 보이고, 긴 설명만 접힌다', () => {
    const { container: c } = render(<Deals txs={[tx()]} />);
    const src = [...c.querySelectorAll('.deal__src')].filter((e) => !e.closest('.list__folded')).map((e) => e.textContent);
    expect(src).toEqual(['국토교통부 실거래가. A등급(신고된 값 그대로)']);
    expect(text(c, '.list__folded .deal__src')).toContain('2024년 1월 계약분부터 보입니다.');
  });

  it('★ 막대가 서면 접힘 밖에 막대의 근거(어느 거래 · 언제부터 · 등급)가 따로 선다 — 구 값이 와도 막대가 없으면 안 선다', () => {
    const open = (c: HTMLElement) => [...c.querySelectorAll('.deal__src')].filter((e) => !e.closest('.list__folded')).map((e) => e.textContent);
    const bar = render(<ParcelDeals bldCnt={2} txs={[tx({ floor_no: 1 })]} stats={stats()} basement={UNDER} />);
    expect(open(bar.container)).toEqual([
      '점은 이 땅에서 신고된 거래입니다. 국토교통부 실거래가. A등급(신고된 값 그대로)',
      '막대는 강남구 상가 거래입니다(2024년 12월 계약분부터). A등급 · 실거래 집계',
    ]);
    bar.unmount();
    // 지하와 층 모름에는 막대가 없다.
    const none = render(<ParcelDeals bldCnt={2} txs={[tx({ floor_no: -1 }), tx({ floor_no: null })]} stats={stats()} basement={UNDER} />);
    expect(open(none.container)).toEqual(['국토교통부 실거래가. A등급(신고된 값 그대로)']);
  });

  it('★ 지하 낱건이 일부만 왔으면 건물 수를 말하지 않는다', () => {
    const say = (basement: typeof UNDER) => render(<ParcelDeals bldCnt={1} txs={[tx({ floor_no: -1 })]} stats={stats()} basement={basement} />).container.querySelector('.deal__say')!.textContent;
    expect(say(UNDER)).toContain('강남구 지하 거래 10건은 건물 3곳에서만 나와');
    expect(say(UNDER.slice(1))).toContain('강남구에서 층이 적힌 지하 거래는 10건입니다.');
  });

  it('★ 고른 층의 문장은 낭독기가 읽어 준다(aria-live) · 층 모름은 「…에서 층이 안 적힌 거래」', () => {
    const { container: c } = render(<Deals txs={[tx({ floor_no: null })]} />);
    expect(c.querySelector('.deal__say')!.getAttribute('aria-live')).toBe('polite');
    expect(text(c, '.deal__say b')).toBe('이 건물에서 층이 안 적힌');
    expect(text(c, '.deal__say p')).toBe('이 건물에서 층이 안 적힌 거래는 1건이고, 1㎡에 559만원이었습니다. 신고 자료에 층이 비어 있어 견줄 층이 없습니다.');
  });

  it('★ 가장 최근 점은 그 줄의 맨 뒤에 그린다(겹치면 위에 선다)', () => {
    const { container: c } = render(<Deals txs={[tx(), tx(), tx()]} />);
    const dots = [...c.querySelectorAll('.fstack__plot .fstack__dot')];
    expect(dots.map((d) => d.classList.contains('fstack__dot--new'))).toEqual([false, false, true]);
  });

  it('★ 서버 상한(100건)은 지분을 넣은 수로 가른다 — 지분이 섞여 「거래 N건」이 100보다 적어도 잘렸다고 적는다', () => {
    const list = (n: number) => Array.from({ length: n }, (_, i) => tx({ is_share: i % 20 === 5 }));
    const { container: c, unmount } = render(<Deals txs={list(100)} />);
    expect(texts(c, '.deal__sub')[1]).toBe('거래 95건, 최근 것부터 (일부 몫 포함 최근 100건까지)');
    // 끊긴 목록에서 센 수를 「이 건물 거래의 수」로 말하지 않는다.
    expect(text(c, '.deal__say > p')).toContain('이 건물 2층 거래는 최근 100건 안에 95건이고,');
    fireEvent.click(c.querySelector('button.fstack__row')!);
    expect(text(c, '.deal__some .deal__sub')).toBe('2층 거래, 최근 100건 안에 95건');
    unmount();
    expect(render(<Deals txs={list(99)} />).container.querySelector('.deal__cap')).toBeNull();
  });

  it('잘림 말은 섞였을 때만 「일부 몫 포함」 — 지분이 없으면 빼고, 지분뿐이면 화면 단추에도 적는다', () => {
    const list = (is_share: boolean) => Array.from({ length: 100 }, () => tx({ is_share }));
    const { container: c, unmount } = render(<Deals txs={list(false)} />);
    expect(texts(c, '.deal__sub')[1]).toBe('거래 100건, 최근 것부터 (최근 100건까지)');
    unmount();
    expect(text(render(<Deals txs={list(true)} />).container, '.deal__more')).toBe('일부 몫만 판 거래 100건 (최근 100건까지)');
  });

  it('★ 1㎡ 값이 없는 거래가 섞이면 몇 건에 점이 없는지 그림 아래에 적는다 · 없으면 그 줄이 없다', () => {
    const note = '1㎡ 값이 없는 거래 1건은 점이 없습니다';
    const { container: c, unmount } = render(<Deals txs={[tx(), tx({ unit_price: null })]} />);
    expect(text(c, '.deal__fig')).toContain(note);
    expect(c.querySelectorAll('.fstack__plot .fstack__dot')).toHaveLength(1);
    unmount();
    expect(render(<Deals txs={[tx()]} />).container.textContent).not.toContain('점이 없습니다');
  });

  it('해마다 묶고 처음 10건 — 나머지 묶음의 첫 해가 앞과 같으면 종이에서 되풀이하지 않는 이름표', () => {
    const { container: c } = render(<Deals txs={[...Array.from({ length: 12 }, () => tx()), tx({ contract_ym: '202501' })]} />);
    expect(texts(c, '.deal__yr')).toEqual(['2026년', '2026년', '2025년']);
    expect([...c.querySelectorAll('.deal__yr')].map((e) => e.classList.contains('deal__yr--again'))).toEqual([false, true, false]);
    expect(text(c, '.deal__more')).toBe('나머지 3건 보기');
  });

  it('집합이 아닌 거래만 종류를 적는다 · 모르면 모른다고 적는다', () => {
    const { container: c } = render(<Deals txs={[tx(), tx({ tx_type: '일반' }), tx({ tx_type: null })]} />);
    expect(texts(c, '.deal__s')).toEqual(['200.5㎡(61평)', '200.5㎡(61평) 일반', '200.5㎡(61평) 거래유형 미상']);
  });

  it('1㎡ 값이 없으면 문장에서 그 조각을 빼고 「—」로 두고 그림은 안 세운다', () => {
    const { container: c } = render(<Deals txs={[tx({ unit_price: null, bld_area_m2: null })]} />);
    expect(text(c, '.deal__big + p')).toBe('2층의 값입니다.');
    expect(text(c, '.deal__v')).toBe('1㎡에 —');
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
    expect(text(c, '.deal__big')).toBe('1㎡에 2,051만원');
    expect(texts(c, '.fstack__row')).toEqual(['3층 이상1,601만179건', '2층1,529만155건', '1층2,051만200건', '지하453~1,141만건물 3곳, 10건']);
    expect(c.querySelectorAll('.fstack__bar')).toHaveLength(3);
    expect(c.querySelectorAll('.fstack__med')).toHaveLength(3);
    expect(c.querySelectorAll('.fstack__row--earth .fstack__dot')).toHaveLength(10);
    expect(c.textContent).toContain('지하는 건물 3곳의 거래 10건을 점으로 하나씩 찍었습니다. 강남구 전체의 지하 값은 아닙니다.');
    expect(c.textContent).toContain('가운데값은 1㎡에 1,529만원입니다. 2017년부터는 지하층 거래가 층이 빈 채로');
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
    expect(text(five.container, '.deal__big')).toBe('1㎡에 2,051만원');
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
