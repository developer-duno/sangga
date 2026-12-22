/*
  건물 주소(`/?sgg=&bld=`)의 첫 HTML 머리글·소개문을 그 건물 것으로 바꾸는 순수 함수(결정 0037).

  왜 필요한가
  -----------
  건물 주소를 열어도 첫 HTML 은 첫 화면과 같아서(제목·설명·canonical 전부 첫 화면) 구글이 건물
  페이지를 전부 첫 화면 하나로 합쳤다. 카카오톡·AI 봇은 JS 를 안 돌려 화면이 바꾼 제목도 못 본다.
  그래서 서버 조각(`api/building.ts` → `buildingHandler.ts`)이 같은 index.html 을 가져와 이 함수로
  **머리글과 소개문만** 바꿔 돌려준다. 사람·봇 모두 같은 HTML 이다(봇 전용 분기 금지 — 구글 '우회책').

  ⛔ 이 파일은 함수 런타임에서도 돈다 — React·import.meta·다른 모듈 import 0(혼자 선다).
  ⛔ 뷰(`api.v_floor_stack`)에 있는 사실만 쓴다 — 지어낸 숫자·금지어(절대 규칙 2) 0.
  ⛔ 치환은 태그마다 **정확히 1번** — 첫 HTML 에 같은 태그가 0개·2개면 throw(봇마다 아무거나 고른다).
  ⓘ 사이트 이름·정식 주소는 `seo.ts`·`index.html` 과 같은 글자다(시험이 대조한다).
  ⓘ 결정 0042 — h1(`h1.seo-title`)도 건물 이름으로 · 같은 땅 여러 동은 이름에 동 구분(`dongSuffix`) ·
    소개문 뒤 빈 `nav.seo-links` 에 진짜 내부 링크 · 빈 자리 주석 `<!--seo-breadcrumb-->` 를 빵부스러기 JSON-LD 로.
    치환 자리는 전부 `index.html` 에 미리 둔 것이고 규칙(정확히 1번 · 함수 치환 · 뷰·함수 값만)은 그대로다.
*/

export const SITE_ORIGIN = 'https://xn--o39a90bi5t73ggug.com';
export const SITE_NAME = '그상가얼마';

/** 소개문 층 목록에 싣는 최대 층 수. 넘으면 끝에 ` 외 N층`. */
export const MAX_INTRO_FLOORS = 12;

/** 주소의 `bld` 꼴 — `src/lib/urlState.ts` 의 BLD_RE 와 같다. */
const BLD_RE = /^\d{19}_\d{1,32}$/;

/**
 * 주거·부속 용도 이름(👤 2026-10-09 19:1x 재결정 — 색인 대상 = 비주거 층이 하나라도 있는 건물).
 * ⛔ `scripts/build_sitemap.py` 의 RESIDENTIAL_RE 와 **글자까지 같아야** 한다(tests/test_build_sitemap.py 가 대조).
 */
export const RESIDENTIAL_RE = /(주택|주거|아파트|다세대|연립|기숙사|주차|기계|전기|계단|승강|옥탑|부속|창고|관리|경비|대피|물탱크|펌프|발전|보일러|쓰레기|분리수거)/;

/**
 * 단지 공용 공간(부대·복리·마을공동시설·공중화장실)과 유치원·어린이집·보육·노인시설 — 이것만 있는 건물도 검색에서 뺀다
 * (👤 2026-10-27 · 상가 사이트에 내용이 거의 같은 단지 동 페이지가 줄지어 서지 않게 · 화면은 그대로).
 * 단 이름에 `SHOP_NAME_RE`(상가)가 든 건물은 남긴다 — 단지 안 상가동이 대장에 '부대시설'로만 적힌 일이 있다(아남아파트상가동 등).
 * ⛔ 두 상수 모두 `scripts/build_sitemap.py` 와 **글자까지 같아야** 한다(tests/test_build_sitemap.py 가 대조).
 */
export const AMENITY_RE = /(부대|복리|마을공동|화장실|유치원|어린이집|보육|노인)/;
export const SHOP_NAME_RE = /(상가)/;

/**
 * 이름에 글자(한글 음절·호환 자모·영문·한자)가 하나라도 있나 — 하나도 없으면(「.」「1」「---------」) 첫 HTML 도 noindex
 * (👤 2026-10-19 「단다」 — 사이트맵·구 허브에서 뺀 것과 같은 뜻을 끝까지).
 * ⛔ `scripts/build_sitemap.py` 의 NAME_LETTER_RE 와 **글자까지 같아야** 한다(tests/test_build_sitemap.py 가 대조).
 * ⛔ 범위는 이스케이프 표기(역슬래시 u + 16진 넷)로만 적는다 — 소스에 드문 글자를 직접 넣지 않는다(편집 도구가 표기를 글자로 바꿔 넣은 일이 있다).
 */
export const NAME_LETTER_RE = /[\uac00-\ud7a3\u3131-\u3163A-Za-z\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;

const NOINDEX = '<meta name="robots" content="noindex" />';

/** 서버 조각이 뷰에서 받아 오는 칸(`select=` 와 같은 목록). */
export type BuildingRow = {
  bld_id: string;
  pnu: string;
  /** 지상 n=n / 지하 n=-n / 옥탑=99 / 불명=null. */
  floor_no: number | null;
  floor_label: string | null;
  segment_cnt: number | null;
  main_use: string | null;
  /** 그 층의 용도 구획들(면적 큰 순). 비주거 판정에 `use` 만 본다(`detail` 은 '84세대' 같은 글이라 안 본다). */
  uses: { use: string | null; detail?: string | null; area_m2?: number | null }[] | null;
  /** 화면에 보일 이름(display_nm — 개인 성명 가려짐). */
  bld_nm: string | null;
  road_addr: string | null;
  /** 같은 땅(필지)의 동 수(결정 0042) — 1 보다 크면 서버 조각이 동 목록을 한 번 더 받는다. */
  bld_cnt_in_pnu?: number | null;
};

/**
 * `list_parcel_buildings(p_pnu)` 의 한 줄 중 쓰는 칸(결정 0042) — 층 자료 있는 동만 · 연면적 큰 순.
 * `dong_nm` 은 동명칭 **원문**(성명 가림만 거친 것) — `bld_nm`(display_nm)은 '101동' 꼴을 가려 같은 땅 동끼리 같아진다.
 */
export type ParcelSibling = {
  bld_id: string;
  bld_nm: string | null;
  dong_nm: string | null;
};

/** 첫 HTML 내부 링크에 싣는 같은 땅 다른 동의 최대 수(결정 0042 H3). */
export const MAX_SIBLING_LINKS = 10;

/** `dongSuffix` 의 차례 꼴 「(같은 땅 N동 중 k번째)」로 끝나는가(설명 글 괄호 겹침 막기 · 보완 F12). */
const ORDINAL_SUFFIX_RE = /\(같은 땅 \d+동 중 \d+번째\)$/;

export type FloorFact = {
  floorNo: number | null;
  label: string;
  use: string | null;
  segments: number | null;
};

export type BuildingFacts = {
  bldId: string;
  pnu: string;
  name: string | null;
  roadAddr: string | null;
  /** 지상 최고층(옥탑 99 제외). 지상층이 없으면 0. */
  above: number;
  /** 지하 최저층의 깊이(양수). 지하층이 없으면 0. */
  below: number;
  /** 층별개요 구간 수의 합(빈 값은 0 으로 센다). */
  segments: number;
  /** floor_no 오름차순(불명은 맨 뒤). */
  floors: FloorFact[];
  /** 같은 땅 동 수(뷰 `bld_cnt_in_pnu` · 결정 0042 보완 F1·F10) — 안 왔으면 null. */
  bldCnt: number | null;
};

export function isBldId(s: string | null | undefined): boolean {
  return typeof s === 'string' && BLD_RE.test(s);
}

/** 용도 글을 나누는 자리 — 쉼표·'·'·'/'·공백(' 및 ' 도 공백으로 갈린다 · 적대 검사 🟡 2026-10-09). */
const USE_SPLIT_RE = /[,·/\s]+/;
/** 나눈 뒤 버리는 연결어 — 용도 이름이 아니다. 두 글자 미만 조각도 버린다. */
const USE_FILLER = new Set(['및', '외', '등', '기타']);

/**
 * 비주거 층이 하나라도 있나 — 행의 `main_use` 와 `uses[].use` 를 쉼표·'·'·'/'·공백으로 나눈 조각 가운데
 * 연결어(및·외·등·기타)·두 글자 미만을 뺀 것이 RESIDENTIAL_RE 에 안 걸리면 true.
 * false 면 머리글은 그 건물 것으로 바꾸되 noindex(카카오톡 미리보기는 건물 것 · 구글은 안 담는다).
 */
export function isNonResidential(rows: BuildingRow[], name: string | null = null): boolean {
  const shopName = name !== null && SHOP_NAME_RE.test(name);
  for (const r of rows) {
    const names = [r.main_use, ...(r.uses ?? []).map((u) => u?.use ?? null)];
    for (const name of names) {
      if (typeof name !== 'string') continue;
      for (const piece of name.split(USE_SPLIT_RE)) {
        const t = piece.trim();
        if (t.length < 2 || USE_FILLER.has(t)) continue;
        if (!RESIDENTIAL_RE.test(t) && (shopName || !AMENITY_RE.test(t))) return true;
      }
    }
  }
  return false;
}

/** `</head>` 앞에 한 줄 — 앞 줄의 줄바꿈(LF·CRLF)과 들여쓰기를 따른다. */
function withHeadLine(html: string, line: string): string {
  if (/(\r?\n)([ \t]*)<\/head>/.test(html)) {
    return html.replace(/(\r?\n)([ \t]*)<\/head>/, (_m, nl: string, ind: string) => `${nl}${ind}  ${line}${nl}${ind}</head>`);
  }
  return html.replace('</head>', () => `${line}</head>`);
}

export function withNoindex(html: string): string {
  return withHeadLine(html, NOINDEX);
}

/**
 * 첫 화면 HTML 에 이 배포의 번호 한 줄을 심는다(결정 0047 보완 · 빌드 때 `vite.config.ts` 가 부른다) — 서버 조각이 받은 HTML 이
 * 자기 배포 것인지 견준다(`buildingHandler.ts` 의 `fetchHome`). 번호가 없거나(로컬·CI) 꼴이 낯설면 아무것도 안 심는다.
 * ⓘ 비밀이 아니다 — Vercel 이 주소(`?dpl=`)와 머리에 실어 브라우저로 주고받는 값이다(skew-protection 문서).
 */
export function stampDeploymentId(html: string, id: string | undefined): string {
  return id && /^[\w-]+$/.test(id) ? withHeadLine(html, `<meta name="deployment-id" content="${id}" />`) : html;
}

/** `stampDeploymentId` 가 심은 번호 — 없으면 null. */
export function readDeploymentId(html: string): string | null {
  return /<meta name="deployment-id" content="([\w-]+)" \/>/.exec(html)?.[1] ?? null;
}

function clean(s: string | null | undefined): string | null {
  if (typeof s !== 'string') return null;
  const t = s.trim();
  return t ? t : null;
}

function floorName(floorNo: number | null, label: string | null): string {
  const l = clean(label);
  if (l) return l;
  if (floorNo === null) return '층 불명';
  if (floorNo === 99) return '옥탑';
  if (floorNo < 0) return `지하${-floorNo}층`;
  return `${floorNo}층`;
}

/** 층 행들을 건물 한 채의 사실로 접는다. 행이 없으면 null. */
export function buildingFacts(rows: BuildingRow[]): BuildingFacts | null {
  if (rows.length === 0) return null;
  const head = rows[0];
  // ⛔ 층수 규칙은 `restoreBuilding.ts`(= 검색 서버 search_buildings) 그대로 — 옥탑 99 를 뺀 min/max.
  //    지상 n = max(>0 일 때) · 지하 m = -min(<0 일 때). 새 규칙을 만들지 않는다(시험이 두 함수를 대조한다).
  //    ⓘ 그 파일을 import 하지 않는 것은 이 파일이 함수 런타임에서 혼자 서야 해서다.
  let min: number | null = null;
  let max: number | null = null;
  let segments = 0;
  for (const r of rows) {
    segments += r.segment_cnt ?? 0;
    if (r.floor_no === null || r.floor_no === 99) continue;
    if (min === null || r.floor_no < min) min = r.floor_no;
    if (max === null || r.floor_no > max) max = r.floor_no;
  }
  const above = max !== null && max > 0 ? max : 0;
  const below = min !== null && min < 0 ? -min : 0;
  const sorted = rows
    .map((r, i) => ({ r, i }))
    .sort((a, b) => {
      const x = a.r.floor_no;
      const y = b.r.floor_no;
      if (x === null && y === null) return a.i - b.i;
      if (x === null) return 1;
      if (y === null) return -1;
      return x - y || a.i - b.i;
    });
  return {
    bldId: head.bld_id,
    pnu: head.pnu,
    name: clean(head.bld_nm),
    roadAddr: clean(head.road_addr),
    above,
    below,
    segments,
    floors: sorted.map(({ r }) => ({
      floorNo: r.floor_no,
      label: floorName(r.floor_no, r.floor_label),
      use: clean(r.main_use),
      segments: r.segment_cnt,
    })),
    bldCnt: typeof head.bld_cnt_in_pnu === 'number' ? head.bld_cnt_in_pnu : null,
  };
}

export function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/** 정식 주소(이스케이프 전) — `?sgg=<pnu 앞 5자리>&bld=<id>`. */
export function buildingCanonical(pnu: string, bldId: string): string {
  return `${SITE_ORIGIN}/?sgg=${pnu.slice(0, 5)}&bld=${bldId}`;
}

/** 도로명주소에서 첫 낱말(시·도)만 뗀다. 한 낱말뿐이면 그대로. */
export function shortAddr(roadAddr: string): string {
  const parts = roadAddr.trim().split(/\s+/);
  return parts.length > 1 ? parts.slice(1).join(' ') : parts[0];
}

/** 받침이 있으면 '은', 없으면 '는', 한글이 아니면 '은(는)'. */
export function topicJosa(word: string): string {
  const code = word.charCodeAt(word.length - 1);
  if (code >= 0xac00 && code <= 0xd7a3) return (code - 0xac00) % 28 === 0 ? '는' : '은';
  return '은(는)';
}

function floorsPhrase(f: BuildingFacts): string {
  const parts: string[] = [];
  if (f.above > 0) parts.push(`지상 ${f.above}층`);
  if (f.below > 0) parts.push(`지하 ${f.below}층`);
  return parts.join('·');
}

export function buildingTitle(f: BuildingFacts & { name: string }): string {
  return f.roadAddr
    ? `${f.name} — ${shortAddr(f.roadAddr)} | ${SITE_NAME}`
    : `${f.name} | ${SITE_NAME}`;
}

export function buildingDescription(f: BuildingFacts & { name: string }): string {
  // 이름이 동 구분 「(같은 땅 N동 중 k번째)」로 끝나면 괄호가 겹치지 않게 「 — 주소」 꼴(결정 0042 보완 F12 · 원래 괄호로 끝나는 이름은 그대로).
  const who = f.roadAddr
    ? ORDINAL_SUFFIX_RE.test(f.name)
      ? `${f.name} — ${f.roadAddr}`
      : `${f.name}(${f.roadAddr})`
    : f.name;
  const phrase = floorsPhrase(f);
  const shape = phrase ? `${phrase}, 층별개요 구간 ${f.segments}개.` : `층별개요 구간 ${f.segments}개.`;
  return (
    `${who}의 층별 용도·면적·점포를 건축물대장 층별개요로 쌓아 보여 줍니다. ${shape} ` +
    '실거래 기록, 둘레 업종 분포, 상권 임대 동향(공표값)까지 공공데이터로 봅니다. 무료 · 로그인 없음.'
  );
}

export function buildingIntro(f: BuildingFacts & { name: string }): string {
  const phrase = floorsPhrase(f);
  const where = f.roadAddr ? ` ${f.roadAddr}에 있는` : '';
  const shape = phrase ? ` ${phrase}` : '';
  const shown = f.floors.slice(0, MAX_INTRO_FLOORS).map((x) => {
    const use = x.use ? ` ${x.use}` : '';
    const seg = x.segments !== null ? `(구간 ${x.segments})` : '';
    return `${x.label}${use}${seg}`;
  });
  const rest = f.floors.length - shown.length;
  const list = shown.join(' · ') + (rest > 0 ? ` 외 ${rest}층` : '');
  return (
    `${f.name}${topicJosa(f.name)}${where}${shape} 건물입니다. ` +
    `${SITE_NAME}는 이 건물의 층마다 용도·면적·점포를 건축물대장 층별개요로 쌓아 보여 주고, ` +
    '실거래 기록, 둘레 500m 와 속한 상권의 업종 분포, 부동산원이 조사한 상권 임대료(조사 대상 상권인 건물만), ' +
    `서울시가 공표한 상권 개업·폐업(서울만)을 함께 봅니다. 층별 구성: ${list}.`
  );
}

export function buildingJsonLd(f: BuildingFacts & { name: string }): string {
  const url = buildingCanonical(f.pnu, f.bldId);
  const place: Record<string, unknown> = { '@type': 'Place', name: f.name };
  if (f.roadAddr) {
    place.address = { '@type': 'PostalAddress', streetAddress: f.roadAddr, addressCountry: 'KR' };
  }
  const ld = {
    '@context': 'https://schema.org',
    '@type': 'WebPage',
    name: buildingTitle(f),
    url,
    description: buildingDescription(f),
    inLanguage: 'ko',
    isPartOf: { '@type': 'WebApplication', name: SITE_NAME, url: `${SITE_ORIGIN}/` },
    about: place,
  };
  // `</script>` 로 덩어리를 빠져나가지 못하게 `<` 를 JSON 이스케이프로 바꾼다.
  return JSON.stringify(ld).replace(/</g, '\\u003c');
}

// ── 결정 0042 — 같은 땅 동 구분 · 내부 링크 · 빵부스러기 ─────────────────────────

/**
 * 같은 땅 여러 동일 때 이름 뒤에 붙일 동 구분(결정 0042 H2). 붙일 것이 없으면 null.
 * - 동 목록이 2줄 미만이거나 그 동이 목록에 없으면 null(구분 없이 지금 제목).
 * - 원문 `dong_nm` 이 있고 그 땅에서 **하나뿐**이면 그 글자(「101동」) — 이름에 이미 들어 있으면(이름이 동명칭으로
 *   대신된 동) null(「101동 101동」이 되지 않게 · 이름 자체가 이미 다르다).
 * - 비었거나 같은 동명칭이 둘 이상이면 「(같은 땅 N동 중 k번째)」 — N = **뷰의 `bld_cnt_in_pnu`**(`bldCnt` · 화면 「이 땅에 N동」과
 *   같은 수 — 함수는 층 자료 있는 동만 주어 줄 수가 더 적을 수 있다 · 결정 0042 보완 F1) · 없으면 목록 줄 수 · k = 함수가 준 차례(연면적 큰 순).
 * ⛔ 첫 HTML 제목·h1 과 화면 탭 제목(`seo.ts` `pageTitle`)·화면 h1 이 **같은 함수**를 쓴다 — 갈리면 구글은 화면이 그린 것을 본다.
 */
export function dongSuffix(
  bldId: string,
  siblings: readonly ParcelSibling[] | null | undefined,
  bldCnt?: number | null,
): string | null {
  if (!siblings || siblings.length < 2) return null;
  const k = siblings.findIndex((s) => s.bld_id === bldId);
  if (k < 0) return null;
  const self = siblings[k];
  const dong = clean(self.dong_nm);
  if (dong && siblings.filter((s) => clean(s.dong_nm) === dong).length === 1) {
    return nameHasDong(clean(self.bld_nm), dong) ? null : dong;
  }
  const n = typeof bldCnt === 'number' && bldCnt > 0 ? bldCnt : siblings.length;
  return `(같은 땅 ${n}동 중 ${k + 1}번째)`;
}

/**
 * 이름이 이미 그 동명칭을 담았나(보완 F5) — 낱말로 들었거나(공백으로 갈린 한 낱말), 이름 **끝**에 붙었고 바로 앞 글자가
 * 숫자·영문이 아닐 때만. 「제1동상가」·「제11동」은 「1동」을 담은 것이 아니다(가운데 · 앞이 숫자).
 */
function nameHasDong(name: string | null, dong: string): boolean {
  if (!name) return false;
  if (name.split(/\s+/).includes(dong)) return true;
  if (!name.endsWith(dong)) return false;
  const before = name.charAt(name.length - dong.length - 1);
  return before === '' || !/[0-9A-Za-z]/.test(before);
}

/** 이름 + 동 구분 — 링크 글자·제목 이름. 이름도 구분도 없으면 화면과 같은 「(이름 없는 건물)」. */
export function siblingName(s: ParcelSibling, siblings: readonly ParcelSibling[], bldCnt?: number | null): string {
  return [clean(s.bld_nm), dongSuffix(s.bld_id, siblings, bldCnt)].filter(Boolean).join(' ') || '(이름 없는 건물)';
}

/**
 * 같은 땅 다른 동 링크로 실을 동들(보완 F2) — **자기 차례 앞뒤 창**: 자기를 뺀 목록에서 자기 자리를 가운데로 최대 `max`개
 * (앞 5 · 뒤 5 · 끝에 닿으면 반대쪽으로 채운다). 큰 동 10개 고정이면 102동 땅의 작은 동끼리는 아무 링크도 못 받는다 —
 * 창이면 차례로 이어져 모든 동이 사슬로 닿는다. 첫 HTML(`seoLinksInner`)·화면(FloorStack)이 같은 함수를 쓴다.
 * 자기가 목록에 없으면 앞에서부터. 목록이 2줄 미만이면 빈 배열.
 */
export function siblingWindow<T extends ParcelSibling>(
  bldId: string,
  siblings: readonly T[] | null | undefined,
  max: number = MAX_SIBLING_LINKS,
): T[] {
  if (!siblings || siblings.length < 2) return [];
  const k = Math.max(0, siblings.findIndex((s) => s.bld_id === bldId));
  const others = siblings.filter((s) => s.bld_id !== bldId);
  const lo = Math.min(Math.max(0, k - Math.floor(max / 2)), Math.max(0, others.length - max));
  return others.slice(lo, lo + max);
}

/**
 * 「외 N동」의 N(보완 F10) — 뷰 `bld_cnt_in_pnu` 에서 자기와 보인 링크 수를 뺀 것(뷰가 없으면 목록 줄 수로) · 0 이하면 0.
 * 첫 HTML·화면이 같은 셈을 쓴다.
 */
export function moreDongCount(bldCnt: number | null | undefined, siblings: readonly ParcelSibling[], shown: number): number {
  const total = typeof bldCnt === 'number' && bldCnt > 0 ? bldCnt : siblings.length;
  return Math.max(0, total - 1 - shown);
}

/** 도로명주소 둘째 낱말이 구·군·시로 끝나면 그 이름(「서대문구」) — 아니면 null(지어내지 않는다). */
export function guNameFromRoad(roadAddr: string | null | undefined): string | null {
  const parts = roadAddr?.trim().split(/\s+/) ?? [];
  return parts.length > 2 && /[구군시]$/.test(parts[1]) ? parts[1] : null;
}

/** 구 입구 주소(이스케이프 전 · 상대) — `/?sgg=<pnu 앞 5자리>`. */
function guPath(pnu: string): string {
  return `/?sgg=${pnu.slice(0, 5)}`;
}

/**
 * 첫 HTML 소개문 뒤 내부 링크 묶음의 **안쪽**(결정 0042 H3) — 이미 이스케이프된 HTML.
 * ⓐ 같은 땅 다른 동(자기 차례 앞뒤 창 최대 10 · 넘치면 「외 N동」) ⓑ 「○○구 상가 건물 찾기」 ⓒ 「첫 화면」.
 * 글자는 뷰·함수 값과 정한 틀뿐. 구 이름을 도로명에서 못 얻으면 ⓑ 는 「같은 구 상가 건물 찾기」.
 */
export function seoLinksInner(f: BuildingFacts, siblings: readonly ParcelSibling[] | null | undefined): string {
  const parts: string[] = [];
  const others = siblingWindow(f.bldId, siblings);
  if (others.length > 0 && siblings) {
    const links = others.map(
      (s) =>
        `<a href="${escapeHtml(`/?sgg=${f.pnu.slice(0, 5)}&bld=${s.bld_id}`)}">${escapeHtml(siblingName(s, siblings, f.bldCnt))}</a>`,
    );
    const more = moreDongCount(f.bldCnt, siblings, others.length);
    parts.push(`<p>같은 땅 다른 동: ${links.join(' · ')}${more > 0 ? ` 외 ${more}동` : ''}</p>`);
  }
  const gu = guNameFromRoad(f.roadAddr);
  parts.push(
    `<p><a href="${escapeHtml(guPath(f.pnu))}">${escapeHtml(gu ? `${gu} 상가 건물 찾기` : '같은 구 상가 건물 찾기')}</a>` +
      ' · <a href="/">첫 화면</a></p>',
  );
  return parts.join('');
}

/** 빵부스러기 JSON-LD(결정 0042 H6) — 첫 화면 → ○○구 → 건물. 구 이름을 못 얻으면 가운데를 뺀다. */
export function breadcrumbJsonLd(f: BuildingFacts & { name: string }): string {
  const items: { name: string; item: string }[] = [{ name: SITE_NAME, item: `${SITE_ORIGIN}/` }];
  const gu = guNameFromRoad(f.roadAddr);
  if (gu) items.push({ name: gu, item: `${SITE_ORIGIN}${guPath(f.pnu)}` });
  items.push({ name: f.name, item: buildingCanonical(f.pnu, f.bldId) });
  const ld = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: items.map((x, i) => ({ '@type': 'ListItem', position: i + 1, name: x.name, item: x.item })),
  };
  return JSON.stringify(ld).replace(/</g, '\\u003c');
}

/**
 * `pattern`(g 플래그)이 html 에 **정확히 1번** 나올 때만 바꾼다. 0번·2번+ 이면 throw.
 * 치환 글자는 함수로 넘긴다 — 문자열로 넘기면 `$&`·`$1` 이 특수 패턴으로 읽힌다.
 */
export function replaceExactlyOnce(html: string, pattern: RegExp, replacement: string, what: string): string {
  const n = html.match(pattern)?.length ?? 0;
  if (n !== 1) throw new Error(`첫 HTML 의 ${what} 개수가 ${n}개 — 정확히 1개여야 바꿀 수 있습니다`);
  return html.replace(pattern, () => replacement);
}

function metaPattern(attr: 'name' | 'property', key: string): RegExp {
  return new RegExp(`<meta ${attr}="${key}" content="[^"]*"`, 'g');
}

/**
 * 첫 화면 HTML 의 머리글·소개문을 그 건물 것으로 바꾼다.
 * 행이 없거나 이름이 없으면 null(호출부가 첫 화면 HTML 을 그대로 쓴다).
 * 바꿀 태그가 정확히 1개가 아니면 throw.
 * 비주거 층이 없거나(`isNonResidential` false) 이름에 글자가 하나도 없으면(`NAME_LETTER_RE`) `</head>` 앞에 noindex 한 줄을 더한다.
 * `siblings`(결정 0042) = 같은 땅 동 목록(`list_parcel_buildings` · 없거나 실패면 null) — 있으면 제목·설명·og·
 * JSON-LD·h1 의 이름에 동 구분을 붙이고 내부 링크에 다른 동을 싣는다. 소개문은 원래 이름 그대로.
 */
export function renderBuildingHtml(
  homeHtml: string,
  rows: BuildingRow[],
  siblings: readonly ParcelSibling[] | null = null,
): string | null {
  const facts = buildingFacts(rows);
  if (!facts || !facts.name) return null;
  const suffix = dongSuffix(facts.bldId, siblings, facts.bldCnt);
  // 제목 이름 = 이름 + 동 구분(결정 0042 H2) · 소개문만 원래 이름(문장 조사가 이름에 맞춰져 있다).
  const f = { ...facts, name: suffix ? `${facts.name} ${suffix}` : facts.name };

  const title = escapeHtml(buildingTitle(f));
  const desc = escapeHtml(buildingDescription(f));
  const url = escapeHtml(buildingCanonical(f.pnu, f.bldId));
  const intro = escapeHtml(buildingIntro({ ...facts, name: facts.name }));
  const h1 = escapeHtml(f.name);
  const links = seoLinksInner(facts, siblings);

  let html = homeHtml;
  html = replaceExactlyOnce(html, /<title>[^<]*<\/title>/g, `<title>${title}</title>`, '<title>');
  html = replaceExactlyOnce(html, metaPattern('name', 'description'), `<meta name="description" content="${desc}"`, 'description');
  html = replaceExactlyOnce(html, /<link rel="canonical" href="[^"]*"/g, `<link rel="canonical" href="${url}"`, 'canonical');
  html = replaceExactlyOnce(html, metaPattern('property', 'og:title'), `<meta property="og:title" content="${title}"`, 'og:title');
  html = replaceExactlyOnce(html, metaPattern('property', 'og:description'), `<meta property="og:description" content="${desc}"`, 'og:description');
  html = replaceExactlyOnce(html, metaPattern('property', 'og:url'), `<meta property="og:url" content="${url}"`, 'og:url');
  html = replaceExactlyOnce(html, metaPattern('name', 'twitter:title'), `<meta name="twitter:title" content="${title}"`, 'twitter:title');
  html = replaceExactlyOnce(html, metaPattern('name', 'twitter:description'), `<meta name="twitter:description" content="${desc}"`, 'twitter:description');
  html = replaceExactlyOnce(
    html,
    /<script type="application\/ld\+json">[\s\S]*?<\/script>/g,
    `<script type="application/ld+json">${buildingJsonLd(f)}</script>`,
    'JSON-LD',
  );
  // 빵부스러기(결정 0042 H6) — 위 JSON-LD 치환 **뒤에** 빈 자리 주석을 바꾼다(앞에서 바꾸면 덩어리가 둘이라 위 가드가 throw).
  html = replaceExactlyOnce(
    html,
    /<!--seo-breadcrumb-->/g,
    `<script type="application/ld+json">${breadcrumbJsonLd(f)}</script>`,
    '빵부스러기 자리',
  );
  html = replaceExactlyOnce(html, /<h1 class="seo-title">[^<]*<\/h1>/g, `<h1 class="seo-title">${h1}</h1>`, 'h1');
  html = replaceExactlyOnce(html, /<p class="seo-intro">[\s\S]*?<\/p>/g, `<p class="seo-intro">${intro}</p>`, '소개문');
  html = replaceExactlyOnce(
    html,
    /<nav class="seo-links"[^>]*>[\s\S]*?<\/nav>/g,
    `<nav class="seo-links" aria-label="관련 페이지">${links}</nav>`,
    '내부 링크 자리',
  );
  // 비주거 층이 없는 건물(아파트 동 등) **또는** 이름에 글자가 하나도 없는 건물(「.」「1」 — 👤 2026-10-19) —
  // 미리보기는 건물 것이되 검색 색인에는 안 담는다. 이름은 동 구분을 붙이기 전 원래 이름(사이트맵이 보는 `display_nm` 과 같은 칸) —
  // 붙인 뒤 이름으로 보면 「(같은 땅 3동 중 2번째)」의 한글 때문에 늘 통과한다.
  return isNonResidential(rows, facts.name) && NAME_LETTER_RE.test(facts.name) ? html : withNoindex(html);
}
