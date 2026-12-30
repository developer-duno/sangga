import { COUNT_USAGE_FN } from './appConstants';
import { OLD_SITE_HOST, SITE_HOST } from './buildingHandler';
import { seoulToday } from './dataFreshness';
import type { CardKey, ViewerRole } from './sectionCards';
import { supabase } from './supabase';
import { parseAppUrl } from './urlState';
import { PHONE_QUERY } from './useIsPhone';

/**
 * 방문 세는 장치(결정 0048 물결 2) — 「몇 번 열렸나 · 사람이 썼나 · 무엇을 눌렀나」를 날짜별 합계에 +1 한다.
 *
 * ⛔ **보내는 것은 정해 둔 낱말뿐이다**(사건 · 세부 · 들어온 길 · 기기 · 처음/다시). 건물 번호·검색어·주소는 안 보낸다.
 * ⛔ **세기는 화면을 못 흔든다** — 막히거나 실패해도 조용히 넘기고 다시 보내지 않는다. 예외도 여기서 삼킨다.
 * ⛔ `page_open` 말고는 **사람 몸짓이 한 번 있은 뒤에만** 나간다(로봇이 여는 화면과 가르는 자다).
 * ⓘ `main.tsx` 가 App 보다 먼저 들여온다 — App 이 주소를 다시 쓰기 전에 첫 주소와 `nocount` 를 읽고, `page_open` 도 들여올
 *   때 한 번 보낸다(컴포넌트 안에 두면 StrictMode 가 두 번 부른다).
 * ⓘ 한 화면에서 같은 것은 한국 날짜로 하루 한 번만 센다(열쇠 `2027-01-04|search|-`).
 *
 * 세지 않는 곳: 정식 호스트 둘이 아닌 곳(내 PC·미리보기) · 자동 조종 브라우저 · `/?nocount=1` 로 끈 기기(`=0` 으로 되켠다).
 */
export type CountEvent =
  | 'page_open'
  | 'page_engaged'
  | 'bld_open'
  | 'search'
  | 'share_copy'
  | 'print'
  | 'feedback_sent'
  | 'role_pick'
  | 'card_open';
export type RoleDetail = 'investor' | 'founder' | 'broker' | 'browse' | 'clear';
/** 역할 이름 → 서버가 받는 낱말. 큰 카드의 「그냥 둘러보기」는 `browse`, 고른 역할을 다시 눌러 끄면 `clear`. */
export const ROLE_DETAIL: Record<ViewerRole, RoleDetail> = { 투자자: 'investor', 창업자: 'founder', 중개사: 'broker' };

/** 세는 호스트 — 정식·옛 정식 둘. 글자의 자리는 `buildingHandler.ts` 하나다(묶음에는 이 두 글자만 실린다 — 나머지는 빌드가 떨군다). */
export const COUNT_HOSTS: readonly string[] = [SITE_HOST, OLD_SITE_HOST];
/** `'1'` 이면 이 기기는 안 센다. */
export const NO_COUNT_KEY = 'sangga.noCount';
/** 이 기기가 처음 온 한국 날짜. 서버로는 first/return 두 낱말만 간다. */
export const SEEN_KEY = 'sangga.seen';

/** 새로고침·뒤로/앞으로로 **다시 뜬** 화면인가. 탐색 종류를 못 읽는 브라우저(값 없음)는 새로 연 것으로 본다. */
function cameBack(navigationType: string | undefined): boolean {
  return navigationType === 'reload' || navigationType === 'back_forward';
}

/** 들어온 길. 다시 뜬 화면은 앞 화면이 어디였든 `internal`(그때 `document.referrer` 는 처음 값 그대로 남아 있다). */
export function refOf(referrer: string, navigationType: string | undefined): string {
  if (cameBack(navigationType)) return 'internal';
  if (referrer === '') return 'direct';
  let host = '';
  try {
    host = new URL(referrer).host;
  } catch {
    return 'other';
  }
  if (COUNT_HOSTS.includes(host) || host === window.location.host) return 'internal';
  if (/^(?:[\w-]+\.)*google\.(?:com|[a-z]{2}|com?\.[a-z]{2})$/.test(host)) return 'google';
  if (/^(?:[\w-]+\.)*naver\.com$/.test(host)) return 'naver';
  return 'other';
}

/** 이 화면을 셀까 — 들여올 때 한 번 정한다. */
function decideCounting(): boolean {
  const flag = new URLSearchParams(window.location.search).get('nocount');
  let off = flag === '1';
  try {
    if (flag === '1') window.localStorage.setItem(NO_COUNT_KEY, '1');
    if (flag === '0') window.localStorage.removeItem(NO_COUNT_KEY);
    off = off || window.localStorage.getItem(NO_COUNT_KEY) === '1';
  } catch {
    // 저장이 막힌 창 — 이번 화면의 주소 값만 따른다.
  }
  if (off) return false;
  // E2E 가 이 길을 시험하는 열쇠 — 개발 서버 + 자동 조종 + 저장소 표시가 다 맞을 때만. 운영 묶음에는 글자째 안 들어간다.
  if (import.meta.env.DEV && navigator.webdriver && window.localStorage.getItem('sangga.countForce') === '1') return true;
  return navigator.webdriver !== true && COUNT_HOSTS.includes(window.location.host);
}

function visitWord(today: string): 'first' | 'return' {
  try {
    const seen = window.localStorage.getItem(SEEN_KEY);
    if (seen === null) window.localStorage.setItem(SEEN_KEY, today);
    return seen !== null && seen < today ? 'return' : 'first';
  } catch {
    return 'first'; // 저장이 막힌 창 — 처음으로 세고 아무것도 남기지 않는다.
  }
}

function deviceWord(): 'phone' | 'pc' {
  return typeof window.matchMedia === 'function' && window.matchMedia(PHONE_QUERY).matches ? 'phone' : 'pc';
}

let counting = false;
let touched = false;
let entry: 'home' | 'hub' | 'bld' | 'reload' = 'home';
let ref = 'direct';
const sent = new Set<string>();
/** 몸짓 전에 링크로 열린 건물 — 첫 몸짓 때 센다. */
let waitingBld: string | null = null;
/** 그날 센 건물 번호(서로 다른 건물인지 가르는 데만 쓴다 — 저장도 전송도 안 한다). */
let bldDay = '';
let blds = new Set<string>();

export function countOnce(event: 'card_open', detail: CardKey): void;
export function countOnce(event: 'role_pick', detail: RoleDetail): void;
export function countOnce(event: Exclude<CountEvent, 'card_open' | 'role_pick'>, detail?: string): void;
export function countOnce(event: CountEvent, detail = '-'): void {
  if (!counting || (!touched && event !== 'page_open')) return;
  try {
    const today = seoulToday();
    const key = `${today}|${event}|${detail}`;
    if (sent.has(key)) return;
    sent.add(key);
    const page =
      event === 'page_open' || event === 'page_engaged'
        ? { p_ref: ref, p_device: deviceWord(), p_visit: visitWord(today) }
        : {};
    // ⛔ `.then` 을 떼지 말 것 — supabase-js 는 `then` 이 불려야 요청을 보낸다. 성공도 실패도 할 일이 없어 둘 다 빈 함수다.
    supabase.rpc(COUNT_USAGE_FN, { p_event: event, p_detail: detail, ...page }).then(
      () => {},
      () => {},
    );
  } catch {
    // 세기는 곁일이다 — 화면은 그대로 간다.
  }
}

/** 건물을 열었다 — 그날 서로 다른 첫째 = `first` · 둘째 = `second` · 셋째부터는 안 센다. */
export function countBuildingOpen(bldId: string): void {
  if (!counting) return;
  if (!touched) {
    waitingBld = bldId;
    return;
  }
  const today = seoulToday();
  if (bldDay !== today) {
    bldDay = today;
    blds = new Set();
  }
  if (blds.has(bldId) || blds.size >= 2) return;
  blds.add(bldId);
  countOnce('bld_open', blds.size === 1 ? 'first' : 'second');
}

function onGesture(e: Event) {
  if (!e.isTrusted) return; // 프로그램이 지어낸 몸짓은 사람이 아니다.
  touched = true;
  countOnce('page_engaged', entry); // 듣기를 안 거둔다 — 자정을 넘긴 화면은 다음 날 첫 몸짓에 다시 센다.
  if (waitingBld !== null) {
    const id = waitingBld;
    waitingBld = null;
    countBuildingOpen(id);
  }
}

function start() {
  if (typeof window === 'undefined') return;
  try {
    counting = decideCounting();
    if (!counting) return;
    const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined;
    const opened = parseAppUrl(window.location.search);
    // 다시 뜬 화면은 주소에 건물이 있어도 `reload` — 보던 건물을 새로고침한 것이 「건물로 바로 온 손님」으로 세어지면 안 된다.
    entry = cameBack(nav?.type) ? 'reload' : opened.bldId !== null ? 'bld' : opened.sigungu !== null ? 'hub' : 'home';
    ref = refOf(document.referrer, nav?.type);
    for (const type of ['pointerdown', 'keydown', 'touchstart', 'wheel']) {
      window.addEventListener(type, onGesture, { capture: true, passive: true });
    }
    countOnce('page_open', entry);
  } catch {
    counting = false;
  }
}

start();
