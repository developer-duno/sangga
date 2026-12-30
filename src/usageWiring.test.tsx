import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { readdirSync, readFileSync } from 'node:fs';
import type { BuildingHit, FloorRow } from './types';

/**
 * 방문 세는 장치가 **누른 자리마다 걸려 있나** — 어느 화면 동작이 어느 낱말을 부르는지만 본다(보내는 규칙은 `lib/usageCount.test.ts`).
 */
const countOnce = vi.hoisted(() => vi.fn());
const countBuildingOpen = vi.hoisted(() => vi.fn());
const feedbackOk = vi.hoisted(() => ({ value: true }));

vi.mock('./lib/usageCount', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./lib/usageCount')>()),
  countOnce,
  countBuildingOpen,
}));
vi.mock('./lib/feedback', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./lib/feedback')>()),
  submitFeedback: () => Promise.resolve(feedbackOk.value),
}));

const BLD = '1168010100100010000_1024110';
const HIT = {
  bld_id: BLD, pnu: '1168010100100010000', bld_nm: '테스트빌딩', road_addr: '서울 강남구 테헤란로 1', bld_cnt_in_pnu: 1,
  floor_cnt: 1, min_floor: 1, max_floor: 1, has_roof: false, total_cnt: 1,
} as BuildingHit;
const FLOOR = {
  bld_id: BLD, pnu: '1168010100100010000', floor_no: 1, floor_label: null, floor_area_m2: 100, floor_area_gross_m2: 110,
  segment_cnt: 1, main_use: '소매점', uses: [], bld_nm: '테스트빌딩', approve_date: '2003-05-14', is_jiphap: true,
  road_addr: '서울 강남구 테헤란로 1', road_contact: null, bld_cnt_in_pnu: 1, store_cnt: 1, stores: [], total_area_m2: 1234.5,
  far: 350.5, bcr: 59.9, parking_cnt: 12,
} as unknown as FloorRow;

function makeQuery(result: { data: unknown; error: unknown }) {
  const q: Record<string, unknown> = {};
  for (const m of ['select', 'eq', 'order', 'limit']) q[m] = () => q;
  q.then = (cb: (r: unknown) => unknown) => Promise.resolve(result).then(cb);
  return q;
}
vi.mock('./lib/supabase', () => ({
  supabase: {
    from: (view: string) => makeQuery({ data: view === 'v_floor_stack' ? [FLOOR] : [], error: null }),
    rpc: (fn: string) => {
      if (fn === 'list_open_sigungu') {
        const row = { sido_code: '11', sido_nm: '서울', sigungu_code: '11680', sigungu_nm: '강남구', building_cnt: 1 };
        return Promise.resolve({ data: [row], error: null });
      }
      if (fn === 'search_buildings') return Promise.resolve({ data: [HIT], error: null });
      if (fn === 'list_building_districts') {
        return Promise.resolve({ data: { covered: true, districts: [], sources: [] }, error: null });
      }
      return Promise.resolve({ data: [], error: null });
    },
  },
}));

const { default: App } = await import('./App');
const { SectionCard } = await import('./components/SectionCard');
const { ShareButton } = await import('./components/ShareButton');
const { FeedbackBox } = await import('./components/FeedbackBox');
const { SECTION_PLAN } = await import('./lib/sectionCards');
const { recordPrinted } = await import('./lib/recentPrintedStore');

const counted = () => countOnce.mock.calls.map((c) => (c as string[]).join('/'));
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }));

beforeEach(() => {
  countOnce.mockClear();
  countBuildingOpen.mockClear();
  feedbackOk.value = true;
  localStorage.clear();
  window.history.replaceState(null, '', '/');
});
afterEach(cleanup);

describe('카드', () => {
  it('접힌 카드를 펼칠 때만 센다 — 접을 때 · 처음부터 펼친 카드는 0', () => {
    render(
      <SectionCard cardKey="pop" plan={{ ...SECTION_PLAN.pop, sources: undefined, defaultOpen: false }} className="x" summary="요약">
        <p>본문</p>
      </SectionCard>,
    );
    expect(counted()).toEqual([]);
    fireEvent.click(screen.getByRole('button'));
    expect(counted()).toEqual(['card_open/pop']);
    fireEvent.click(screen.getByRole('button'));
    expect(counted()).toEqual(['card_open/pop']);
  });

  /* 카드가 남의 열쇠를 달면 에러 없이 딴 카드의 수가 는다. 카드를 새로 붙이거나 옮기면 이 표에 적는다. */
  it('카드마다 제 열쇠를 단다', () => {
    const dir = 'src/components/';
    const used: Record<string, string[]> = {};
    for (const f of readdirSync(dir).filter((n) => n.endsWith('.tsx') && !n.endsWith('.test.tsx'))) {
      const code = readFileSync(dir + f, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
      const keys = [...code.matchAll(/<SectionCard\s+cardKey=(?:"(\w+)"|\{(\w+)\})/g)].map((m) => m[1] ?? `{${m[2]}}`);
      expect(keys.length, f).toBe([...code.matchAll(/<SectionCard\s/g)].length);
      if (keys.length > 0) used[f] = keys;
    }
    expect(used).toEqual({
      'CensusPopSection.tsx': ['pop', 'pop'],
      'EmptySection.tsx': ['{kind}'],
      'FloorGapSection.tsx': ['floorgap'],
      'FloorStack.tsx': ['floors', 'district', 'tx'],
      'HistorySection.tsx': ['history', 'history'],
      'IndustryMixSection.tsx': ['industry', 'industry'],
      'LhNoticeSection.tsx': ['lhNotice'],
      'OpenCloseSection.tsx': ['openclose', 'openclose', 'openclose', 'openclose'],
      'PopSection.tsx': ['pop', 'pop'],
      'RentStatSection.tsx': ['rent', 'rent', 'rent'],
      'SalesSection.tsx': ['sales', 'sales'],
      'TxFlowSection.tsx': ['txFlow'],
    });
  });
});

describe('링크 복사', () => {
  const setClipboard = (writeText: () => Promise<void>) =>
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true, writable: true });

  it('복사에 성공한 뒤에만 센다', async () => {
    setClipboard(() => Promise.reject(new Error('권한 없음')));
    render(<ShareButton url="https://example.com/" />);
    click('링크 복사');
    await screen.findByDisplayValue('https://example.com/');
    expect(counted()).toEqual([]);
    setClipboard(() => Promise.resolve());
    click('링크 복사');
    await screen.findByText('주소를 복사했습니다.');
    expect(counted()).toEqual(['share_copy']);
  });
});

describe('의견', () => {
  async function send() {
    click('의견 보내기');
    fireEvent.click(screen.getByRole('radio', { name: '기타' }));
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '한마디' } });
    click('보내기');
  }

  it('서버가 받았을 때만 센다', async () => {
    feedbackOk.value = false;
    render(<FeedbackBox />);
    await send();
    await screen.findByText(/보내지 못했습니다/);
    expect(counted()).toEqual([]);
    feedbackOk.value = true;
    click('보내기');
    await screen.findByText(/고맙습니다/);
    expect(counted()).toEqual(['feedback_sent']);
  });

  it('숨김 칸을 채운 봇은 안 센다', async () => {
    const { container } = render(<FeedbackBox />);
    click('의견 보내기');
    fireEvent.click(screen.getByRole('radio', { name: '기타' }));
    fireEvent.change(container.querySelector('[name="fb_url_confirm"]')!, { target: { value: 'x' } });
    fireEvent.change(container.querySelector('textarea')!, { target: { value: '한마디' } });
    click('보내기');
    await screen.findByText(/고맙습니다/);
    expect(counted()).toEqual([]);
  });
});

describe('App', () => {
  it('검색 · 건물 고르기 · 인쇄 — 구를 안 고른 검색은 0', async () => {
    localStorage.setItem('sangga.viewerRole', '둘러보기');
    render(<App />);
    fireEvent.click(await screen.findByRole('button', { name: /^서울$/ }));
    const input = screen.getByLabelText('건물명 또는 주소');
    fireEvent.change(input, { target: { value: '테헤란로' } });
    fireEvent.submit(input.closest('form')!);
    expect(counted()).toEqual([]);
    fireEvent.click(await screen.findByRole('button', { name: /^강남구/ }));
    const again = screen.getByLabelText('건물명 또는 주소');
    fireEvent.change(again, { target: { value: '테헤란로' } });
    fireEvent.submit(again.closest('form')!);
    expect(counted()).toEqual(['search']);
    fireEvent.click(await screen.findByRole('button', { name: /테스트빌딩/ }));
    expect(countBuildingOpen.mock.calls).toEqual([[BLD]]);
    const print = vi.fn();
    vi.stubGlobal('print', print);
    fireEvent.click((await screen.findAllByRole('button', { name: /인쇄/ }))[0]);
    expect(counted()).toEqual(['search', 'print']);
    vi.unstubAllGlobals();
  });

  it('중개사가 「최근 뽑은 건물」에서 다시 연 건물도 넘긴다', async () => {
    localStorage.setItem('sangga.viewerRole', '중개사');
    recordPrinted(HIT);
    render(<App />);
    click(/최근 뽑은 건물/);
    click(/테스트빌딩/);
    expect(countBuildingOpen.mock.calls).toEqual([[BLD]]);
  });

  it('링크로 연 건물도 넘긴다 — 되살린 뒤 한 번', async () => {
    window.history.replaceState(null, '', `/?sgg=11680&bld=${BLD}`);
    render(<App />);
    await waitFor(() => expect(countBuildingOpen.mock.calls).toEqual([[BLD]]));
  });

  it('역할 — 고른 뒤 값: 큰 카드 founder · 다시 누르면 clear · 「그냥 둘러보기」는 browse', async () => {
    render(<App />);
    fireEvent.click(document.querySelectorAll('.rolecards__card')[0]);
    const first = counted();
    expect(first).toHaveLength(1);
    expect(first[0]).toMatch(/^role_pick\/(investor|founder|broker)$/);
    fireEvent.click(document.querySelector('.role__chip--on')!);
    expect(counted().slice(1)).toEqual(['role_pick/clear']);
    cleanup();
    countOnce.mockClear();
    localStorage.clear();
    render(<App />);
    fireEvent.click(document.querySelector('.rolecards__browse')!);
    expect(counted()).toEqual(['role_pick/browse']);
  });
});
