/*
  브라우저 탭 제목의 정본(👤 2026-10-09 — 검색·AI 노출 기본 세팅).

  ⛔ `HOME_TITLE` 은 `index.html` 의 `<title>` 과 글자가 같아야 한다 — 첫 HTML(검색 봇·카카오톡이
     읽는 것)과 화면이 띄운 뒤의 탭 제목이 갈리면 안 된다. `tests/test_seo_head.py` 가 둘을 대조한다.
  ⛔ '서울·대전'은 서버 목록이 아니라 글자라 저절로 안 따라온다 — 열린 지역이 늘면
     `index.html`·`public/og-image.png`(scripts/make_og_image.py)·`public/site.webmanifest` description·`tests/test_seo_head.py`·이 파일을 함께 고친다.
*/

import { SITE_ORIGIN, shortAddr } from './buildingHead';

export const SITE_NAME = '그상가얼마';

/** 사람이 읽는 주소 글자 — 브라우저·검색이 쓰는 꼴(`SITE_ORIGIN` 의 xn-- 주소)과 같은 곳이다. */
export const SITE_DISPLAY_HOST = '그상가얼마.com';

export const HOME_TITLE = '그상가얼마 — 서울·대전 상가 건물 층별 공공데이터';

/**
 * 건물을 골랐으면 서버 조각(결정 0037)의 첫 HTML 제목과 **같은 꼴** —
 * `<이름> — <도로명에서 시·도를 뗀 것> | 그상가얼마`, 도로명이 없으면 `<이름> | 그상가얼마`.
 * 이름이 없으면(없음·빈 이름) 첫 화면 제목.
 * ⛔ 주소 줄이기는 `buildingHead.ts` 의 `shortAddr` 하나를 함께 쓴다 — 따로 만들면 탭 제목과 첫 HTML 제목이 갈린다.
 * `dong`(결정 0042) = 같은 땅 여러 동의 동 구분(`buildingHead.ts` 의 `dongSuffix` 가 만든 것) — 있으면 이름 뒤에 붙인다
 * (화면이 동 목록을 받기 전이면 없다 · 받은 뒤 첫 HTML 제목과 같아진다).
 */
export function pageTitle(bldNm: string | null | undefined, roadAddr?: string | null, dong?: string | null): string {
  const bare = bldNm?.trim();
  if (!bare) return HOME_TITLE;
  const name = dong ? `${bare} ${dong}` : bare;
  const road = roadAddr?.trim();
  return road ? `${name} — ${shortAddr(road)} | ${SITE_NAME}` : `${name} | ${SITE_NAME}`;
}

/**
 * 종이에 찍을 주소 — 브라우저는 한글 주소를 `https://xn--…` 로 돌려줘 사람이 읽거나 옮겨 적을 수 없다.
 * 우리 정식 주소일 때만 호스트 글자를 한글로 바꾸고(뒤의 건물 번호는 그대로), 다른 주소(옛 주소·미리보기·로컬)는 그대로 둔다.
 */
export function printableUrl(url: string): string {
  return url === SITE_ORIGIN || url.startsWith(`${SITE_ORIGIN}/`)
    ? `https://${SITE_DISPLAY_HOST}${url.slice(SITE_ORIGIN.length)}`
    : url;
}
