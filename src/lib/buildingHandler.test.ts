import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it, vi } from 'vitest';
import { SITE_ORIGIN, stampDeploymentId, withNoindex, type BuildingRow } from './buildingHead';
import {
  CACHE_BUILDING,
  CACHE_HOME,
  CACHE_NONE,
  CACHE_NOT_FOUND,
  CACHE_PARTIAL,
  FETCH_TIMEOUT_MS,
  HOME_MEMO_MS,
  RETRY_AFTER_S,
  handleBuilding,
  homeSource,
  OLD_SITE_HOST,
  SITE_HOST,
  type HandlerDeps,
  type HomeMemo,
} from './buildingHandler';

/*
  서버 조각 본체(결정 0037) — 가짜 fetch 로 ⓐ~ⓔ 를 하나씩. 외부 호출 0.
*/

// ⚠️ jsdom 환경에서 `new URL(상대, import.meta.url)` 은 http://localhost 로 풀린다(실측) → 경로로 계산.
const HOME = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), '../../index.html'), 'utf-8');

const PNU = '1168010600109420015';
const BLD = `${PNU}_10241100257870`;
const ENV = { VITE_SUPABASE_URL: 'https://example.supabase.co/', VITE_SUPABASE_ANON_KEY: 'anon-test' };

function rows(name: string | null): BuildingRow[] {
  return [1, 2, -1].map((n) => ({
    bld_id: BLD,
    pnu: PNU,
    floor_no: n,
    floor_label: null,
    segment_cnt: 1,
    main_use: '업무시설',
    uses: [{ use: '업무시설' }],
    bld_nm: name,
    road_addr: '서울특별시 강남구 테헤란로 1',
  }));
}

type Call = { url: string; init?: RequestInit };

function fakeFetch(db: () => Response | Promise<Response>, home: () => Response = () => new Response(HOME)) {
  const calls: Call[] = [];
  const fn: HandlerDeps['fetch'] = async (url, init) => {
    calls.push({ url, init });
    if (url.endsWith('/index.html')) return home();
    return db();
  };
  return { fn, calls };
}

function req(query: string, headers: Record<string, string> = {}): Request {
  return new Request(`https://xn--o39a90bi5t73ggug.com/api/building${query}`, { headers });
}

async function run(query: string, db: () => Response | Promise<Response>, env: HandlerDeps['env'] = ENV) {
  const f = fakeFetch(db);
  const res = await handleBuilding(req(query), { fetch: f.fn, env });
  return { res, body: await res.text(), calls: f.calls };
}

function title(body: string): string {
  return new DOMParser().parseFromString(body, 'text/html').title;
}

const HOME_TITLE = title(HOME);

/** 이 함수의 배포 번호 · 그 번호가 심긴 첫 화면(빌드가 만드는 꼴). */
const DPL = 'dpl_now111';
const MARK = '<meta name="deployment-id" content="dpl_now111" />';
const STAMPED = stampDeploymentId(HOME, DPL);

describe('handleBuilding', () => {
  it('ⓐ bld 가 없거나 꼴이 틀리면 첫 화면 그대로 · 하루 캐시 · DB 호출 0', async () => {
    for (const q of ['', '?sgg=11680', `?bld=${PNU}`, '?bld=abc']) {
      const { res, body, calls } = await run(q, () => new Response('[]'));
      expect(res.status, q).toBe(200);
      expect(res.headers.get('cache-control')).toBe(CACHE_HOME);
      expect(res.headers.get('content-type')).toBe('text/html; charset=utf-8');
      expect(body).toBe(HOME);
      expect(calls.filter((c) => c.url.includes('/rest/v1/'))).toEqual([]);
    }
  });

  it('ⓑ 환경변수가 없으면 503 + Retry-After + 첫 화면 · no-store · 오류 한 줄 · DB 호출 0', async () => {
    const err = console.error;
    const logged: unknown[][] = [];
    console.error = (...a: unknown[]) => void logged.push(a);
    try {
      for (const env of [{}, { VITE_SUPABASE_URL: ENV.VITE_SUPABASE_URL }, { VITE_SUPABASE_ANON_KEY: 'k' }]) {
        const { res, body, calls } = await run(`?sgg=11680&bld=${BLD}`, () => new Response('[]'), env);
        expect(res.status).toBe(503);
        expect(res.headers.get('retry-after')).toBe(RETRY_AFTER_S);
        expect(res.headers.get('cache-control')).toBe(CACHE_NONE);
        expect(body).toBe(HOME);
        expect(calls.filter((c) => c.url.includes('/rest/v1/'))).toEqual([]);
      }
    } finally {
      console.error = err;
    }
    expect(logged.length).toBe(3);
  });

  it('ⓑ Supabase 가 200 이 아니거나 · 네트워크 실패 · 배열 아님이면 503 + Retry-After + 첫 화면 · no-store', async () => {
    const fails: (() => Response | Promise<Response>)[] = [
      () => new Response('{"message":"x"}', { status: 500 }),
      () => new Response('[]', { status: 206 }),
      () => Promise.reject(new TypeError('network')),
      () => new Response('{"a":1}'),
      () => new Response('not json'),
    ];
    for (const db of fails) {
      const { res, body } = await run(`?bld=${BLD}`, db);
      expect(res.status).toBe(503);
      expect(res.headers.get('retry-after')).toBe(RETRY_AFTER_S);
      expect(res.headers.get('cache-control')).toBe(CACHE_NONE);
      expect(res.headers.get('content-type')).toBe('text/html; charset=utf-8');
      expect(body).toBe(HOME);
    }
  });

  it('ⓒ 행이 0 이면 404 + noindex 한 줄 · 10분 캐시', async () => {
    const { res, body } = await run(`?bld=${BLD}`, () => new Response('[]'));
    expect(res.status).toBe(404);
    expect(res.headers.get('cache-control')).toBe(CACHE_NOT_FOUND);
    expect(res.headers.get('content-type')).toBe('text/html; charset=utf-8');
    expect(body.split('<meta name="robots" content="noindex" />').length - 1).toBe(1);
    expect(body.indexOf('noindex')).toBeLessThan(body.indexOf('</head>'));
    expect(title(body)).toBe(HOME_TITLE);
    expect(body.replace(/\r?\n[ \t]*<meta name="robots" content="noindex" \/>/, '')).toBe(HOME);
  });

  it('noindex 줄은 LF·CRLF 어느 쪽 HTML 이든 그 줄바꿈을 따른다', () => {
    const lf = HOME.replace(/\r\n/g, '\n');
    const crlf = lf.replace(/\n/g, '\r\n');
    expect(withNoindex(lf)).toContain('\n    <meta name="robots" content="noindex" />\n  </head>');
    expect(withNoindex(lf)).not.toContain('\r');
    expect(withNoindex(crlf)).toContain('\r\n    <meta name="robots" content="noindex" />\r\n  </head>');
    expect(withNoindex('<head></head>')).toBe('<head><meta name="robots" content="noindex" /></head>');
  });

  it('ⓓ 이름이 없으면 첫 화면 그대로 · 하루 캐시', async () => {
    const { res, body } = await run(`?bld=${BLD}`, () => new Response(JSON.stringify(rows(null))));
    expect(res.status).toBe(200);
    expect(res.headers.get('cache-control')).toBe(CACHE_HOME);
    expect(body).toBe(HOME);
  });

  it('ⓔ 이름이 있으면 그 건물의 HTML · 하루 캐시 + stale-while-revalidate', async () => {
    const { res, body, calls } = await run(`?sgg=11680&bld=${BLD}`, () => new Response(JSON.stringify(rows('테헤란빌딩'))));
    expect(res.status).toBe(200);
    expect(res.headers.get('cache-control')).toBe(CACHE_BUILDING);
    expect(res.headers.get('content-type')).toBe('text/html; charset=utf-8');
    expect(title(body)).toBe('테헤란빌딩 — 강남구 테헤란로 1 | 그상가얼마');
    expect(body).toContain(`?sgg=11680&amp;bld=${BLD}"`);

    // Supabase 요청 모양 — 화면과 같은 뷰 · api 스키마 · 공개키 · 시간 제한.
    const db = calls.find((c) => c.url.includes('/rest/v1/'))!;
    expect(db.url).toBe(
      'https://example.supabase.co/rest/v1/v_floor_stack' +
        `?bld_id=eq.${BLD}&select=bld_id,pnu,floor_no,floor_label,segment_cnt,main_use,uses,bld_nm,road_addr,bld_cnt_in_pnu` +
        '&order=floor_no.asc.nullslast',
    );
    const h = db.init!.headers as Record<string, string>;
    expect(h).toEqual({ apikey: 'anon-test', Authorization: 'Bearer anon-test', 'Accept-Profile': 'api' });
    expect(db.init!.signal).toBeInstanceOf(AbortSignal);
    const home = calls.find((c) => c.url.endsWith('/index.html'))!;
    expect(home.url).toBe('https://xn--o39a90bi5t73ggug.com/index.html');
    expect(home.init!.signal).toBeInstanceOf(AbortSignal);
  });

  it('ⓔ 비주거 층이 없는 건물(아파트 동)은 건물 HTML + noindex 한 줄 · 같은 하루 캐시', async () => {
    const apt = rows('래미안').map((r) => ({ ...r, main_use: '아파트', uses: [{ use: '아파트' }] }));
    const { res, body } = await run(`?bld=${BLD}`, () => new Response(JSON.stringify(apt)));
    expect(res.status).toBe(200);
    expect(res.headers.get('cache-control')).toBe(CACHE_BUILDING);
    expect(title(body)).toBe('래미안 — 강남구 테헤란로 1 | 그상가얼마');
    expect(body.split('<meta name="robots" content="noindex" />').length - 1).toBe(1);
  });

  it('ⓔ 이름에 글자가 없는 건물(「.」 — 👤 2026-10-19)은 건물 HTML + noindex 한 줄 · 같은 하루 캐시 · 「가」는 noindex 0', async () => {
    const dot = await run(`?bld=${BLD}`, () => new Response(JSON.stringify(rows('.'))));
    expect(dot.res.status).toBe(200);
    expect(dot.res.headers.get('cache-control')).toBe(CACHE_BUILDING);
    expect(title(dot.body)).toBe('. — 강남구 테헤란로 1 | 그상가얼마');
    expect(dot.body.split('<meta name="robots" content="noindex" />').length - 1).toBe(1);
    const ga = await run(`?bld=${BLD}`, () => new Response(JSON.stringify(rows('가'))));
    expect(ga.body.split('<meta name="robots" content="noindex" />').length - 1).toBe(0);
  });

  it('사람·봇 같은 HTML — User-Agent 로 가르지 않는다', async () => {
    const f1 = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))));
    const f2 = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))));
    const a = await handleBuilding(req(`?bld=${BLD}`, { 'user-agent': 'Mozilla/5.0' }), { fetch: f1.fn, env: ENV });
    const b = await handleBuilding(req(`?bld=${BLD}`, { 'user-agent': 'Googlebot/2.1' }), { fetch: f2.fn, env: ENV });
    expect(await a.text()).toBe(await b.text());
  });

  it('ⓕ 첫 화면 HTML 이 200 이 아니거나 실패하면 307 /index.html?<원래 query> · no-store', async () => {
    const homes: (() => Response)[] = [
      () => new Response('x', { status: 401 }),
      () => new Response('x', { status: 404 }),
      () => {
        throw new TypeError('network');
      },
    ];
    for (const home of homes) {
      const f = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))), home);
      const res = await handleBuilding(req(`?sgg=11680&bld=${BLD}`), { fetch: f.fn, env: ENV });
      expect(res.status).toBe(307);
      expect(res.headers.get('location')).toBe(`/index.html?sgg=11680&bld=${BLD}`);
      expect(res.headers.get('cache-control')).toBe(CACHE_NONE);
    }
  });

  it('cookie 는 첫 화면 HTML fetch 에만 넘긴다(Supabase 로는 안 간다)', async () => {
    const f = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))));
    await handleBuilding(req(`?bld=${BLD}`, { cookie: '_vercel_jwt=abc' }), { fetch: f.fn, env: ENV });
    const home = f.calls.find((c) => c.url.endsWith('/index.html'))!;
    const db = f.calls.find((c) => c.url.includes('/rest/v1/'))!;
    expect(home.init!.headers).toEqual({ cookie: '_vercel_jwt=abc' });
    expect(JSON.stringify(db.init!.headers)).not.toContain('_vercel_jwt');
    // cookie 가 없으면 빈 머리
    const g = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))));
    await handleBuilding(req(`?bld=${BLD}`), { fetch: g.fn, env: ENV });
    expect(g.calls.find((c) => c.url.endsWith('/index.html'))!.init!.headers).toEqual({});
  });

  it('두 fetch 는 함께 나간다 — 하나가 끝나기 전에 둘 다 불린다 · 시간 제한 3초', async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    const calls: string[] = [];
    const fn: HandlerDeps['fetch'] = async (url) => {
      calls.push(url);
      await gate;
      return url.endsWith('/index.html') ? new Response(HOME) : new Response(JSON.stringify(rows('테헤란빌딩')));
    };
    const p = handleBuilding(req(`?bld=${BLD}`), { fetch: fn, env: ENV });
    await Promise.resolve();
    expect(calls.length).toBe(2);
    release();
    expect((await p).status).toBe(200);
    expect(FETCH_TIMEOUT_MS).toBe(3000);
  });

  it('/api/building?bld=… 를 직접 불러도 같은 결과(rewrite 를 안 거쳐도)', async () => {
    const via = async (u: string) => {
      const f = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))));
      const res = await handleBuilding(new Request(u), { fetch: f.fn, env: ENV });
      return [res.status, res.headers.get('cache-control'), await res.text()];
    };
    expect(await via(`https://xn--o39a90bi5t73ggug.com/api/building?bld=${BLD}`)).toEqual(
      await via(`https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=${BLD}`),
    );
  });

  it('동이 하나(bld_cnt_in_pnu 1·없음)면 동 목록을 안 부른다 — fetch 2번뿐', async () => {
    for (const cnt of [1, null, undefined]) {
      const one = rows('테헤란빌딩').map((r) => ({ ...r, bld_cnt_in_pnu: cnt }));
      const { res, calls } = await run(`?bld=${BLD}`, () => new Response(JSON.stringify(one)));
      expect(res.status).toBe(200);
      expect(calls.length, String(cnt)).toBe(2);
      expect(calls.some((c) => c.url.includes('/rpc/'))).toBe(false);
    }
  });

  describe('같은 땅 여러 동(결정 0042) — 동 목록 1번 더', () => {
    const SIB = `${PNU}_10241100299999`;
    const many = () => rows('테헤란빌딩').map((r) => ({ ...r, bld_cnt_in_pnu: 2 }));
    const LIST = [
      { bld_id: BLD, bld_nm: '테헤란빌딩', dong_nm: 'A동' },
      { bld_id: SIB, bld_nm: '테헤란빌딩', dong_nm: 'B동' },
    ];

    function fetchWith(list: () => Response | Promise<Response>) {
      const calls: Call[] = [];
      const fn: HandlerDeps['fetch'] = async (url, init) => {
        calls.push({ url, init });
        if (url.endsWith('/index.html')) return new Response(HOME);
        if (url.includes('/rpc/list_parcel_buildings')) return list();
        return new Response(JSON.stringify(many()));
      };
      return { fn, calls };
    }

    it('★ 추가 fetch 1번 — api 스키마 GET · 공개키 · 3초 · cookie 0 · 제목에 동 이름 · 다른 동 링크', async () => {
      const f = fetchWith(() => new Response(JSON.stringify(LIST)));
      const res = await handleBuilding(req(`?bld=${BLD}`, { cookie: '_vercel_jwt=abc' }), { fetch: f.fn, env: ENV });
      const body = await res.text();
      expect(res.status).toBe(200);
      expect(res.headers.get('cache-control')).toBe(CACHE_BUILDING);
      expect(f.calls.length).toBe(3);
      const sib = f.calls.filter((c) => c.url.includes('/rpc/'));
      expect(sib.length).toBe(1);
      expect(sib[0].url).toBe(
        `https://example.supabase.co/rest/v1/rpc/list_parcel_buildings?p_pnu=${PNU}&select=bld_id,bld_nm,dong_nm`,
      );
      expect(sib[0].init!.method ?? 'GET').toBe('GET');
      expect(sib[0].init!.headers).toEqual({ apikey: 'anon-test', Authorization: 'Bearer anon-test', 'Accept-Profile': 'api' });
      expect(sib[0].init!.signal).toBeInstanceOf(AbortSignal);
      expect(title(body)).toBe('테헤란빌딩 A동 — 강남구 테헤란로 1 | 그상가얼마');
      expect(body).toContain(`<a href="/?sgg=11680&amp;bld=${SIB}">테헤란빌딩 B동</a>`);
    });

    it('★ 동 목록이 실패·모양 틀림이어도 건물 HTML 은 나간다 — 동 구분 없이 지금 제목 · 짧은 캐시(10분 · 보완 F9)', async () => {
      const fails: (() => Response | Promise<Response>)[] = [
        () => new Response('{"message":"x"}', { status: 404 }),
        () => Promise.reject(new TypeError('network')),
        () => Promise.reject(new DOMException('timeout', 'TimeoutError')),
        () => new Response('{"a":1}'),
        () => new Response('[{"bld_nm":"x"}]'),
        () => new Response('not json'),
      ];
      for (const list of fails) {
        const f = fetchWith(list);
        const res = await handleBuilding(req(`?bld=${BLD}`), { fetch: f.fn, env: ENV });
        expect(res.status).toBe(200);
        // 일시 실패 한 번이 동 구분 없는 제목(구글 중복)을 하루+일주일 굳히지 않게.
        expect(res.headers.get('cache-control')).toBe(CACHE_PARTIAL);
        expect(CACHE_PARTIAL).toBe('public, s-maxage=600');
        expect(title(await res.text())).toBe('테헤란빌딩 — 강남구 테헤란로 1 | 그상가얼마');
      }
    });

    it('이름이 없는 건물은 동 목록을 안 부른다(어차피 첫 화면)', async () => {
      const noName = many().map((r) => ({ ...r, bld_nm: null }));
      const { res, calls } = await run(`?bld=${BLD}`, () => new Response(JSON.stringify(noName)));
      expect(res.headers.get('cache-control')).toBe(CACHE_HOME);
      expect(calls.some((c) => c.url.includes('/rpc/'))).toBe(false);
    });
  });

  it('첫 화면 HTML 모양이 바뀌어 치환 가드에 걸리면 첫 화면 · no-store', async () => {
    const broken = HOME.replace('</head>', '<title>둘째</title></head>');
    const f = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))), () => new Response(broken));
    const err = console.error;
    console.error = () => {};
    try {
      const res = await handleBuilding(req(`?bld=${BLD}`), { fetch: f.fn, env: ENV });
      expect(res.status).toBe(200);
      expect(res.headers.get('cache-control')).toBe(CACHE_NONE);
      expect(await res.text()).toBe(broken);
    } finally {
      console.error = err;
    }
  });
});

describe('허용 호스트 — 남의 호스트로 cookie 를 실어 요청하지 않는다(적대 검사 🔴 2026-10-09)', () => {
  const PREVIEW = { ...ENV, VERCEL_URL: 'sangga-abc123.vercel.app', VERCEL_BRANCH_URL: 'sangga-git-feat-x.vercel.app' };

  async function homeCall(headers: Record<string, string>, env: HandlerDeps['env'] = ENV, url = `https://xn--o39a90bi5t73ggug.com/api/building?bld=${BLD}`) {
    const f = fakeFetch(() => new Response(JSON.stringify(rows('테헤란빌딩'))));
    await handleBuilding(new Request(url, { headers }), { fetch: f.fn, env });
    return f.calls.find((c) => c.url.endsWith('/index.html'))!;
  }

  it('남의 호스트(x-forwarded-host) → 정식 주소로 요청 · cookie 헤더 없음', async () => {
    for (const host of ['evil.example.com', '169.254.169.254', 'localhost:6379', 'sangga-one.vercel.app.evil.com', 'SANGGA-ONE.vercel.app']) {
      const call = await homeCall({ 'x-forwarded-host': host, 'x-forwarded-proto': 'http', cookie: '_vercel_jwt=SECRET' }, PREVIEW);
      expect(call.url, host).toBe('https://xn--o39a90bi5t73ggug.com/index.html');
      expect(call.init!.headers, host).toEqual({});
    }
  });

  it('새 정식 주소의 앞뒤를 속인 호스트 → 정식 주소로 요청 · cookie 헤더 없음', async () => {
    const fakes = [
      'xn--o39a90bi5t73ggug.com.evil.com', // 뒤에 붙임
      'evil-xn--o39a90bi5t73ggug.com', // 앞에 붙임
      'evil.xn--o39a90bi5t73ggug.com', // 하위 도메인
      'www.xn--o39a90bi5t73ggug.com',
      'xn--o39a90bi5t73ggug.com:8443', // 포트
      'xn--o39a90bi5t73ggug.com.', // 끝 점
      'XN--O39A90BI5T73GGUG.COM', // 대문자
      'xn--o39a90bi5t73ggug.co', // 끝 글자 빠짐
      'xn--o39a90bi5t73ggug.com@evil.com', // 계정 자리로 속임
    ];
    for (const host of fakes) {
      const call = await homeCall({ 'x-forwarded-host': host, cookie: '_vercel_jwt=SECRET' }, PREVIEW);
      expect(call.url, host).toBe('https://xn--o39a90bi5t73ggug.com/index.html');
      expect(call.init!.headers, host).toEqual({});
    }
  });

  it('SITE_HOST 는 SITE_ORIGIN(canonical·사이트맵)의 호스트와 같다', () => {
    expect(`https://${SITE_HOST}`).toBe(SITE_ORIGIN);
    expect(OLD_SITE_HOST).toBe('sangga-one.vercel.app');
  });

  it('요청 주소의 host 가 남의 것이어도 같다(헤더가 없을 때)', async () => {
    const call = await homeCall({ cookie: 'a=1' }, ENV, `https://evil.example.com/api/building?bld=${BLD}`);
    expect(call.url).toBe('https://xn--o39a90bi5t73ggug.com/index.html');
    expect(call.init!.headers).toEqual({});
  });

  it('허용 호스트(정식 · 옛 주소 · VERCEL_URL · VERCEL_BRANCH_URL) → 그 배포에서 · cookie 전달 · 늘 https', async () => {
    for (const host of ['xn--o39a90bi5t73ggug.com', 'sangga-one.vercel.app', PREVIEW.VERCEL_URL, PREVIEW.VERCEL_BRANCH_URL]) {
      const call = await homeCall({ 'x-forwarded-host': host, 'x-forwarded-proto': 'http', cookie: '_vercel_jwt=abc' }, PREVIEW);
      expect(call.url, host).toBe(`https://${host}/index.html`);
      expect(call.init!.headers, host).toEqual({ cookie: '_vercel_jwt=abc' });
    }
  });

  it('VERCEL_URL 이 함수 환경에 없으면 미리보기 호스트도 남의 것으로 친다', async () => {
    const call = await homeCall({ 'x-forwarded-host': 'sangga-abc123.vercel.app', cookie: 'a=1' }, ENV);
    expect(call.url).toBe('https://xn--o39a90bi5t73ggug.com/index.html');
    expect(call.init!.headers).toEqual({});
  });

  it('homeSource — 여러 값이면 첫 값만 · 허용 여부를 함께 준다', () => {
    const r = (h: Record<string, string>) => new Request('https://xn--o39a90bi5t73ggug.com/', { headers: h });
    expect(homeSource(r({ 'x-forwarded-host': 'xn--o39a90bi5t73ggug.com, evil.com' }), ENV)).toEqual({ origin: 'https://xn--o39a90bi5t73ggug.com', trusted: true });
    expect(homeSource(r({ 'x-forwarded-host': 'evil.com, xn--o39a90bi5t73ggug.com' }), ENV)).toEqual({ origin: 'https://xn--o39a90bi5t73ggug.com', trusted: false });
    expect(homeSource(r({}), ENV)).toEqual({ origin: 'https://xn--o39a90bi5t73ggug.com', trusted: true });
  });
});

describe('첫 화면 HTML 의 60초 기억(결정 0047) — 정식 주소 + cookie 없음끼리만', () => {
  const SITE = `https://${SITE_HOST}`;
  const PREVIEW = { ...ENV, VERCEL_URL: 'sangga-abc123.vercel.app', VERCEL_BRANCH_URL: 'sangga-git-feat-x.vercel.app', VERCEL_DEPLOYMENT_ID: DPL };
  /** 받은 곳·cookie·몇 번째인지가 글에 남는 가짜 첫 화면 — 섞이면 글자로 드러난다. */
  function bench(opts: { memo?: HomeMemo; home?: (n: number) => Response | Promise<Response> } = {}) {
    const clock = { t: 1_000_000 };
    const homeCalls: Call[] = [];
    const fn: HandlerDeps['fetch'] = async (url, init) => {
      if (!url.endsWith('/index.html')) return new Response(JSON.stringify(rows('테헤란빌딩')));
      homeCalls.push({ url, init });
      const cookie = new Headers(init?.headers).get('cookie') ?? '-';
      return opts.home ? opts.home(homeCalls.length) : new Response(`${MARK}${url} ${cookie} #${homeCalls.length}`);
    };
    const get = async (headers: Record<string, string> = {}, url = `${SITE}/api/building`) => {
      const res = await handleBuilding(new Request(url, { headers }), {
        fetch: fn,
        env: PREVIEW,
        homeMemo: opts.memo,
        now: () => clock.t,
      });
      return { status: res.status, cache: res.headers.get('cache-control'), body: await res.text() };
    };
    return { get, clock, homeCalls };
  }

  it('★ 두 번째 요청은 /index.html 을 안 받는다 — 응답은 글자·상태·캐시 머리까지 같다', async () => {
    const memo: HomeMemo = { saved: null };
    const b = bench({ memo, home: () => new Response(STAMPED) });
    const url = `${SITE}/api/building?sgg=11680&bld=${BLD}`;
    const first = await b.get({}, url);
    const second = await b.get({}, url);
    expect(b.homeCalls.length).toBe(1);
    expect(first.cache).toBe(CACHE_BUILDING);
    expect(title(first.body)).toBe('테헤란빌딩 — 강남구 테헤란로 1 | 그상가얼마');
    expect(second).toEqual(first);
    // 기억에 든 것은 건물 것으로 바꾸기 전의 첫 화면 그대로다.
    expect(memo.saved?.html).toBe(STAMPED);
    expect((await b.get()).body).toBe(STAMPED);
    expect(b.homeCalls.length).toBe(1);
  });

  it('★ 60초가 되면 다시 받는다(받기 시작한 때부터) — 새 글로 갈아 끼운다', async () => {
    expect(HOME_MEMO_MS).toBe(60_000);
    const b = bench({
      memo: { saved: null },
      home: (n) => {
        b.clock.t += 2_000; // 받는 데 2초 — 나이는 끝난 때가 아니라 시작한 때부터 센다
        return new Response(`${MARK}판 ${n}`);
      },
    });
    const start = b.clock.t;
    expect((await b.get()).body).toBe(`${MARK}판 1`);
    b.clock.t = start + 59_999;
    expect((await b.get()).body).toBe(`${MARK}판 1`);
    b.clock.t = start + 60_000;
    expect((await b.get()).body).toBe(`${MARK}판 2`);
    expect((await b.get()).body).toBe(`${MARK}판 2`);
    expect(b.homeCalls.length).toBe(2);
  });

  it('★ cookie 가 있으면 매번 받는다 — 기억에 넣지도 꺼내지도 않는다', async () => {
    const memo: HomeMemo = { saved: null };
    const b = bench({ memo });
    expect((await b.get({ cookie: 'a=1' })).body).toBe(`${MARK}${SITE}/index.html a=1 #1`);
    expect(memo.saved).toBeNull();
    expect((await b.get()).body).toBe(`${MARK}${SITE}/index.html - #2`); // cookie 로 받은 글이 안 섞인다
    const kept = memo.saved;
    expect((await b.get({ cookie: 'a=1' })).body).toBe(`${MARK}${SITE}/index.html a=1 #3`);
    expect(memo.saved).toBe(kept);
    expect((await b.get()).body).toBe(`${MARK}${SITE}/index.html - #2`);
  });

  it('★ 미리보기·옛 주소·남의 호스트는 매번 받는다 — 기억을 더럽히지도 얻어 쓰지도 못한다', async () => {
    const hosts: [string, string][] = [
      [PREVIEW.VERCEL_URL, `https://${PREVIEW.VERCEL_URL}`],
      [PREVIEW.VERCEL_BRANCH_URL, `https://${PREVIEW.VERCEL_BRANCH_URL}`],
      [OLD_SITE_HOST, `https://${OLD_SITE_HOST}`],
      ['evil.example.com', SITE],
      [`evil.example.com, ${SITE_HOST}`, SITE],
    ];
    for (const [host, from] of hosts) {
      for (const extra of [{}, { cookie: 'a=1' }] as Record<string, string>[]) {
        const memo: HomeMemo = { saved: null };
        const b = bench({ memo });
        const headers = { 'x-forwarded-host': host, ...extra };
        await b.get(headers);
        await b.get(headers);
        expect(b.homeCalls.map((c) => c.url), host).toEqual([`${from}/index.html`, `${from}/index.html`]);
        expect(memo.saved, host).toBeNull();
        // 정식 요청이 기억을 채운 뒤에도 그 호스트의 요청은 스스로 받고, 기억은 그대로다.
        await b.get();
        const kept = memo.saved;
        expect(kept).not.toBeNull();
        expect((await b.get(headers)).body, host).toMatch(/ #4$/);
        expect(memo.saved).toBe(kept);
      }
    }
  });

  it('★ 실패(200 아님 · 네트워크 · 시간 초과 · 읽다 끊김)와 빈 글은 기억하지 않는다 — 다음 요청이 다시 받는다', async () => {
    const bads: (() => Response | Promise<Response>)[] = [
      () => new Response(MARK, { status: 500 }),
      () => new Response(MARK, { status: 404 }),
      () => new Response(MARK, { status: 206 }),
      () => Promise.reject(new TypeError('network')),
      () => Promise.reject(new DOMException('timeout', 'TimeoutError')),
      () => new Response(new ReadableStream({ start: (c) => c.error(new TypeError('reset')) })),
      () => new Response(''),
      () => new Response(' \r\n'),
    ];
    for (const [i, bad] of bads.entries()) {
      const memo: HomeMemo = { saved: null };
      const b = bench({ memo, home: (n) => (n === 1 ? bad() : new Response(`${MARK}정상`)) });
      await b.get();
      expect(memo.saved, String(i)).toBeNull();
      expect((await b.get()).body, String(i)).toBe(`${MARK}정상`);
      expect(b.homeCalls.length, String(i)).toBe(2);
    }
  });

  it('기억이 낡은 뒤 받기에 실패하면 옛 글을 내놓지 않고 지금처럼 307 · no-store', async () => {
    const fails: (() => Response | Promise<Response>)[] = [
      () => new Response('x', { status: 500 }),
      () => Promise.reject(new TypeError('network')),
    ];
    for (const fail of fails) {
      const memo: HomeMemo = { saved: null };
      const b = bench({ memo, home: (n) => (n === 1 ? new Response(`${MARK}판 1`) : fail()) });
      await b.get();
      expect(memo.saved?.html).toBe(`${MARK}판 1`); // 옛 글이 상자에 있는데도
      b.clock.t += HOME_MEMO_MS;
      expect(await b.get()).toEqual({ status: 307, cache: CACHE_NONE, body: '' });
      expect(b.homeCalls.length).toBe(2);
    }
  });

  it('상자를 안 넘기면 옛 동작 — 요청마다 받는다', async () => {
    const b = bench();
    await b.get();
    await b.get();
    expect(b.homeCalls.length).toBe(2);
  });

  it('★ api/building.ts 가 상자를 넘긴다 — 진짜 입구로 두 번 불러 /index.html 1번 · 60초 뒤 2번', async () => {
    const calls: string[] = [];
    let t = 5_000_000;
    vi.spyOn(Date, 'now').mockImplementation(() => t);
    vi.stubEnv('VERCEL_DEPLOYMENT_ID', DPL);
    vi.stubGlobal('fetch', async (url: string) => {
      calls.push(url);
      return new Response(STAMPED);
    });
    try {
      const { default: api } = await import('../../api/building');
      const get = async () => (await api.fetch(new Request(`${SITE}/api/building`))).text();
      expect([await get(), await get()]).toEqual([STAMPED, STAMPED]);
      expect(calls).toEqual([`${SITE}/index.html`]);
      t += HOME_MEMO_MS;
      expect(await get()).toBe(STAMPED);
      expect(calls.length).toBe(2);
    } finally {
      vi.unstubAllGlobals();
      vi.unstubAllEnvs();
      vi.restoreAllMocks();
    }
  });
});

describe('배포 번호 대조(결정 0047 보완) — 배포가 바뀌는 순간의 옛 HTML 을 굳히지도 기억하지도 않는다', () => {
  const OLD = stampDeploymentId(HOME, 'dpl_old000');
  const named = () => rows('테헤란빌딩');
  const twoDong = () => named().map((r) => ({ ...r, bld_cnt_in_pnu: 2 }));
  const json = (x: unknown) => new Response(JSON.stringify(x));
  /** 갈래 전부 — [이름, query, 건물 행 응답, 상태, 번호가 같을 때의 캐시]. 동 목록(rpc)은 늘 실패한다. */
  const BRANCHES: [string, string, () => Response, number, string][] = [
    ['ⓐ 첫 화면', '', () => json([]), 200, CACHE_HOME],
    ['ⓑ DB 실패', `?bld=${BLD}`, () => new Response('x', { status: 500 }), 503, CACHE_NONE],
    ['ⓒ 행 0', `?bld=${BLD}`, () => json([]), 404, CACHE_NOT_FOUND],
    ['ⓓ 이름 없음', `?bld=${BLD}`, () => json(rows(null)), 200, CACHE_HOME],
    ['ⓔ 건물', `?bld=${BLD}`, () => json(named()), 200, CACHE_BUILDING],
    ['ⓔ 동 목록 실패', `?bld=${BLD}`, () => json(twoDong()), 200, CACHE_PARTIAL],
  ];

  /** 같은 상자로 두 번 부른다 — 두 응답 · 첫 화면을 받은 횟수 · 상자 · console.error 줄. */
  async function twice(home: string, own: string | undefined, query: string, db: () => Response, headers: Record<string, string> = {}) {
    const homeMemo: HomeMemo = { saved: null };
    let homes = 0;
    const fn: HandlerDeps['fetch'] = async (url) => {
      if (url.endsWith('/index.html')) {
        homes += 1;
        return new Response(home);
      }
      return url.includes('/rpc/') ? new Response('x', { status: 500 }) : db();
    };
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    try {
      const out: { status: number; cache: string | null; retry: string | null; body: string }[] = [];
      for (let i = 0; i < 2; i += 1) {
        const res = await handleBuilding(req(query, headers), { fetch: fn, env: { ...ENV, VERCEL_DEPLOYMENT_ID: own }, homeMemo, now: () => 1 });
        out.push({ status: res.status, cache: res.headers.get('cache-control'), retry: res.headers.get('retry-after'), body: await res.text() });
      }
      return { out, homes, memo: homeMemo, logged: spy.mock.calls.map((c) => c.join(' ')) };
    } finally {
      spy.mockRestore();
    }
  }

  it('★ 같으면 — 기억하고(두 번에 1번 받음) 캐시 머리는 갈래대로 · 오류 줄 0', async () => {
    for (const [name, query, db, status, cache] of BRANCHES) {
      const r = await twice(STAMPED, DPL, query, db);
      for (const o of r.out) expect([o.status, o.cache], name).toEqual([status, cache]);
      expect([r.homes, r.memo.saved?.html, r.logged], name).toEqual([1, STAMPED, []]);
    }
  });

  it('★ 다르면 — 어느 갈래든 no-store(상태·Retry-After·본문은 그대로) · 기억 0 · 요청마다 오류 한 줄', async () => {
    for (const [name, query, db, status] of BRANCHES) {
      const plain = await twice(OLD, undefined, query, db);
      for (const headers of [{}, { cookie: 'a=1' }] as Record<string, string>[]) {
        const r = await twice(OLD, DPL, query, db, headers);
        for (const [i, o] of r.out.entries()) {
          expect([o.status, o.cache], name).toEqual([status, CACHE_NONE]);
          expect([o.retry, o.body], name).toEqual([plain.out[i].retry, plain.out[i].body]);
        }
        expect([r.homes, r.memo.saved], name).toEqual([2, null]);
        expect(r.logged.length, name).toBe(2);
        expect(r.logged[0]).toContain('dpl_old000');
        expect(r.logged[0]).toContain(DPL);
      }
    }
  });

  it('★ 한쪽이라도 없으면(로컬 · 변수 안 옴 · 번호 없던 옛 빌드) — 기억 0 · 캐시 머리는 갈래대로 · 오류 줄 0', async () => {
    const sides: [string, string, string | undefined][] = [
      ['함수 쪽 없음', STAMPED, undefined],
      ['함수 쪽 빈 글', STAMPED, ''],
      ['HTML 쪽 없음', HOME, DPL],
      ['둘 다 없음', HOME, undefined],
    ];
    for (const [side, home, own] of sides) {
      for (const [name, query, db, status, cache] of BRANCHES) {
        const r = await twice(home, own, query, db);
        for (const o of r.out) expect([o.status, o.cache], `${side} ${name}`).toEqual([status, cache]);
        expect([r.homes, r.memo.saved, r.logged], `${side} ${name}`).toEqual([2, null, []]);
      }
    }
  });
});
