import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it, vi } from 'vitest';
import { CACHE_HOME, CACHE_NONE, FETCH_TIMEOUT_MS, HOME_MEMO_MS, RETRY_AFTER_S, type HandlerDeps, type HomeMemo } from './buildingHandler';
import { stampDeploymentId } from './buildingHead';
import { CACHE_HUB, handleHub } from './hubHandler';
import { renderHubHtml, type HubData } from './hubHead';

/*
  구 허브 서버 조각 본체(결정 0043) — 가짜 fetch 로 ⓐ~ⓕ 를 하나씩. 외부 호출 0.
  렌더는 진짜(renderHubHtml) · 가짜는 가장 낮은 fetch 하나뿐.
*/

// ⚠️ jsdom 환경에서 `new URL(상대, import.meta.url)` 은 http://localhost 로 풀린다(실측) → 경로로 계산.
const HOME = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../index.html'), 'utf-8');

const SGG = '11680';
const PNU = '1168010100100010000';
const HUB: HubData = {
  sgg: SGG,
  sido_code: '11',
  sigungu_nm: '강남구',
  buildings: [{ bld_id: `${PNU}_1`, pnu: PNU, bld_nm: '가나 빌딩', road_addr: '서울특별시 강남구 테헤란로 1', bld_cnt: 1 }],
  parcels: {},
};

type Call = { url: string; init?: RequestInit };

function fakeFetch(hub: () => Response | Promise<Response>, home: () => Response | Promise<Response> = () => new Response(HOME)) {
  const calls: Call[] = [];
  const fn: HandlerDeps['fetch'] = async (url, init) => {
    calls.push({ url, init });
    if (url.endsWith('/index.html')) return home();
    if (/\/hub\/\d{5}\.json$/.test(url)) return hub();
    throw new Error(`예상 밖 fetch: ${url}`);
  };
  return { fn, calls };
}

function req(query: string, headers: Record<string, string> = {}, host = 'xn--o39a90bi5t73ggug.com'): Request {
  return new Request(`https://${host}/api/hub${query}`, { headers });
}

async function run(
  query: string,
  hub: () => Response | Promise<Response>,
  opts: { home?: () => Response | Promise<Response>; headers?: Record<string, string>; env?: HandlerDeps['env']; host?: string; homeMemo?: HomeMemo } = {},
) {
  const f = fakeFetch(hub, opts.home);
  const res = await handleHub(req(query, opts.headers, opts.host), { fetch: f.fn, env: opts.env ?? {}, homeMemo: opts.homeMemo });
  return { res, body: await res.text(), calls: f.calls };
}

const okHub = () => new Response(JSON.stringify(HUB));

async function quietly<T>(fn: () => Promise<T>): Promise<{ out: T; logged: unknown[][] }> {
  const err = console.error;
  const logged: unknown[][] = [];
  console.error = (...a: unknown[]) => void logged.push(a);
  try {
    return { out: await fn(), logged };
  } finally {
    console.error = err;
  }
}

describe('handleHub', () => {
  it('ⓕ 정상 — 진짜 렌더 결과 그대로 · 200 · 하루 + 일주일 SWR · html', async () => {
    const { res, body, calls } = await run(`?sgg=${SGG}`, okHub);
    expect(res.status).toBe(200);
    expect(res.headers.get('cache-control')).toBe(CACHE_HUB);
    expect(CACHE_HUB).toBe('public, s-maxage=86400, stale-while-revalidate=604800');
    expect(res.headers.get('content-type')).toBe('text/html; charset=utf-8');
    expect(body).toBe(renderHubHtml(HOME, HUB));
    expect(body).toContain('<h1 class="seo-title">서울 강남구 상가 건물 층별 보기</h1>');
    expect(calls.map((c) => c.url).sort()).toEqual(['https://xn--o39a90bi5t73ggug.com/hub/11680.json', 'https://xn--o39a90bi5t73ggug.com/index.html']);
  });

  it('ⓐ sgg 꼴이 틀리거나 없으면 첫 화면 그대로 · 하루 캐시 · 허브 fetch 0', async () => {
    for (const q of ['', '?sgg=1168', '?sgg=abcde', '?sgg=116800']) {
      const { res, body, calls } = await run(q, okHub);
      expect(res.status, q).toBe(200);
      expect(res.headers.get('cache-control')).toBe(CACHE_HOME);
      expect(body).toBe(HOME);
      expect(calls.filter((c) => c.url.includes('/hub/'))).toEqual([]);
    }
  });

  it('ⓑ 첫 화면 HTML 을 못 받으면 307 /index.html?sgg= · no-store', async () => {
    for (const home of [() => new Response('x', { status: 500 }), () => Promise.reject(new TypeError('network'))]) {
      const { res, body } = await run(`?sgg=${SGG}&x=1`, okHub, { home });
      expect(res.status).toBe(307);
      expect(res.headers.get('location')).toBe('/index.html?sgg=11680');
      expect(res.headers.get('cache-control')).toBe(CACHE_NONE);
      expect(body).toBe('');
    }
  });

  it('ⓒ 허브 파일 404(모르는 구) → 첫 화면 그대로 200 · 하루 캐시', async () => {
    const { res, body } = await run('?sgg=99999', () => new Response('nope', { status: 404 }));
    expect(res.status).toBe(200);
    expect(res.headers.get('cache-control')).toBe(CACHE_HOME);
    expect(res.headers.get('retry-after')).toBeNull();
    expect(body).toBe(HOME);
  });

  it('ⓓ 허브 파일 그 밖 실패(500·401·206·네트워크) → 503 + Retry-After 120 + 첫 화면 · no-store', async () => {
    const fails: (() => Response | Promise<Response>)[] = [
      () => new Response('x', { status: 500 }),
      () => new Response('x', { status: 401 }),
      () => new Response('{}', { status: 206 }),
      () => Promise.reject(new TypeError('network')),
    ];
    for (const hub of fails) {
      const { res, body } = await run(`?sgg=${SGG}`, hub);
      expect(res.status).toBe(503);
      expect(res.headers.get('retry-after')).toBe(RETRY_AFTER_S);
      expect(RETRY_AFTER_S).toBe('120');
      expect(res.headers.get('cache-control')).toBe(CACHE_NONE);
      expect(body).toBe(HOME);
    }
  });

  it('양성 대조 — 404 와 500 은 다르게 간다(404 를 503 으로 뭉치면 잡힌다)', async () => {
    const a = await run(`?sgg=${SGG}`, () => new Response('', { status: 404 }));
    const b = await run(`?sgg=${SGG}`, () => new Response('', { status: 500 }));
    expect([a.res.status, b.res.status]).toEqual([200, 503]);
  });

  it('ⓔ 모양 틀림(JSON 아님 · 다른 구 파일 · 건물 0동) → 첫 화면 200 · no-store · console.error', async () => {
    const bads = [
      () => new Response('not json'),
      () => new Response(JSON.stringify({ ...HUB, sgg: '30140' })),
      () => new Response(JSON.stringify({ ...HUB, buildings: [] })),
      () => new Response('[]'),
    ];
    for (const hub of bads) {
      const { out, logged } = await quietly(() => run(`?sgg=${SGG}`, hub));
      expect(out.res.status).toBe(200);
      expect(out.res.headers.get('cache-control')).toBe(CACHE_NONE);
      expect(out.body).toBe(HOME);
      expect(logged.length).toBe(1);
    }
  });

  it('ⓔ 치환 실패(첫 화면 모양이 바뀜 · 시·도 이름표 없음) → 첫 화면 200 · no-store · console.error', async () => {
    const broken = HOME.replace(/<h1 class="seo-title">[^<]*<\/h1>/, '');
    const a = await quietly(() => run(`?sgg=${SGG}`, okHub, { home: () => new Response(broken) }));
    expect([a.out.res.status, a.out.res.headers.get('cache-control'), a.out.body]).toEqual([200, CACHE_NONE, broken]);
    expect(a.logged.length).toBe(1);
    const odd = { ...HUB, sgg: '99000', sido_code: '99', buildings: [{ ...HUB.buildings[0], bld_id: '9900010100100010000_1', pnu: '9900010100100010000' }] };
    const b = await quietly(() => run('?sgg=99000', () => new Response(JSON.stringify(odd))));
    expect([b.out.res.status, b.out.res.headers.get('cache-control'), b.out.body]).toEqual([200, CACHE_NONE, HOME]);
    expect(b.logged.length).toBe(1);
  });

  it('허용 호스트 — 미리보기 배포는 그 배포에서 · 남의 호스트는 정식 주소 고정(두 fetch 모두)', async () => {
    const env = { VERCEL_URL: 'sangga-abc.vercel.app' };
    const a = await run(`?sgg=${SGG}`, okHub, { env, host: 'sangga-abc.vercel.app' });
    expect(a.calls.map((c) => c.url).sort()).toEqual(['https://sangga-abc.vercel.app/hub/11680.json', 'https://sangga-abc.vercel.app/index.html']);
    const b = await run(`?sgg=${SGG}`, okHub, { env, headers: { 'x-forwarded-host': 'evil.example.com', cookie: 'k=v' } });
    expect(b.calls.map((c) => c.url).sort()).toEqual(['https://xn--o39a90bi5t73ggug.com/hub/11680.json', 'https://xn--o39a90bi5t73ggug.com/index.html']);
    for (const c of b.calls) expect(new Headers(c.init?.headers).get('cookie')).toBeNull();
  });

  it('허용 호스트면 cookie 를 같은 배포의 두 fetch 모두에 · 둘 다 3초 제한', async () => {
    const env = { VERCEL_URL: 'sangga-abc.vercel.app' };
    for (const host of ['xn--o39a90bi5t73ggug.com', 'sangga-one.vercel.app', 'sangga-abc.vercel.app']) {
      const { calls } = await run(`?sgg=${SGG}`, okHub, { headers: { cookie: '_vercel_jwt=abc' }, env, host });
      expect(calls.length, host).toBe(2);
      for (const c of calls) {
        expect(c.url.startsWith(`https://${host}/`), c.url).toBe(true);
        expect(new Headers(c.init?.headers).get('cookie'), c.url).toBe('_vercel_jwt=abc');
        expect(c.init?.signal).toBeInstanceOf(AbortSignal);
      }
    }
    expect(FETCH_TIMEOUT_MS).toBe(3000);
  });

  it('양성 대조 — 남의 호스트면 두 fetch 모두 정식 주소 고정 + cookie 0', async () => {
    for (const headers of [
      { 'x-forwarded-host': 'evil.example.com', cookie: '_vercel_jwt=abc' },
      { 'x-forwarded-host': 'localhost:6379', cookie: '_vercel_jwt=abc' },
    ]) {
      const { calls } = await run(`?sgg=${SGG}`, okHub, { headers });
      expect(calls.length).toBe(2);
      for (const c of calls) {
        expect(c.url.startsWith('https://xn--o39a90bi5t73ggug.com/'), c.url).toBe(true);
        expect(new Headers(c.init?.headers).get('cookie'), c.url).toBeNull();
      }
    }
  });

  it('두 fetch 는 함께 보낸다(허브가 첫 화면을 기다리지 않는다)', async () => {
    const order: string[] = [];
    let releaseHome: (r: Response) => void = () => {};
    const home = () => {
      order.push('home');
      return new Promise<Response>((r) => (releaseHome = r));
    };
    const hub = () => {
      order.push('hub');
      return new Response(JSON.stringify(HUB));
    };
    const f = fakeFetch(hub, home);
    const p = handleHub(req(`?sgg=${SGG}`), { fetch: f.fn, env: {} });
    await new Promise((r) => setTimeout(r, 0));
    expect(order.sort()).toEqual(['home', 'hub']);
    releaseHome(new Response(HOME));
    expect((await p).status).toBe(200);
  });

  it('사람·봇 같은 HTML — User-Agent 로 가르지 않는다', async () => {
    const a = await run(`?sgg=${SGG}`, okHub, { headers: { 'user-agent': 'Googlebot/2.1' } });
    const b = await run(`?sgg=${SGG}`, okHub, { headers: { 'user-agent': 'Mozilla/5.0 (iPhone)' } });
    expect(a.body).toBe(b.body);
  });

  it('api/hub.ts 는 이 본체를 .js 확장자로 부른다', () => {
    const src = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../api/hub.ts'), 'utf-8');
    expect(src).toContain("from '../src/lib/hubHandler.js'");
    expect(src).toContain('handleHub(request, { fetch: globalThis.fetch, env: process.env, homeMemo })');
  });

  it('★ api/hub.ts 가 첫 화면 기억을 넘긴다(결정 0047) — 두 번 불러 /index.html 1번 · 허브 파일은 매번 · 60초 뒤 다시', async () => {
    const calls: string[] = [];
    let t = 5_000_000;
    const home = stampDeploymentId(HOME, 'dpl_now111');
    vi.stubEnv('VERCEL_DEPLOYMENT_ID', 'dpl_now111');
    vi.spyOn(Date, 'now').mockImplementation(() => t);
    vi.stubGlobal('fetch', async (url: string) => {
      calls.push(url);
      return url.endsWith('/index.html') ? new Response(home) : okHub();
    });
    try {
      const { default: api } = await import('../../api/hub');
      const get = async () => (await api.fetch(req(`?sgg=${SGG}`))).text();
      const count = (end: string) => calls.filter((u) => u.endsWith(end)).length;
      const want = renderHubHtml(home, HUB);
      expect([await get(), await get()]).toEqual([want, want]);
      expect([count('/index.html'), count('/hub/11680.json')]).toEqual([1, 2]);
      t += HOME_MEMO_MS;
      expect(await get()).toBe(want);
      expect([count('/index.html'), count('/hub/11680.json')]).toEqual([2, 3]);
    } finally {
      vi.unstubAllGlobals();
      vi.unstubAllEnvs();
      vi.restoreAllMocks();
    }
  });

  it('★ 배포 번호 대조(결정 0047 보완) — 같으면 기억 · 다르면 어느 갈래든 no-store + 오류 한 줄 · 한쪽 없으면 예전 그대로', async () => {
    const NOW = stampDeploymentId(HOME, 'dpl_now111');
    const OLD = stampDeploymentId(HOME, 'dpl_old000');
    const branches: [string, string, () => Response, number, string, number][] = [
      ['ⓐ', '', okHub, 200, CACHE_HOME, 0],
      ['ⓒ', `?sgg=${SGG}`, () => new Response('x', { status: 404 }), 200, CACHE_HOME, 0],
      ['ⓓ', `?sgg=${SGG}`, () => new Response('x', { status: 500 }), 503, CACHE_NONE, 0],
      ['ⓔ', `?sgg=${SGG}`, () => new Response('[]'), 200, CACHE_NONE, 1],
      ['ⓕ', `?sgg=${SGG}`, okHub, 200, CACHE_HUB, 0],
    ];
    const cases: [string, string, string | undefined, boolean, boolean][] = [
      // 이름 · 받은 HTML · 함수의 번호 · 다른 배포인가 · 기억하나
      ['같음', NOW, 'dpl_now111', false, true],
      ['다름', OLD, 'dpl_now111', true, false],
      ['함수 쪽 없음', NOW, undefined, false, false],
      ['HTML 쪽 없음', HOME, 'dpl_now111', false, false],
    ];
    for (const [kase, home, own, other, kept] of cases) {
      for (const [name, query, hub, status, cache, errors] of branches) {
        const homeMemo: HomeMemo = { saved: null };
        const { out, logged } = await quietly(() =>
          run(query, hub, { home: () => new Response(home), env: { VERCEL_DEPLOYMENT_ID: own }, homeMemo }),
        );
        const at = `${kase} ${name}`;
        expect([out.res.status, out.res.headers.get('cache-control')], at).toEqual([status, other ? CACHE_NONE : cache]);
        expect(out.res.headers.get('retry-after'), at).toBe(status === 503 ? RETRY_AFTER_S : null);
        expect(out.body, at).toBe(name === 'ⓕ' ? renderHubHtml(home, HUB) : home);
        expect(homeMemo.saved?.html ?? null, at).toBe(kept ? home : null);
        expect(logged.length, at).toBe(errors + (other ? 1 : 0));
      }
    }
  });
});
