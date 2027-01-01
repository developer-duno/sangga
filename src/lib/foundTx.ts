/**
 * 맞춰 찾은 거래(`get_parcel_found_txs`) — 읽기와 셈만 하는 순수 함수. 그리기는 `TxCards.tsx`, 글은 `roleSummary.ts`.
 *
 * 지키는 것: 모양이 다르면 통째로 버린다(반만 실은 채 전부인 척하지 않는다) · 층을 어림하지 않는다 · 없는 값은 0 으로 그리지 않는다.
 */
import { TX_OPEN_SINCE_YM } from './appConstants';
import { groupByYear, txAxis, txRangeText, type TxAxis } from './txViz';
import { pctOf } from './viz';
import type { FoundTxs, FoundWholeTx, ParcelTransaction } from '../types';

const isYm = (v: unknown): v is string => typeof v === 'string' && /^\d{4}(0[1-9]|1[0-2])$/.test(v);
const positive = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : null);

/** 거래 한 줄의 공통 칸. 계약 달이나 값이 이상하면 null. */
function readRow(v: unknown) {
  if (typeof v !== 'object' || v === null) return null;
  const r = v as Record<string, unknown>;
  const price = positive(r.price);
  if (!isYm(r.ym) || price === null) return null;
  return { contract_ym: r.ym, contract_day: positive(r.day), bld_area_m2: positive(r.area), land_area_m2: positive(r.land), price_won: price };
}

/** 서버 답 → 읽은 것. 모양이 다르거나 아직 적재 전(`last_ym` 이 null)이면 null — 부르는 쪽은 이 거래가 없던 때의 화면을 그린다. */
export function parseFoundTxs(data: unknown): FoundTxs | null {
  if (typeof data !== 'object' || data === null) return null;
  const d = data as Record<string, unknown>;
  if (!isYm(d.last_ym) || !Array.isArray(d.whole) || !Array.isArray(d.unit)) return null;
  const whole = d.whole.map(readRow);
  const unit = d.unit.map(readRow);
  if (whole.includes(null) || unit.includes(null)) return null;
  return {
    last_ym: d.last_ym,
    whole: whole as FoundWholeTx[],
    unit: (unit as FoundWholeTx[])
      // 2024년부터의 칸 거래는 `list_parcel_transactions` 가 준다 — 서버가 잘못 보내도 두 번 세지 않는다.
      .filter((t) => t.contract_ym < TX_OPEN_SINCE_YM)
      .map((t) => ({
        floor_no: null,
        contract_ym: t.contract_ym,
        contract_day: t.contract_day,
        bld_area_m2: t.bld_area_m2,
        price_won: t.price_won,
        unit_price: t.bld_area_m2 === null ? null : t.price_won / t.bld_area_m2,
        tx_type: '집합',
        is_share: false,
      })),
  };
}

type Dated = { contract_ym: string; contract_day: number | null };

/** a 가 b 보다 분명히 뒤인가 — 같은 달인데 한쪽이라도 날을 모르면 아니라고 본다. */
export function isLater(a: Dated, b: Dated): boolean {
  if (a.contract_ym !== b.contract_ym) return a.contract_ym > b.contract_ym;
  return a.contract_day !== null && b.contract_day !== null && a.contract_day > b.contract_day;
}

/** 이 땅의 거래 하나 — 번지가 공개된 것(`tx`) · 맞춰 찾은 칸(`unit`) · 건물 통째(`whole`). */
export type AnyDeal = { kind: 'tx'; t: ParcelTransaction } | { kind: 'unit'; t: ParcelTransaction } | { kind: 'whole'; t: FoundWholeTx };

/** 이 땅에서 보이는 거래 수 전부(일부 몫 포함). */
export function dealTotal(txs: readonly ParcelTransaction[], found: FoundTxs | null): number {
  return txs.length + (found?.unit.length ?? 0) + (found?.whole.length ?? 0);
}

/** 이 땅에서 보이는 가장 옛 거래의 해 — 세 목록은 저마다 최근 것부터라 맨 끝끼리만 본다. 거래가 없으면 null. */
export function dealSinceYear(txs: readonly ParcelTransaction[], found: FoundTxs | null): string | null {
  const ends: Dated[] = [...txs.slice(-1), ...(found?.unit.slice(-1) ?? []), ...(found?.whole.slice(-1) ?? [])];
  return ends.map((t) => t.contract_ym.slice(0, 4)).sort()[0] ?? null;
}

/** 가장 최근 거래 `n` 건 — 세 목록은 저마다 최근 것부터라 앞 `n` 건씩만 모아 차례를 세운다(같은 날이면 tx → unit → whole). */
export function recentDeals(txs: readonly ParcelTransaction[], found: FoundTxs | null, n: number): AnyDeal[] {
  const key = (d: AnyDeal) => Number(d.t.contract_ym) * 100 + (d.t.contract_day ?? 0);
  return [
    ...txs.slice(0, n).map((t): AnyDeal => ({ kind: 'tx', t })),
    ...(found?.unit ?? []).slice(0, n).map((t): AnyDeal => ({ kind: 'unit', t })),
    ...(found?.whole ?? []).slice(0, n).map((t): AnyDeal => ({ kind: 'whole', t })),
  ]
    .sort((a, b) => key(b) - key(a))
    .slice(0, n);
}

/** 칸 거래가 이만큼까지면 점 줄 대신 목록을 그대로 편다. */
export const FOUND_PLAIN_MAX = 10;
/** 점 하나의 진하기 — 겹친 만큼 진해진다(종이에 투명한 점을 겹쳐 놓은 것과 같은 셈). */
const DOT_ALPHA = 0.38;
/** 눈금 글을 고르는 그림 칸 폭(px) — 390px 휴대폰의 칸 폭. 165px 보다 좁으면 가운데 글은 CSS 가 뺀다(`.fstack__mid`). */
const YEAR_REF_WIDTH = 140;

export type FoundYear = {
  year: string;
  txs: ParcelTransaction[];
  /** `x` % · `o` 진하기(0~1). 가로 1% 안의 거래는 점 하나로 모은다 — 한 해 수백 건이어도 점은 101개를 안 넘는다. */
  dots: Array<{ x: number; o: number }>;
  /** 그해 1㎡ 값의 폭 「423~1,046만」. */
  range: string | null;
};

/** 2023년까지의 칸 거래 → 해마다 한 줄. 눈금은 모든 해가 같다. */
export function foundYears(unit: readonly ParcelTransaction[]): { axis: TxAxis | null; years: FoundYear[] } {
  const unitsOf = (txs: readonly ParcelTransaction[]) => txs.map((t) => t.unit_price).filter((v): v is number => v !== null);
  const axis = txAxis(unitsOf(unit).sort((a, b) => b - a).slice(0, 1), YEAR_REF_WIDTH, [3, 4, 5]);
  return {
    axis,
    years: groupByYear(unit).map(({ year, txs }) => {
      const units = unitsOf(txs);
      const at = new Map<number, number>();
      for (const v of units) {
        const x = Math.round(pctOf(v, axis?.max ?? null) ?? 0);
        at.set(x, (at.get(x) ?? 0) + 1);
      }
      return {
        year,
        txs,
        dots: [...at].map(([x, n]) => ({ x, o: Math.round((1 - (1 - DOT_ALPHA) ** n) * 100) / 100 })),
        range: txRangeText(units),
      };
    }),
  };
}
