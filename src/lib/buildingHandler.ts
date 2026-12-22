/*
  건물 주소 요청을 받아 첫 HTML 을 돌려주는 서버 조각의 본체(결정 0037 · `api/building.ts` 가 부른다).

  흐름: `/?sgg=&bld=` → 레포 루트 `middleware.ts`(Routing Middleware · bld 가 건물 번호 꼴일 때만 ·
        `/api/building?sgg=<bld 앞 5자리>&bld=<bld>`) → 여기. 직접 불러도 똑같이 동작한다(bld 는 요청 주소의 query 에서 읽는다).
    ① 정식 주소(허용 호스트로 왔으면 그 호스트)의 `/index.html`(빌드 산출물) ② Supabase REST `api.v_floor_stack` 의 그 건물 행
       — 둘은 서로 기다릴 이유가 없어 함께 보낸다(각 3초 제한)
    ②' 행의 `bld_cnt_in_pnu > 1`(같은 땅 여러 동)이고 이름이 있으면 `api.list_parcel_buildings` 를 한 번 더(3초 ·
       실패해도 동 구분 없이 ③ 으로 — 결정 0042)
    ③ `renderBuildingHtml` 로 머리글·h1·소개문·내부 링크·빵부스러기만 바꾼다
  ⓐ bld 없음/꼴 틀림 → 첫 화면 그대로(하루 캐시)
  ⓑ 환경변수 없음·Supabase 실패 → **503 + Retry-After 120** + 첫 화면 HTML(no-store) —
     사람 화면은 그대로 뜨고(앱이 스스로 다시 읽는다), 봇은 '잠깐 실패'로 알고 나중에 다시 온다
  ⓒ 행 0 → 404 + noindex(앱은 "못 찾음"을 띄운다 · 구글이 쓰레기 주소를 색인하지 않게)
  ⓓ 이름 없음 → 첫 화면 그대로(지금처럼 첫 화면에 합쳐진다)
  ⓔ 이름 있음 → 그 건물의 HTML(하루 캐시 + 일주일 stale-while-revalidate) — 비주거 층이 없으면 noindex 한 줄 더 ·
     같은 땅 동 목록이 필요했는데 실패했으면 10분 캐시(`CACHE_PARTIAL` · 결정 0042 보완 F9)
  ⓕ 첫 화면 HTML 을 못 받음 → 307 `/index.html?<원래 query>`(no-store) — 정적 파일로 앱을 띄운다

  ⛔ 사람·봇 모두 같은 HTML — User-Agent 로 가르지 않는다(구글: 동적 렌더링은 '우회책').
  ⛔ 들어온 요청의 cookie 는 **첫 화면 HTML fetch 에만** 넘긴다(미리보기 배포 보호 통과용) — Supabase 로는 안 보낸다.
  ⛔ 첫 화면 HTML 은 **허용 호스트**(정식 · 옛 주소 · VERCEL_URL · VERCEL_BRANCH_URL)에서만 받는다 — 남의 호스트면
     정식 주소 고정 + cookie 0(`homeSource` · 적대 검사 🔴 2026-10-09).
  ⓘ 첫 화면 HTML 은 **정식 주소로 온 cookie 없는 요청끼리만** 함수 인스턴스 기억에 60초 두고 나눠 쓴다(`HomeMemo` ·
     결정 0047 — 요청마다 다시 받으면 요청 수가 거의 두 배로 센다). 그 밖의 요청은 매번 받고, 기억에 넣지도 꺼내지도 않는다.
  ⛔ 받은 HTML 이 **이 함수와 같은 배포 것이라는 보장은 없다** — 주소로 받으므로 배포가 바뀌는 순간엔 옛 배포의 것이 올 수 있고,
     옛 HTML 로 만든 장은 CDN 에 하루(+일주일 SWR) 남아 없는 `/assets/` 파일을 가리킨다. 그래서 빌드가 심은 배포 번호
     (`stampDeploymentId`)를 `VERCEL_DEPLOYMENT_ID` 와 견준다: 같으면 기억한다 · **다르면 기억하지 않고 어느 갈래든 no-store**
     (상태 코드는 그대로) · 한쪽이라도 없으면 기억하지 않고 캐시 머리는 갈래대로.
  ⛔ 의존(fetch·env)은 주입받는다 — 시험은 가짜 fetch 로 외부 호출 0.
  ⛔ import 는 `.js` 확장자 — 함수 런타임(Node ESM)은 확장자 없는 상대 import 를 못 찾는다(tsconfig.api.json nodenext 가 잡는다).
*/
import { isBldId, readDeploymentId, renderBuildingHtml, withNoindex, type BuildingRow, type ParcelSibling } from './buildingHead.js';

/** 첫 화면 HTML 의 짧은 기억 한 칸 — `at` 은 받기를 **시작한** 시각(ms). 상자는 `api/*.ts` 가 모듈 최상위에 하나씩 든다. */
export type HomeMemo = { saved: { html: string; at: number } | null };

export type HandlerDeps = {
  fetch: (input: string, init?: RequestInit) => Promise<Response>;
  env: Record<string, string | undefined>;
  /** 없으면 기억하지 않는다(요청마다 다시 받는다). */
  homeMemo?: HomeMemo;
  /** 기억의 나이를 재는 시계(ms) — 없으면 `Date.now`. */
  now?: () => number;
};

export const CACHE_HOME = 'public, s-maxage=86400';
export const CACHE_BUILDING = 'public, s-maxage=86400, stale-while-revalidate=604800';
export const CACHE_NOT_FOUND = 'public, s-maxage=600';
/**
 * 같은 땅 동 목록을 받아야 했는데 실패해 동 구분 없이 나간 건물 HTML(결정 0042 보완 F9) — 10분만.
 * 하루 + 일주일 SWR 로 굳으면 한 번의 일시 실패가 같은 땅 동끼리 같은 제목(구글 중복)을 하루 넘게 되살린다.
 */
export const CACHE_PARTIAL = 'public, s-maxage=600';
export const CACHE_NONE = 'no-store';
export const RETRY_AFTER_S = '120';
export const FETCH_TIMEOUT_MS = 3000;
/** 첫 화면 HTML 을 기억해 두는 시간 — 함수 기억에만 걸린다(그 HTML 로 만들어 나간 장은 CDN 에 하루 이상 남는다 · `CACHE_BUILDING`). */
export const HOME_MEMO_MS = 60_000;

const SELECT = 'bld_id,pnu,floor_no,floor_label,segment_cnt,main_use,uses,bld_nm,road_addr,bld_cnt_in_pnu';
/** 같은 땅 동 목록(결정 0042) — `api.list_parcel_buildings` 는 stable 이라 GET 으로 부른다(PostgREST). */
const SIBLING_SELECT = 'bld_id,bld_nm,dong_nm';

function html(body: string, status: number, cache: string, extra: Record<string, string> = {}): Response {
  return new Response(body, {
    status,
    headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': cache, ...extra },
  });
}

function firstValue(v: string | null): string | null {
  const t = v?.split(',')[0]?.trim();
  return t ? t : null;
}

/** 정식 호스트 = 그상가얼마.com(👤 2026-12-20) — `buildingHead.ts` 의 `SITE_ORIGIN` 과 같은 주소(시험이 대조한다). */
export const SITE_HOST = 'xn--o39a90bi5t73ggug.com';
/** 2026-12-20 까지의 정식 호스트 — 옛 링크로 들어온 사람도 그 주소에서 그대로 열리게 계속 믿는다. */
export const OLD_SITE_HOST = 'sangga-one.vercel.app';

/**
 * 첫 화면 HTML 을 받아 올 곳 — 들어온 호스트가 **허용 목록과 글자 그대로 같을 때만** 그 배포
 * (`https://<host>`)에서, cookie 를 붙여 받는다. 아니면 정식 주소 고정 + cookie 0.
 *
 * 왜(2026-10-09 적대 검사 🔴): 예전엔 `x-forwarded-host` 를 글자 모양으로만 걸러, 남의 호스트
 * (`evil.example.com`·`169.254.169.254`·`localhost:6379`)로 손님 cookie 를 실어 요청하고 그 HTML 을
 * CDN 에 하루 굳힐 수 있었다(CDN 캐시 열쇠는 이 헤더를 모른다). Vercel 문서는 x-forwarded-host 를
 * "identical to the host header" 라고만 하고 덮어쓰기를 보장하지 않는다.
 * 허용 목록 = 정식 호스트 + 옛 정식 호스트 + `VERCEL_URL`·`VERCEL_BRANCH_URL`(함수 환경에 있을 때만 · Vercel 시스템 환경변수).
 * 호스트 = `x-forwarded-host` 첫 값, 없으면 요청 주소의 host. 늘 https.
 */
export function homeSource(request: Request, env: HandlerDeps['env']): { origin: string; trusted: boolean } {
  const allowed = new Set([SITE_HOST, OLD_SITE_HOST, env.VERCEL_URL, env.VERCEL_BRANCH_URL].filter((h): h is string => !!h));
  const host = firstValue(request.headers.get('x-forwarded-host')) ?? new URL(request.url).host;
  return allowed.has(host) ? { origin: `https://${host}`, trusted: true } : { origin: `https://${SITE_HOST}`, trusted: false };
}

/** 받은 첫 화면 — `otherDeploy` 면 다른 배포의 HTML 이라 이걸로 만든 응답은 굳히면 안 된다. */
export type HomePage = { html: string; otherDeploy: boolean };

/**
 * 첫 화면 HTML(`homeSource` 가 고른 주소의 `/index.html` · 허용 호스트에서만 cookie · 3초) — 못 받으면 null. 구 허브(`hubHandler.ts`)도 쓴다.
 *
 * 기억(`deps.homeMemo`)은 **정식 주소로 온 cookie 없는 요청**에서만 넣고 꺼낸다 — 미리보기·옛 주소·남의 호스트·cookie 가
 * 붙은 요청이 받은 HTML 이 다른 손님에게 섞이지 않게. 200 이고 배포 번호가 이 함수와 같을 때만 넣는다(실패는 다음 요청이 다시 받는다).
 */
export async function fetchHome(request: Request, deps: HandlerDeps): Promise<HomePage | null> {
  const { origin, trusted } = homeSource(request, deps.env);
  const cookie = trusted ? request.headers.get('cookie') : null;
  const memo = trusted && origin === `https://${SITE_HOST}` && !cookie ? deps.homeMemo : undefined;
  const at = (deps.now ?? Date.now)();
  if (memo?.saved && at - memo.saved.at < HOME_MEMO_MS) return { html: memo.saved.html, otherDeploy: false };
  try {
    const res = await deps.fetch(`${origin}/index.html`, {
      headers: cookie ? { cookie } : {},
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (res.status !== 200) return null;
    const body = await res.text();
    const own = deps.env.VERCEL_DEPLOYMENT_ID;
    const got = readDeploymentId(body);
    if (own && got && own !== got) {
      console.error(`첫 화면 HTML 이 다른 배포 것입니다 — 받은 것 ${got} · 이 함수 ${own}(응답은 굳히지 않음)`);
      return { html: body, otherDeploy: true };
    }
    if (memo && own && got) memo.saved = { html: body, at };
    return { html: body, otherDeploy: false };
  } catch {
    return null;
  }
}

async function fetchRows(bldId: string, base: string, key: string, deps: HandlerDeps): Promise<BuildingRow[] | null> {
  const url =
    `${base.replace(/\/+$/, '')}/rest/v1/v_floor_stack` +
    `?bld_id=eq.${encodeURIComponent(bldId)}&select=${SELECT}&order=floor_no.asc.nullslast`;
  try {
    const res = await deps.fetch(url, {
      headers: { apikey: key, Authorization: `Bearer ${key}`, 'Accept-Profile': 'api' },
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (res.status !== 200) return null;
    const data: unknown = await res.json();
    return Array.isArray(data) ? (data as BuildingRow[]) : null;
  } catch {
    return null;
  }
}

function isSibling(x: unknown): x is ParcelSibling {
  if (typeof x !== 'object' || x === null) return false;
  const r = x as Record<string, unknown>;
  const optStr = (v: unknown) => v === null || v === undefined || typeof v === 'string';
  return typeof r.bld_id === 'string' && optStr(r.bld_nm) && optStr(r.dong_nm);
}

/**
 * 같은 땅 동 목록(결정 0042 H2·H3) — 실패·모양 틀림이면 null(구분 없이 지금 제목 · 첫 화면 HTML 은 늘 나간다).
 * 공개키 · api 스키마 · 3초 · cookie 0(위 fetchRows 와 같은 머리).
 */
async function fetchSiblings(pnu: string, base: string, key: string, deps: HandlerDeps): Promise<ParcelSibling[] | null> {
  const url =
    `${base.replace(/\/+$/, '')}/rest/v1/rpc/list_parcel_buildings` +
    `?p_pnu=${encodeURIComponent(pnu)}&select=${SIBLING_SELECT}`;
  try {
    const res = await deps.fetch(url, {
      headers: { apikey: key, Authorization: `Bearer ${key}`, 'Accept-Profile': 'api' },
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (res.status !== 200) return null;
    const data: unknown = await res.json();
    return Array.isArray(data) && data.every(isSibling) ? data : null;
  } catch {
    return null;
  }
}

export async function handleBuilding(request: Request, deps: HandlerDeps): Promise<Response> {
  const url = new URL(request.url);
  const bldParam = url.searchParams.get('bld')?.trim() ?? null;
  const wanted = isBldId(bldParam) ? (bldParam as string) : null;

  const base = deps.env.VITE_SUPABASE_URL;
  const key = deps.env.VITE_SUPABASE_ANON_KEY;
  const noEnv = wanted !== null && (!base || !key);
  if (noEnv) console.error('건물 첫 HTML: VITE_SUPABASE_URL·VITE_SUPABASE_ANON_KEY 가 함수 환경에 없습니다');

  const [got, rows] = await Promise.all([
    fetchHome(request, deps),
    wanted && !noEnv ? fetchRows(wanted, base as string, key as string, deps) : Promise.resolve(null),
  ]);

  if (got === null) {
    // ⓕ 첫 화면 HTML 조차 못 받으면 정적 파일로 보낸다 — 앱이 주소의 query 로 건물을 되살린다.
    return new Response(null, {
      status: 307,
      headers: { location: `/index.html${url.search}`, 'cache-control': CACHE_NONE },
    });
  }
  const home = got.html;
  // 다른 배포의 HTML 이면 어느 갈래든 굳히지 않는다.
  const reply = (body: string, status: number, cache: string, extra?: Record<string, string>) =>
    html(body, status, got.otherDeploy ? CACHE_NONE : cache, extra);
  if (!wanted) return reply(home, 200, CACHE_HOME); // ⓐ
  if (rows === null) return reply(home, 503, CACHE_NONE, { 'retry-after': RETRY_AFTER_S }); // ⓑ
  if (rows.length === 0) return reply(withNoindex(home), 404, CACHE_NOT_FOUND); // ⓒ
  // 같은 땅에 동이 여럿이고 이름이 있을 때만 동 목록을 한 번 더(결정 0042 · 이름이 없으면 어차피 첫 화면이다).
  // ⓘ 건물 행 **뒤에** 부른다(동 수를 알아야 해서) — 같은 땅 여러 동이면 최대 3초 더 걸린다(0042 §3 기록 · 보완 F8).
  const head = rows[0];
  const wantSiblings = (head.bld_cnt_in_pnu ?? 1) > 1 && typeof head.bld_nm === 'string' && head.bld_nm.trim() !== '';
  const siblings = wantSiblings ? await fetchSiblings(head.pnu, base as string, key as string, deps) : null;
  let page: string | null;
  try {
    page = renderBuildingHtml(home, rows, siblings);
  } catch (e) {
    // 첫 화면 HTML 의 모양이 바뀌어 치환 가드에 걸렸다 — 첫 화면을 주되 굳히지 않는다.
    console.error('건물 머리글 치환 실패', e);
    return reply(home, 200, CACHE_NONE);
  }
  if (page === null) return reply(home, 200, CACHE_HOME); // ⓓ
  // ⓔ — 동 목록이 필요했는데 실패했으면 짧게만 굳힌다(보완 F9).
  return reply(page, 200, wantSiblings && siblings === null ? CACHE_PARTIAL : CACHE_BUILDING);
}
