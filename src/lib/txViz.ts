/**
 * 실거래 기록 카드의 두 칸(결정 0051) — 값을 자리(%)·겹(px)으로 바꾸는 순수 함수만 둔다.
 *
 *  ① 구 단가 칸 — 층대 줄마다 절반 범위 막대 + 가운데값 줄 · 지하는 거래마다 점 하나.
 *  ② 이 땅 거래 칸 — 거래를 그 층 자리에 점으로(가로 = ㎡당 단가 · 세로 = 층) + 구 같은 층대의 절반 범위 막대 + 층마다 한 문장.
 *
 * 지키는 것(viz.ts 와 같다): DOM 을 재지 않는다(가로는 전부 % · 겹 높이만 px) · 없는 값은 0 으로 그리지 않는다 ·
 * 비율을 글자로 내지 않는다(결정 0033).
 *
 * 못 보는 것: 한 거래의 ㎡당 단가가 나머지보다 열 배쯤 크면 나머지 점이 왼쪽에 몰린다(축은 그림에 하나).
 */
import { TX_MIN_SAMPLE } from './appConstants';
import type { ParcelTransaction, SigunguBasementTx, SigunguTxStat } from '../types';
import { formatArea, formatFloor, formatManWon } from './format';
import { pctOf, rangePct } from './viz';

/**
 * 글자 폭 어림(px · 13px · 숫자는 tabular) — 넉넉하게 잡는다. 호실 크기 칸(`unitViz.ts`)이 칸 안 글자를 고를 때 쓴다.
 * 못 보는 것: 글꼴이 바뀌어 한 글자가 이 어림보다 넓어지면 넘칠 수 있다 — E2E 가 실제 상자로 다시 본다.
 */
export function txLabelWidth(text: string): number {
  let w = 4;
  for (const ch of text) {
    if (/[0-9]/.test(ch)) w += 8;
    else if (ch === ',' || ch === ' ') w += 4;
    else if (ch === '×' || ch === '~') w += 9;
    else w += 14;
  }
  return w;
}

// ── 축 ─────────────────────────────────────────────────────────────────────────

/** 가로 눈금 — `parts` = 세로선 칸 수 · `labels` = 세로선마다 글 하나(자리 % · ㎡당 원). `minor` = 좁은 칸에서 안 적는 글(종이에는 적는다). */
export type TxAxis = { max: number; parts: number; labels: Array<{ x: number; won: number; minor: boolean }> };

const AXIS_STEPS = [1, 2, 2.5, 4, 5];

/**
 * 값들 → 0 에서 시작하는 가로 눈금. 간격 = 1·2·2.5·4·5 × 10ᵏ **만 원**(정수만 — 눈금 글이 반올림돼 선과 다른 값을 말하지 않게) ·
 * 칸은 `counts`(기본 셋이나 넷) 가운데 · 끝이 가장 큰 값에 가장 가까운 것(끝 ≥ 값). 그릴 값이 없으면 null.
 * 글은 `refWidth`(px) 칸에 겹치지 않고 들어가는 것만 적는다 — 전부 → 하나 걸러(4칸·5칸) → 0 과 끝.
 */
export function txAxis(values: readonly number[], refWidth: number, counts: readonly number[] = [3, 4]): TxAxis | null {
  const man = Math.max(0, ...values) / 10_000;
  if (!(man > 0) || !Number.isFinite(man)) return null;
  const k = Math.max(0, Math.floor(Math.log10(man)) - 1);
  const [end, parts] = [10 ** k, 10 ** (k + 1)]
    .flatMap((mag) => AXIS_STEPS.map((s) => s * mag))
    .filter(Number.isInteger)
    .flatMap((step) => counts.map((n): [number, number] => [step * n, n]))
    .filter(([e]) => e >= man)
    .reduce((a, b) => (b[0] < a[0] ? b : a));
  const all = Array.from({ length: parts + 1 }, (_, n) => ({ n, x: (n / parts) * 100, won: ((end * n) / parts) * 10_000 }));
  const width = (l: { won: number }) => txLabelWidth(formatManWon(l.won));
  const fits = (every: number) => {
    const kept = all.filter((l) => l.n % every === 0);
    return kept.slice(1).every((l, m) => ((l.x - kept[m].x) / 100) * refWidth >= (width(l) + width(kept[m])) / 2);
  };
  // 세 칸만 하나 걸러 적지 않는다(0 과 끝 앞 눈금만 남는다).
  const every = [1, 2].find((e) => (e === 1 || parts > 3) && fits(e)) ?? parts;
  return { max: end * 10_000, parts, labels: all.map(({ n, x, won }) => ({ x, won, minor: n % every !== 0 })) };
}

// ── 점 겹치지 않게 놓기 ────────────────────────────────────────────────────────

/** 점 지름(px · CSS `.fstack__dot` 과 짝) · 겹의 간격 · 한 줄에 쌓는 겹 수(그 뒤로는 쌓지 않고 겹치게 둔다 — 건수는 오른쪽에 있다). */
const DOT_STEP = 13;
/**
 * 가려진 점이 있으면 「12건」과 점 수가 달라 보인다 — 그래서 넉넉히 쌓는다. 한계: 한 줄에서 같은 값이 16건을 넘으면 다시 겹친다
 * (줄 하나가 약 220px 이라 더 쌓지 않는다). 층 그림의 몰린 층은 쌓지 않고 모은다(`TX_HEAP_LAYERS`).
 */
export const TX_DOT_LAYERS = 15;
/**
 * 그림 칸의 기준 폭(px) — `deal` · `gu` = 390px 휴대폰의 칸 폭(눈금 글을 고르는 폭 · `deal` 은 점 자리도), `guDot` = 360px 휴대폰의 구 칸 폭(지하 점 자리).
 * 실제 칸이 더 넓으면 점 사이가 벌어질 뿐이고, 더 좁으면 옆 점과 조금 겹친다.
 */
export const TX_DOT_REF = { deal: 150, gu: 118, guDot: 88 } as const;

/**
 * 점마다 위아래로 비킬 거리(px · 0 = 줄 한가운데 · 양수 = 아래). 앞의 점부터 가운데 → 위 → 아래 … 차례로 빈 겹에 놓는다.
 * 겹이 다 찼으면 가장 덜 겹치는 겹에 놓는다. `big` = 그 차례의 점은 큰 점(가장 최근 거래)이라 조금 더 비킨다.
 */
export function packDots(xs: readonly number[], refWidth: number, big: number | null = null): number[] {
  const put: Array<{ x: number; y: number; big: boolean }> = [];
  xs.forEach((pct, i) => {
    const x = (pct / 100) * refWidth;
    const me = i === big;
    let best = { y: 0, room: -Infinity };
    for (let k = 0; k < TX_DOT_LAYERS; k += 1) {
      const y = k === 0 ? 0 : (k % 2 ? -1 : 1) * Math.ceil(k / 2) * DOT_STEP;
      // 한 줄에 점이 8백 개를 넘는 땅이 있다 — `Math.hypot` 은 여기서 네 배 느리다.
      let room = Infinity;
      for (const q of put) room = Math.min(room, Math.sqrt((q.x - x) ** 2 + (q.y - y) ** 2) - (me || q.big ? DOT_STEP + 3 : DOT_STEP));
      if (room > best.room + 1e-9) best = { y, room };
      if (room >= -1e-9) break;
    }
    put.push({ x, y: best.y, big: me });
  });
  return put.map((q) => q.y);
}

/** 점 하나의 진하기 — 겹친 만큼 진해진다(종이에 투명한 점을 겹쳐 놓은 것과 같은 셈). */
const DOT_ALPHA = 0.38;

/** 쌓지 않고 한 줄에 겹쳐 놓는 점 — 가로 1% 안의 거래를 점 하나로 모으고, 모인 만큼 진하다(`o` 0~1). 몇백 건이어도 점은 101개를 안 넘는다. */
export function heapDots(units: readonly number[], maxWon: number | null): Array<{ x: number; o: number }> {
  const at = new Map<number, number>();
  for (const v of units) {
    const x = Math.round(pctOf(v, maxWon) ?? 0);
    at.set(x, (at.get(x) ?? 0) + 1);
  }
  return [...at].map(([x, n]) => ({ x, o: Math.round((1 - (1 - DOT_ALPHA) ** n) * 100) / 100 }));
}

/** 겹을 담는 줄 높이(px) — 한 겹이면 34. 줄의 최소 높이는 CSS 가 정한다. */
function rowHeight(ys: readonly number[]): number {
  return Math.max(0, ...ys.map(Math.abs)) * 2 + 34;
}

/** 값들의 폭 「453~1,141만」 — 값이 하나뿐이면 「962만」, 없으면 null. */
export function txRangeText(units: readonly number[]): string | null {
  if (units.length === 0) return null;
  const lo = formatManWon(Math.min(...units));
  const hi = formatManWon(Math.max(...units));
  return lo === hi ? lo : `${lo.replace(/만$/, '')}~${hi}`;
}

// ── ① 구 단가 칸 ────────────────────────────────────────────────────────────────

/**
 * 층 → 구 실거래 층대 이름(Stage A · `mv_sigungu_tx_stats` 의 정의 그대로 — 옥탑 99 는 '3층이상').
 * ⓘ 층 번호 0 은 없다(절대 규칙 4) — 들어오면 '3층이상' 으로 가지 않게 null.
 */
export function txBandOf(floorNo: number): string | null {
  if (floorNo < 0) return '지하';
  if (floorNo === 1) return '1층';
  if (floorNo === 2) return '2층';
  if (floorNo >= 3) return '3층이상';
  return null;
}

/**
 * 층대 줄이 가운데값을 내나 — 구 단가 칸 · 층별 공표값 카드(`floorGap.ts`) · 역할 요약 판(`roleSummary.ts`)이 이 함수 하나로 가린다.
 * 표본 `TX_MIN_SAMPLE` 건 이상 + 가운데값이 있어야 한다. ⛔ **「지하」는 표본이 몇이든 내지 않는다** — 지금 나오는 지하 거래는
 * 건물 몇 곳의 것이라 구의 값으로 읽히면 안 된다(결정 0051 · 👤 결정 42).
 */
export function txStatShowsValue(s: SigunguTxStat): boolean {
  return s.floor_band !== '지하' && s.n >= TX_MIN_SAMPLE && s.median_unit_price !== null;
}

/** 표본은 `TX_MIN_SAMPLE` 건 이상인데 가운데값을 내지 않는 층대(지하)의 글. */
export const TX_NO_MEDIAN = '가운데값 없음';

/** 값을 안 내는 층대의 까닭 글 — 표본이 찼는데 「표본 부족」이라 적으면 사실이 아니다. */
export function txNoValueText(s: SigunguTxStat): string {
  return s.n >= TX_MIN_SAMPLE ? TX_NO_MEDIAN : '표본 부족';
}

/** 구 단가 칸의 가로 눈금 — 값을 내는 줄의 가운데값·절반 범위 끝과 지하 점 가운데 가장 큰 값. 없으면 null(그림 없이 글만). */
export function txBandAxis(stats: readonly SigunguTxStat[], basement: readonly SigunguBasementTx[] = []): TxAxis | null {
  return txAxis([
    ...stats.filter(txStatShowsValue).flatMap((s) => [s.median_unit_price as number, s.p75_unit_price ?? 0]),
    ...basement.map((t) => t.unit_price),
  ], TX_DOT_REF.gu);
}

/** 한 줄의 그림 — 막대(p25~p75) + 가운데값 줄 · 줄만(사분위가 없거나 폭 0) · 없음. 자리·폭은 축 0~끝 위 %. */
export type TxBandMark =
  | { kind: 'none' }
  | { kind: 'tick'; x: number }
  | { kind: 'band'; left: number; width: number; x: number };

/**
 * 층대 줄 하나 → 그림. 값을 안 내는 줄은 `none`(까닭 글 「표본 부족」이 오른쪽에 있다 · 0 으로 안 그린다).
 * p25·p75 가 없거나 p25 > p75·같은 값이면 막대 없이 줄만(폭 0 막대를 최소 폭으로 키우지 않는다).
 */
export function txBandMark(s: SigunguTxStat, maxWon: number | null): TxBandMark {
  if (!txStatShowsValue(s)) return { kind: 'none' };
  const x = pctOf(s.median_unit_price, maxWon);
  if (x === null) return { kind: 'none' };
  const r = rangePct(s.p25_unit_price, s.p75_unit_price, maxWon);
  if (r === null || r.width <= 0) return { kind: 'tick', x };
  return { kind: 'band', left: r.left, width: r.width, x };
}

export type BasementView = {
  dots: Array<{ x: number; y: number }>;
  height: number;
  /** 「453~1,141만」 — 값이 하나뿐이면 「962만」. */
  range: string;
  /** 거래가 나온 건물 수 — 땅을 모르는 거래가 섞이면 셀 수 없어 null. */
  buildings: number | null;
};

/** 지하 낱건이 요약표의 건수만큼 다 왔을 때만 쓴다(서버 상한 100) — 일부만 세고 전부인 척하지 않는다. 아니면 빈 목록. */
export function basementComplete(stats: readonly SigunguTxStat[], rows: readonly SigunguBasementTx[] | null): readonly SigunguBasementTx[] {
  return rows !== null && rows.length >= (stats.find((s) => s.floor_band === '지하')?.n ?? 0) ? rows : [];
}

/** 지하 거래가 나온 건물 수 — 거래가 없거나 땅을 모르는 거래가 섞이면 null. */
function basementBuildings(rows: readonly SigunguBasementTx[]): number | null {
  return rows.length > 0 && rows.every((t) => t.building_no !== null) ? new Set(rows.map((t) => t.building_no)).size : null;
}

/** 지하 거래 낱건 → 점과 범위. ⛔ 가운데값은 여기에도 없다. */
export function basementView(rows: readonly SigunguBasementTx[], maxWon: number): BasementView {
  const xs = rows.map((t) => pctOf(t.unit_price, maxWon) ?? 0);
  const ys = packDots(xs, TX_DOT_REF.guDot);
  return {
    dots: xs.map((x, i) => ({ x, y: ys[i] })),
    height: Math.max(76, rowHeight(ys)),
    range: txRangeText(rows.map((t) => t.unit_price)) ?? '',
    buildings: basementBuildings(rows),
  };
}

// ── ② 이 땅 거래 칸 ─────────────────────────────────────────────────────────────

/**
 * 거래와 지분을 가른다(차례는 서버가 준 그대로 = 최신순). 지분(건물 일부 몫)은 ㎡당 값이 낮게 나와 큰 값·그림·「거래 N건」에서 뺀다.
 * ⓘ 옛 서버는 `is_share` 칸을 안 준다(undefined = 보통 거래).
 */
export function splitShares(txs: readonly ParcelTransaction[]): { deals: ParcelTransaction[]; shares: ParcelTransaction[] } {
  return { deals: txs.filter((t) => t.is_share !== true), shares: txs.filter((t) => t.is_share === true) };
}

/** 계약한 해마다 묶는다(받은 차례 그대로). */
export function groupByYear(txs: readonly ParcelTransaction[]): Array<{ year: string; txs: ParcelTransaction[] }> {
  const out: Array<{ year: string; txs: ParcelTransaction[] }> = [];
  for (const t of txs) {
    const year = t.contract_ym.slice(0, 4);
    const last = out[out.length - 1];
    if (last && last.year === year) last.txs.push(t);
    else out.push({ year, txs: [t] });
  }
  return out;
}

/** 거래의 층 이름 — 지하 n층 · 옥탑 · n층 · 층 모름(0 은 쓰지 않는 값이라 모름으로 본다 · 절대 규칙 4). */
export function dealFloorText(floorNo: number | null): string {
  return floorNo === null || floorNo === 0 ? '층 모름' : formatFloor(floorNo, null);
}

/** 거래가 서는 층 줄 — 층 모름(0 포함)은 null. */
export function dealFloorKey(t: ParcelTransaction): number | null {
  return t.floor_no === 0 ? null : t.floor_no;
}

/** 「200.5㎡(61평)」 — 좁은 칸에서 평만 다음 줄로 떨어지지 않게 띄어쓰기 없이. */
export function dealAreaText(m2: number | null): string {
  return formatArea(m2).replace(' (', '(');
}

export type DealRow = {
  /** 층 번호 — 층 모름은 null. */
  floor: number | null;
  /** 땅 위 · 땅 밑 · 층 모름. */
  zone: 'sky' | 'earth' | 'unknown';
  n: number;
  /** `i` = 거래 목록에서의 차례(0 = 가장 최근) · `x` % · `y` 비킨 px. */
  dots: Array<{ i: number; x: number; y: number }>;
  /** 쌓지 않고 모은 점(`heapDots`) — 몰린 층만. 그때 `dots` 에는 가장 최근 거래만 남는다. */
  heaps: Array<{ x: number; o: number }>;
  height: number;
  /** ㎡당 값이 있는 거래의 값들(원). */
  units: number[];
  /** 구의 같은 층대 거래 절반이 모인 범위(축 위 %) — `txHalf` 가 없으면 null. */
  bar: { left: number; width: number } | null;
};
export type DealPlot = {
  rows: DealRow[];
  axis: TxAxis;
  /** ㎡당 값이 없어 점이 없는 거래 수. */
  skipped: number;
  /** 층이 많아 줄을 낮춘다. */
  dense: boolean;
};

/** 층 → 구 요약표의 같은 층대 줄. ⛔ 층 모름은 견줄 층이 없다(「층미상」 줄에 값이 있어도 쓰지 않는다). */
function statOf(floor: number | null, stats: readonly SigunguTxStat[]): SigunguTxStat | null {
  const band = floor === null ? null : txBandOf(floor);
  return stats.find((s) => s.floor_band === band) ?? null;
}

/** 견줄 막대의 양 끝(원) — 값을 내는 층대(`txStatShowsValue` — 표본 5건 · 지하 아님)이고 사분위에 폭이 있을 때만. */
function txHalf(s: SigunguTxStat | null): [number, number] | null {
  if (s === null || !txStatShowsValue(s) || s.p25_unit_price === null || s.p75_unit_price === null) return null;
  return s.p25_unit_price < s.p75_unit_price ? [s.p25_unit_price, s.p75_unit_price] : null;
}

/** 층이 이만큼이면 줄 높이를 줄인다. */
export const TX_DENSE_ROWS = 11;

/** 점이 세로로 이 줄 수를 넘게 쌓이는 층은 쌓지 않고 한 줄에 모은다(`heapDots`). `TX_DOT_LAYERS`(15)보다 작아야 걸린다. */
export const TX_HEAP_LAYERS = 12;

/**
 * 거래(지분 뺀 것 · 최신순) → 층마다 한 줄. 위가 고층(옥탑 99 가 맨 위) · 땅 밑은 그 아래 · 「층 모름」은 맨 아래.
 * 찍을 점이 하나도 없으면 null. ㎡당 값이 없는 거래는 점 없이 줄의 건수에만 든다.
 * 줄마다 구(`stats`)의 같은 층대 막대를 얹는다 — 가로 눈금은 점과 막대를 함께 담는다.
 */
export function dealPlot(deals: readonly ParcelTransaction[], stats: readonly SigunguTxStat[] = []): DealPlot | null {
  const has = (v: number | null): v is number => v !== null && Number.isFinite(v) && v > 0;
  const own = deals.map((t) => t.unit_price).filter(has);
  if (own.length === 0) return null;
  const groups = new Map<number | null, number[]>();
  deals.forEach((t, i) => {
    const f = dealFloorKey(t);
    groups.set(f, [...(groups.get(f) ?? []), i]);
  });
  const halves = [...groups.keys()].map((f) => txHalf(statOf(f, stats))?.[1] ?? 0);
  const axis = txAxis([...own, ...halves], TX_DOT_REF.deal);
  if (axis === null) return null;
  const dense = groups.size >= TX_DENSE_ROWS;
  const rows = [...groups.entries()]
    .sort(([a], [b]) => (b ?? -Infinity) - (a ?? -Infinity))
    .map(([floor, ids]): DealRow => {
      const shown = ids.filter((i) => has(deals[i].unit_price));
      const xs = shown.map((i) => pctOf(deals[i].unit_price, axis.max) as number);
      const latest = shown.indexOf(0);
      const half = txHalf(statOf(floor, stats));
      const stacked = packDots(xs, TX_DOT_REF.deal, latest < 0 ? null : latest);
      const heap = new Set(stacked).size > TX_HEAP_LAYERS;
      const units = shown.map((i) => deals[i].unit_price as number);
      const dots = heap ? shown.slice(0, latest + 1).map((i, k) => ({ i, x: xs[k], y: 0 })) : shown.map((i, k) => ({ i, x: xs[k], y: stacked[k] }));
      return {
        floor,
        zone: floor === null ? 'unknown' : floor < 0 ? 'earth' : 'sky',
        n: ids.length,
        dots,
        heaps: heap ? heapDots(units.slice(latest + 1), axis.max) : [],
        height: rowHeight(dots.map((d) => d.y)),
        units,
        bar: half && rangePct(half[0], half[1], axis.max),
      };
    });
  return { rows, axis, skipped: deals.length - own.length, dense };
}

const won = (v: number) => formatManWon(v).replace(/만$/, '만원');
/** 「1㎡에 336만원에서 1,037만원 사이」 · 적는 값이 같으면 「1㎡에 950만원」. */
const spanText = (lo: number, hi: number) => (won(lo) === won(hi) ? `1㎡에 ${won(lo)}` : `1㎡에 ${won(lo)}에서 ${won(hi)} 사이`);
const was = (s: string) => `${s}${s.endsWith('원') ? '이었' : '였'}습니다.`;

/**
 * 층 하나를 두 문장으로 — 이 건물의 값 + 구의 같은 층대 값. ⛔ 두 값을 견준 판정(싸다·비싸다·몇 %)이나 새 나누기·빼기 값은 만들지 않는다
 * (확정 설계 4). `basement` 는 다 온 낱건만(`basementComplete`) · `cap` = 서버가 끊은 건수(안 끊겼으면 null).
 */
export function dealSay(
  row: Pick<DealRow, 'floor' | 'n' | 'units'>,
  stats: readonly SigunguTxStat[],
  basement: readonly SigunguBasementTx[],
  cap: number | null,
): { /** 「이 건물」 뒤에 바로 붙는 말(「 1층」 · 층 모름은 「에서 층이 안 적힌」). */ floor: string; own: string; gu: string } {
  const count = (n: number) => n.toLocaleString('ko-KR');
  const own = `거래는 ${cap === null ? '' : `최근 ${count(cap)}건 안에 `}${count(row.n)}건${
    row.units.length === 0 ? '입니다.' : `이고, ${was(spanText(Math.min(...row.units), Math.max(...row.units)))}`
  }`;
  const s = statOf(row.floor, stats);
  const nm = stats.find((x) => x.sigungu_nm)?.sigungu_nm ?? '이 구';
  const half = txHalf(s);
  let gu = '';
  if (row.floor === null) gu = '신고 자료에 층이 비어 있어 견줄 층이 없습니다.';
  else if (s !== null) {
    const under = row.floor < 0;
    const what = `${s.floor_band === '3층이상' ? '3층 이상' : s.floor_band}${under ? '' : ' 상가'} 거래`;
    const places = under ? basementBuildings(basement) : null;
    const n = under && basement.length > 0 ? basement.length : s.n;
    if (s.n === 0) gu = `${nm}에는 견줄 ${what}가 없습니다.`;
    else if (under && n >= TX_MIN_SAMPLE)
      gu =
        places === null
          ? `${nm}에서 층이 적힌 지하 거래는 ${count(n)}건입니다. 지하는 층이 빈 채 신고되는 일이 많아 견줄 값을 적지 않습니다.`
          : `${nm} 지하 거래 ${count(n)}건은 건물 ${count(places)}곳에서만 나와 견줄 값을 적지 않습니다.`;
    else if (!txStatShowsValue(s))
      gu = `${nm}${under ? '' : '의'} ${what}는 ${places === null ? '' : `건물 ${count(places)}곳의 `}${count(n)}건뿐이라 견줄 값을 적지 않습니다.`;
    else if (half === null) gu = `${nm}의 ${what} ${count(s.n)}건의 가운데값은 ${was(`1㎡에 ${won(s.median_unit_price as number)}`)}`;
    else gu = `${nm}의 ${what} ${count(s.n)}건은 절반이 ${was(spanText(half[0], half[1]))}`;
  }
  return { floor: row.floor === null ? '에서 층이 안 적힌' : ` ${dealFloorText(row.floor)}`, own, gu };
}
