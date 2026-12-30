import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { OLD_SITE_HOST, SITE_HOST } from './buildingHandler';

/**
 * 방문 세는 장치(결정 0048 물결 2).
 *
 * ⓘ supabase 를 흉내 내지 않는다 — 진짜 클라이언트에 `fetch` 만 갈아 끼워 **실제로 나간 요청 수**를 센다. `.then` 을 빠뜨리면
 *   supabase-js 는 요청을 안 보내므로(에러도 없다) 함수 호출만 세는 시험은 그 사고를 못 본다.
 * ⓘ 모듈이 들여오는 순간 일을 하므로 시험마다 새로 들여온다. 호스트·주소는 가짜 `window` 로 준다(jsdom 은 호스트를 못 바꾼다).
 */
const fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
const BLD_A = '1168010100100010000_1';
const BLD_B = '1168010100100020000_2';
const BLD_C = '1168010100100030000_3';

type Opts = {
  host?: string;
  search?: string;
  webdriver?: boolean;
  /** 탐색 종류. `null` = 값을 못 읽는 브라우저. */
  nav?: string | null;
  phone?: boolean;
  storage?: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
};

/** 새 화면 하나를 연다 — 모듈과, 사람 몸짓을 흉내 내는 손을 돌려준다. */
async function open(o: Opts = {}) {
  vi.resetModules();
  const listeners = new Map<string, (e: unknown) => void>();
  vi.stubGlobal('window', {
    location: { host: o.host ?? SITE_HOST, search: o.search ?? '' },
    localStorage: o.storage ?? localStorage,
    addEventListener: (type: string, f: (e: unknown) => void) => listeners.set(type, f),
    matchMedia: () => ({ matches: o.phone ?? false }),
  });
  vi.stubGlobal('navigator', { webdriver: o.webdriver ?? false });
  vi.stubGlobal('performance', { getEntriesByType: () => (o.nav === null ? [] : [{ type: o.nav ?? 'navigate' }]) });
  const m = await import('./usageCount');
  return {
    ...m,
    listeners,
    gesture: (type = 'pointerdown', isTrusted = true) => listeners.get(type)?.({ isTrusted }),
  };
}

/** 지금까지 실제로 나간 요청의 내용(사건·세부만 짧게). 클라이언트가 열쇠를 읽느라 한두 박자 늦게 보내므로 기다렸다 센다. */
async function sentNow() {
  await new Promise((r) => setTimeout(r, 20));
  return fetchMock.mock.calls.map(([, init]) => {
    const b = JSON.parse(String(init.body)) as Record<string, string>;
    return `${b.p_event}/${b.p_detail}`;
  });
}

/** 지금까지 나간 것을 다 보낸 뒤 잊는다. */
async function forget() {
  await sentNow();
  fetchMock.mockClear();
}

function at(iso: string) {
  vi.setSystemTime(new Date(iso));
}

beforeEach(() => {
  vi.stubEnv('VITE_SUPABASE_URL', 'https://count-test.supabase.co');
  vi.stubEnv('VITE_SUPABASE_ANON_KEY', 'anon-test');
  vi.useFakeTimers({ toFake: ['Date'] });
  at('2027-01-04T03:00:00Z'); // 한국 낮 12시
  localStorage.clear();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => new Response(null, { status: 204 }));
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
});

describe('usageCount — 무엇이 나가나', () => {
  it('화면이 뜨면 요청이 정확히 1번 — api 스키마의 count_usage 에 정해 둔 낱말만', async () => {
    await open({ search: '?sgg=11680', phone: true });
    expect(await sentNow()).toEqual(['page_open/hub']);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe('https://count-test.supabase.co/rest/v1/rpc/count_usage');
    expect(init.method).toBe('POST');
    expect(new Headers(init.headers).get('content-profile')).toBe('api');
    expect(JSON.parse(String(init.body))).toEqual({
      p_event: 'page_open',
      p_detail: 'hub',
      p_ref: 'direct',
      p_device: 'phone',
      p_visit: 'first',
    });
  });

  it.each([
    ['', 'home'],
    ['?sgg=11680', 'hub'],
    [`?sgg=11680&bld=${BLD_A}`, 'bld'],
    ['?sgg=abc', 'home'],
  ])('첫 주소 "%s" = %s', async (search, entry) => {
    await open({ search });
    expect(await sentNow()).toEqual([`page_open/${entry}`]);
  });

  it.each([
    ['navigate', 'bld'],
    ['reload', 'reload'],
    ['back_forward', 'reload'],
    ['prerender', 'bld'],
    [null, 'bld'],
  ])('건물 주소를 탐색 종류 %s 로 열면 들어온 화면 = %s (몸짓 뒤 사건도 같은 값)', async (nav, entry) => {
    const p = await open({ search: `?sgg=11680&bld=${BLD_A}`, nav });
    p.gesture();
    expect(await sentNow()).toEqual([`page_open/${entry}`, `page_engaged/${entry}`]);
  });

  it('역할 이름과 서버 낱말의 짝', async () => {
    expect((await open()).ROLE_DETAIL).toEqual({ 투자자: 'investor', 창업자: 'founder', 중개사: 'broker' });
  });

  it('사람 몸짓 전에는 page_open 만 · 지어낸 몸짓은 몸짓이 아니다 · 첫 몸짓에 page_engaged 1번', async () => {
    const p = await open();
    p.countOnce('search');
    p.gesture('pointerdown', false);
    p.countOnce('search');
    expect(await sentNow()).toEqual(['page_open/home']);
    p.gesture('wheel');
    p.gesture('keydown');
    expect(await sentNow()).toEqual(['page_open/home', 'page_engaged/home']);
    for (const type of ['pointerdown', 'keydown', 'touchstart', 'wheel']) expect(p.listeners.has(type)).toBe(true);
  });

  it('같은 화면에서 검색 세 번 = 요청 1번 · 갈래 칸은 안 싣는다 · 다른 세부는 따로 센다', async () => {
    const p = await open();
    p.gesture();
    await forget();
    for (let i = 0; i < 3; i += 1) p.countOnce('search');
    p.countOnce('role_pick', 'founder');
    p.countOnce('role_pick', 'clear');
    p.countOnce('role_pick', 'founder');
    expect(await sentNow()).toEqual(['search/-', 'role_pick/founder', 'role_pick/clear']);
    expect(JSON.parse(String(fetchMock.mock.calls[0][1].body))).toEqual({ p_event: 'search', p_detail: '-' });
  });
});

describe('usageCount — 한국 날짜', () => {
  it.each(['America/New_York', 'Asia/Seoul', 'UTC'])('기기 시간대가 %s 여도 한국 자정에 날이 바뀐다', async (tz) => {
    vi.stubEnv('TZ', tz);
    at('2027-01-04T14:59:00Z'); // 한국 1/4 23:59
    const p = await open();
    p.gesture();
    p.countOnce('search');
    await forget();
    p.gesture();
    p.countOnce('search');
    expect(await sentNow()).toEqual([]);
    at('2027-01-04T15:00:00Z'); // 한국 1/5 0:00
    p.gesture();
    p.countOnce('search');
    expect(await sentNow()).toEqual(['page_engaged/home', 'search/-']);
  });

  it('sangga.seen = 처음 온 한국 날짜 · 같은 날은 first · 다음 날부터 return · 날짜는 안 바뀐다', async () => {
    const visit = () => (JSON.parse(String(fetchMock.mock.calls.at(-1)![1].body)) as { p_visit: string }).p_visit;
    at('2027-01-03T15:00:00Z'); // 한국 1/4 0:00 (UTC 로는 1/3)
    await open();
    await sentNow();
    expect(localStorage.getItem('sangga.seen')).toBe('2027-01-04');
    expect(visit()).toBe('first');
    at('2027-01-04T14:00:00Z');
    await open();
    await sentNow();
    expect(visit()).toBe('first');
    at('2027-01-04T15:00:00Z');
    await open();
    await sentNow();
    expect(visit()).toBe('return');
    expect(localStorage.getItem('sangga.seen')).toBe('2027-01-04');
  });
});

describe('usageCount — 건물', () => {
  it('같은 건물만 두 번 열면 first 하나뿐 — 둘째 곳으로 안 센다', async () => {
    const p = await open();
    p.gesture();
    await forget();
    p.countBuildingOpen(BLD_A);
    p.countBuildingOpen(BLD_A);
    expect(await sentNow()).toEqual(['bld_open/first']);
  });

  it('한국 자정을 넘기면 다시 first 부터 — 어제 본 건물도 새로 센다', async () => {
    const p = await open();
    p.gesture();
    p.countBuildingOpen(BLD_A);
    p.countBuildingOpen(BLD_B);
    await forget();
    at('2027-01-04T15:00:00Z'); // 한국 1/5 0:00
    p.countBuildingOpen(BLD_A);
    p.countBuildingOpen(BLD_B);
    expect(await sentNow()).toEqual(['bld_open/first', 'bld_open/second']);
  });

  it('A · A · B · C → first 1 · second 1 · 셋째는 0', async () => {
    const p = await open();
    p.gesture();
    await forget();
    for (const id of [BLD_A, BLD_A, BLD_B, BLD_C, BLD_A]) p.countBuildingOpen(id);
    expect(await sentNow()).toEqual(['bld_open/first', 'bld_open/second']);
  });

  it('링크로 연 건물은 첫 몸짓 때 센다 — 몸짓이 없으면 page_open 만', async () => {
    const p = await open({ search: `?sgg=11680&bld=${BLD_A}` });
    p.countBuildingOpen(BLD_A);
    expect(await sentNow()).toEqual(['page_open/bld']);
    p.gesture();
    p.countBuildingOpen(BLD_A);
    p.countBuildingOpen(BLD_B);
    expect(await sentNow()).toEqual(['page_open/bld', 'page_engaged/bld', 'bld_open/first', 'bld_open/second']);
  });

  it('건물 번호는 어떤 요청에도 안 실린다', async () => {
    const p = await open({ search: `?sgg=11680&bld=${BLD_A}` });
    p.gesture();
    p.countBuildingOpen(BLD_A);
    p.countBuildingOpen(BLD_B);
    expect((await sentNow()).length).toBe(4);
    for (const [url, init] of fetchMock.mock.calls) expect(`${url}${init.body}`).not.toMatch(/11680/);
  });
});

describe('usageCount — 세지 않는 곳', () => {
  it('세는 호스트 = 서버 조각의 정식·옛 정식 호스트', async () => {
    expect((await open()).COUNT_HOSTS).toEqual([SITE_HOST, OLD_SITE_HOST]);
  });

  it('옛 주소에서도 센다', async () => {
    await open({ host: OLD_SITE_HOST });
    expect(await sentNow()).toEqual(['page_open/home']);
  });

  it.each([
    'localhost:5173',
    'localhost:3000',
    'sangga-abc123.vercel.app',
    'sangga-git-feat-x.vercel.app',
    `${OLD_SITE_HOST}.evil.com`,
    `x${OLD_SITE_HOST}`,
    `${SITE_HOST}.`,
    `${SITE_HOST}:8443`,
    `www.${SITE_HOST}`,
    SITE_HOST.toUpperCase(),
  ])('%s → 요청 0 · 표시도 안 남긴다', async (host) => {
    const p = await open({ host });
    p.gesture();
    p.countOnce('search');
    p.countBuildingOpen(BLD_A);
    expect(await sentNow()).toEqual([]);
    expect(localStorage.length).toBe(0);
  });

  it('자동 조종 브라우저 → 0', async () => {
    const p = await open({ webdriver: true });
    p.gesture();
    p.countOnce('search');
    expect(await sentNow()).toEqual([]);
  });

  it('?nocount=1 로 끄면 다음에 와도 0 · ?nocount=0 으로 되켠다', async () => {
    await open({ search: '?nocount=1' });
    await open();
    expect(await sentNow()).toEqual([]);
    expect(localStorage.getItem('sangga.noCount')).toBe('1');
    await open({ search: '?nocount=0' });
    expect(await sentNow()).toEqual(['page_open/home']);
    expect(localStorage.getItem('sangga.noCount')).toBeNull();
  });

  it('강제 열쇠는 개발 빌드 + 자동 조종 + 저장소 표시 셋이 다 맞을 때만', async () => {
    const local = { host: 'localhost:5173' };
    localStorage.setItem('sangga.countForce', '1');
    await open(local);
    expect(await sentNow()).toEqual([]);
    vi.stubEnv('DEV', false);
    await open({ ...local, webdriver: true });
    expect(await sentNow()).toEqual([]);
    vi.stubEnv('DEV', true);
    await open({ ...local, webdriver: true });
    expect(await sentNow()).toEqual(['page_open/home']);
    localStorage.clear();
    fetchMock.mockClear();
    await open({ ...local, webdriver: true });
    expect(await sentNow()).toEqual([]);
  });
});

describe('usageCount — 실패해도 조용하다', () => {
  const boom = () => {
    throw new Error('막힘');
  };

  it('저장소가 막힌 창 → first 로 세고 예외 0 · ?nocount=1 은 그 화면만이라도 따른다', async () => {
    const storage = { getItem: boom, setItem: boom, removeItem: boom };
    const p = await open({ storage });
    p.gesture();
    p.countOnce('search');
    expect(await sentNow()).toEqual(['page_open/home', 'page_engaged/home', 'search/-']);
    expect(JSON.parse(String(fetchMock.mock.calls[0][1].body)).p_visit).toBe('first');
    fetchMock.mockClear();
    await open({ storage, search: '?nocount=1' });
    expect(await sentNow()).toEqual([]);
  });

  it.each([
    ['끊김', async () => Promise.reject(new TypeError('Failed to fetch'))],
    ['500', async () => new Response('{"message":"x"}', { status: 500 })],
    ['던짐', boom],
  ])('요청이 %s 이어도 다시 보내지 않고 예외가 안 샌다', async (_name, answer) => {
    fetchMock.mockImplementation(answer);
    const p = await open();
    p.gesture();
    p.countOnce('search');
    p.countOnce('search');
    expect(await sentNow()).toEqual(['page_open/home', 'page_engaged/home', 'search/-']);
  });
});

describe('usageCount — 들어온 길', () => {
  it.each([
    ['https://www.google.com/', undefined, 'google'],
    ['https://www.google.co.kr/search?q=x', undefined, 'google'],
    ['https://google.evil.com/', undefined, 'other'],
    ['https://search.naver.com/search.naver?query=x', undefined, 'naver'],
    ['https://m.naver.com/', undefined, 'naver'],
    ['https://notnaver.com/', undefined, 'other'],
    ['https://search.daum.net/', undefined, 'other'],
    ['', 'navigate', 'direct'],
    [`https://${SITE_HOST}/?sgg=11680`, 'navigate', 'internal'],
    [`https://${OLD_SITE_HOST}/`, 'navigate', 'internal'],
    ['https://search.naver.com/', 'reload', 'internal'],
    ['https://search.naver.com/', 'back_forward', 'internal'],
    ['엉터리', undefined, 'other'],
  ])('%s · %s → %s', async (referrer, nav, want) => {
    const { refOf } = await open();
    expect(refOf(referrer, nav)).toBe(want);
  });

  it('새로고침으로 뜬 화면은 internal 로 보낸다', async () => {
    await open({ nav: 'reload' });
    await sentNow();
    expect(JSON.parse(String(fetchMock.mock.calls[0][1].body)).p_ref).toBe('internal');
  });
});
