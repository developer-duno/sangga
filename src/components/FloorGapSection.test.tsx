import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup, waitFor } from '@testing-library/react';
import type { BasePrice, FloorRow, RentStat, SigunguTxStat } from '../types';
import type { SidePrefetch } from '../lib/sidePrefetch';

/**
 * 「층별 공표값 나란히」 카드(결정 0036 결정 15 · 물결 1-C2 · 결정 0041). 짝짓기 규칙은 `lib/floorGap.test.ts` 가 덮고,
 * 여기서는 ① 재료 하나가 실패하면 그 칸만 '–' · 셋 다 없으면 카드째 숨김 · 층 0줄도 숨김
 * ② 부동산원은 임대 카드와 **같은 미리 보낸 답**을 받아 RPC 를 더 안 낸다 ③ 접힌 채 시작 · 요약에 값 0.
 */

const responses = {
  rent: { data: null as unknown, error: null as unknown },
  /** 날짜 줄의 신선도 표(`get_data_freshness`) — 기본 null = 옛 시험들 그대로(위 `rent` 답이 간다). 결정 0046 시험만 덮어쓴다. */
  freshness: null as { data: unknown; error: unknown } | null,
};
const rpcCalls: Array<{ fn: string; args: unknown }> = [];

vi.mock('../lib/supabase', () => ({
  supabase: {
    rpc: (fn: string, args?: unknown) => {
      rpcCalls.push({ fn, args });
      if (fn === 'get_data_freshness' && responses.freshness) return Promise.resolve(responses.freshness);
      return Promise.resolve(responses.rent);
    },
  },
}));

const { FloorGapSection } = await import('./FloorGapSection');
const { resetDataFreshnessCache } = await import('../lib/loadDataFreshness');

/**
 * 이 카드가 부른 것만 — 카드 머리 날짜 줄(S3)의 신선도 요청은 뺀다(맨 아래 표와 나눠 쓰는 한 번의 요청이라
 * 이 카드의 질문이 아니다). ⓘ 그 요청은 시험마다 새로 나간다(아래 beforeEach 가 보관을 비운다) — 시험 차례에 기대지 않게.
 */
const cardCalls = () => rpcCalls.filter((c) => c.fn !== 'get_data_freshness');

const PNU = '1168010100100010000';

function floor(floorNo: number): FloorRow {
  return {
    bld_id: `${PNU}_1`,
    pnu: PNU,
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
  };
}

const BASES: BasePrice[] = [{ floor_no: 1, median_price_per_m2: 5_000_000, ho_cnt: 12, notice_date: '2026-01-01' }];
const TX: SigunguTxStat[] = [
  { floor_band: '1층', n: 213, median_unit_price: 3_800_000, p25_unit_price: null, p75_unit_price: null, window_from: '202410', sigungu_nm: '강남구' },
  { floor_band: '2층', n: 9, median_unit_price: 2_500_000, p25_unit_price: null, p75_unit_price: null, window_from: '202410', sigungu_nm: '강남구' },
];
function rent(): RentStat {
  return {
    district_nm: '역삼역',
    rone_region_nm: '서울>강남>테헤란로',
    bld_type: '집합상가',
    quarter: '2026Q2',
    vacancy_rate: 3.5,
    rent_per_m2: 74.6,
    yield_rate: 0.82,
    floor_rent: { '1': 74.6, '2': 50.5 },
  } as RentStat;
}

beforeEach(() => {
  rpcCalls.length = 0;
  resetDataFreshnessCache();
  responses.rent = { data: [rent()], error: null };
  responses.freshness = null;
});
afterEach(() => cleanup());

function cellText(container: HTMLElement, floorNo: number, k: string): string {
  return container.querySelector(`.gap__row[data-floor="${floorNo}"] .gap__cell--${k} .gap__val`)?.textContent ?? '';
}

describe('FloorGapSection', () => {
  it('접힌 채 서고 요약에 값이 없다 · 펼친 본문은 층마다 세 칸', async () => {
    const { container } = render(
      <FloorGapSection floors={[floor(2), floor(1)]} basePrices={BASES} txStats={TX} pnu={PNU} />,
    );
    const toggle = await screen.findByRole('button', { name: /층별 공표값 나란히/ });
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(container.querySelector('.card__summary')?.textContent).toBe(
      '국세청 기준시가 · 구 상가 단가 · 부동산원 임대료 — 층마다 나란히',
    );
    await waitFor(() => expect(cellText(container, 1, 'rent')).toBe('74.6'));
    expect([...container.querySelectorAll('.gap__row')].map((r) => r.getAttribute('data-floor'))).toEqual(['2', '1']);
    expect(cellText(container, 1, 'base')).toBe('500만');
    // 기준시가 칸 작은 글 = 호 수 · 고시일(결정 0041 ㉤ — 내린 밴드 카드에서 옮김).
    expect(
      container.querySelector('.gap__row[data-floor="1"] .gap__cell--base .gap__sub')?.textContent,
    ).toBe(' (호 12개 가운데값 · 2026년 1월 1일 고시)');
    expect(cellText(container, 1, 'tx')).toBe('㎡당 380만');
    expect(cellText(container, 2, 'base')).toBe('–');
    expect(cellText(container, 2, 'tx')).toBe('㎡당 250만');
    expect(container.textContent).toContain('서로 나누거나 비율을 계산하지 않았습니다');
    expect(container.textContent).toContain('세무 기준가격 — 시세가 아닙니다');
    expect(container.textContent).toContain('A등급 · 공식 고시');
    expect(container.textContent).toContain('B등급 · 공식 표본조사');
    // 구 상가 단가는 우리가 센 집계 — 배지 「A등급 · 실거래 집계」 + 발 문구 한 마디(👤 2026-10-18 ③).
    expect(container.querySelector('.gap__head--tx .grade__badge')?.textContent).toBe('A등급 · 실거래 집계');
    expect(container.textContent).toContain('구 단가는 신고된 거래를 우리가 세어 낸 가운데값입니다(상가 거래 기준).');
    // 근거 병기 한 마디(보완 2차 C5 — 옛 꼬리말 약속을 잇는다).
    expect(container.textContent).toContain('칸마다 근거(호 수·표본 수)를 함께 적습니다.');
    expect(container.textContent).not.toMatch(/[%％]/);
  });

  it('★ 기준시가를 아직 안 받은 동안(null · 실패 아님)에는 이유 줄이 없다 — 받고 보니 빈 배열이면 그때 선다(보완 2차 C4)', async () => {
    const { container, rerender } = render(
      <FloorGapSection floors={[floor(1)]} basePrices={null} txStats={TX} pnu={PNU} />,
    );
    await waitFor(() => expect(cellText(container, 1, 'rent')).toBe('74.6'));
    expect(container.querySelector('.gap__head--base')).toBeTruthy();
    expect(container.querySelector('.gap__head-note')).toBeNull();
    expect(container.textContent).not.toContain('상가 기준시가가 없습니다');
    expect(container.textContent).not.toContain('불러오지 못했습니다');
    // 양성 대조 — 같은 자리에 빈 배열이 오면 이유 줄이 선다(위 단언이 선택자 오타로 늘 초록인 것이 아님).
    rerender(<FloorGapSection floors={[floor(1)]} basePrices={[]} txStats={TX} pnu={PNU} />);
    expect(container.querySelector('.gap__head--base .gap__head-note')?.textContent).toBe(
      '이 건물에는 국세청이 고시한 상가 기준시가가 없습니다(오피스텔 호실은 주거 가격이라 싣지 않습니다)',
    );
  });

  it('부동산원 함수가 실패하면 그 칸만 – (카드는 선다)', async () => {
    responses.rent = { data: null, error: { code: 'PGRST202' } };
    const { container } = render(
      <FloorGapSection floors={[floor(1)]} basePrices={BASES} txStats={TX} pnu={PNU} />,
    );
    await screen.findByRole('button', { name: /층별 공표값 나란히/ });
    await waitFor(() => expect(cardCalls()).toHaveLength(1));
    expect(cellText(container, 1, 'rent')).toBe('–');
    expect(cellText(container, 1, 'base')).toBe('500만');
  });

  it('조사 대상 아님이면 그 칸 머리에 임대 카드와 같은 글', async () => {
    responses.rent = { data: [], error: null };
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={BASES} txStats={TX} pnu={PNU} />);
    await waitFor(() =>
      expect(container.querySelector('.gap__head--rent')?.textContent).toContain('부동산원 조사 대상 상권이 아닙니다'),
    );
    expect(cellText(container, 1, 'rent')).toBe('–');
  });

  it('★ 값 든 칸이 하나라도 있으면 선다 — 기준시가만 있어도(결정 0041 E2)', async () => {
    responses.rent = { data: [], error: null };
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={BASES} txStats={null} pnu={PNU} />);
    await screen.findByRole('button', { name: /층별 공표값 나란히/ });
    await waitFor(() => expect(cardCalls()).toHaveLength(1));
    expect(cellText(container, 1, 'base')).toBe('500만');
    expect(cellText(container, 1, 'tx')).toBe('–');
    expect(cellText(container, 1, 'rent')).toBe('–');
  });

  it('★ 구 실거래만 있어도 선다(옛 「둘 이상」 규칙은 결정 0041 로 바뀌었다 · 빈 배열도 null 처럼)', async () => {
    responses.rent = { data: [], error: null };
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={[]} txStats={TX} pnu={PNU} />);
    await waitFor(() => expect(cardCalls()).toHaveLength(1));
    await new Promise((r) => setTimeout(r, 0));
    expect(container.querySelector('.gap')).not.toBeNull();
    expect(cellText(container, 1, 'tx')).toBe('㎡당 380만');
  });

  it('세 재료가 모두 없으면 카드째 숨긴다', async () => {
    responses.rent = { data: null, error: { code: 'PGRST202' } };
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={null} txStats={null} pnu={PNU} />);
    await waitFor(() => expect(cardCalls()).toHaveLength(1));
    expect(container.querySelector('.gap')).toBeNull();
  });

  it('층이 0줄이면 숨긴다', () => {
    const { container } = render(<FloorGapSection floors={[]} basePrices={BASES} txStats={TX} pnu={PNU} />);
    expect(container.querySelector('.gap')).toBeNull();
  });

  it('미리 보낸 답이 있으면 그것을 받고 RPC 를 더 안 낸다(임대 카드와 같은 Promise 를 나눈다)', async () => {
    const shared = Promise.resolve({ data: [rent()], error: null });
    const prefetch: SidePrefetch = { pnu: PNU, results: new Map([['list_rent_stats', shared]]) };
    const { container } = render(
      <FloorGapSection floors={[floor(1)]} basePrices={null} txStats={TX} pnu={PNU} prefetch={prefetch} />,
    );
    await waitFor(() => expect(cellText(container, 1, 'rent')).toBe('74.6'));
    expect(cardCalls()).toHaveLength(0);
  });
});

describe('FloorGapSection — 날짜 줄의 부동산원 조각 (결정 0046)', () => {
  /** 서버 표 — 국세청 · 실거래 · 부동산원(표 전체 최댓값 2026Q3). */
  const row = (src: string, basis_kind: string, basis: string) => ({ src, basis_kind, basis, next_expected: null, cadence: '-' });
  const FRESH = {
    data: [
      row('국세청 기준시가', '고시일', '2026-01-01'),
      row('실거래 (매매)', '계약월', '202610'),
      row('상권 임대 동향 (부동산원)', '분기', '2026Q3'),
    ],
    error: null,
  };
  const srcLine = async (container: HTMLElement) =>
    waitFor(() => {
      const el = container.querySelector('.card__src');
      expect(el).not.toBeNull();
      return el?.textContent;
    });

  it('★ 이 카드가 쓰는 줄(기본 종류의 첫 줄 · 2026Q2)의 분기 — 서버 표가 3분기여도 · 다른 조각은 그대로', async () => {
    responses.freshness = FRESH;
    // 오피스 줄이 3분기여도 이 카드는 집합상가 줄 하나만 쓴다(`pickRentRow`) — 괄호도 없다.
    responses.rent = { data: [rent(), { ...rent(), bld_type: '오피스', quarter: '2026Q3' }], error: null };
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={BASES} txStats={TX} pnu={PNU} />);
    expect(await srcLine(container)).toBe(
      '자료: 국세청 기준시가 2026년 1월 1일 고시 · 국토부 실거래 2026년 10월 계약분까지 (최근 두 달은 신고 중) · 부동산원 2026년 2분기 조사',
    );
  });

  const WITHOUT_RONE =
    '자료: 국세청 기준시가 2026년 1월 1일 고시 · 국토부 실거래 2026년 10월 계약분까지 (최근 두 달은 신고 중)';

  it('★ 층 하나만 부동산원 값이 있어도(다른 층은 –) 날짜 줄의 부동산원 조각은 남는다(#428 검사 🟡3)', async () => {
    responses.freshness = FRESH;
    responses.rent = { data: [{ ...rent(), floor_rent: { '1': 74.6 } }], error: null };
    const { container } = render(
      <FloorGapSection floors={[floor(1), floor(5)]} basePrices={BASES} txStats={TX} pnu={PNU} />,
    );
    await waitFor(() => expect(cellText(container, 1, 'rent')).toBe('74.6'));
    expect(cellText(container, 5, 'rent')).toBe('–');
    expect(await srcLine(container)).toBe(`${WITHOUT_RONE} · 부동산원 2026년 2분기 조사`);
  });

  it('★ 부동산원 줄을 못 받았으면(실패) 부동산원 칸이 전부 – 라 그 조각을 뺀다 — 서버 3분기를 말하지 않는다(#420 검사 🟡3)', async () => {
    responses.freshness = FRESH;
    responses.rent = { data: null, error: { code: 'PGRST202' } };
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={BASES} txStats={TX} pnu={PNU} />);
    await waitFor(() => expect(cardCalls()).toHaveLength(1));
    await new Promise((r) => setTimeout(r, 0));
    expect(await srcLine(container)).toBe(WITHOUT_RONE);
    vi.restoreAllMocks();
  });

  it.each([
    ['조사 대상 아님(빈 답)', () => ({ data: [], error: null })],
    // 줄은 있지만 이 건물 층(1층)에 맞는 층별 값이 없다 — 칸은 전부 – 인데 줄의 분기(2분기)도 말하지 않는다.
    ['이 건물 층에 맞는 층별 값 없음', () => ({ data: [{ ...rent(), floor_rent: { '5': 30.1 } }], error: null })],
  ])('★ %s → 부동산원 칸이 전부 – 면 날짜 줄에서 부동산원 조각을 뺀다', async (_name, answer) => {
    responses.freshness = FRESH;
    responses.rent = answer();
    const { container } = render(<FloorGapSection floors={[floor(1)]} basePrices={BASES} txStats={TX} pnu={PNU} />);
    await waitFor(() => expect(cardCalls()).toHaveLength(1));
    await new Promise((r) => setTimeout(r, 0)); // 부동산원 답을 받은 뒤의 화면을 본다(받기 전에도 칸은 – 다)
    expect(await srcLine(container)).toBe(WITHOUT_RONE);
    expect(cellText(container, 1, 'rent')).toBe('–');
  });
});
