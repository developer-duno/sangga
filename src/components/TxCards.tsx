import { Fragment, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { TX_BASEMENT_MISSING_SINCE, TX_LIST_CAP, TX_OPEN_SINCE_LABEL } from '../lib/appConstants';
import { TX_STAT_BADGE } from '../lib/floorGap';
import { formatManWon, formatMonthKo, formatWon } from '../lib/format';
import {
  basementComplete,
  basementView,
  dealAreaText,
  dealFloorKey,
  dealFloorText,
  dealPlot,
  dealSay,
  groupByYear,
  splitShares,
  txBandAxis,
  txBandMark,
  txRangeText,
  txStatShowsValue,
  type DealPlot,
  type TxAxis,
} from '../lib/txViz';
import type { ParcelTransaction, SigunguBasementTx, SigunguTxStat } from '../types';

/**
 * 실거래 기록 카드의 두 칸(결정 0051 · 👤 41~43 · 47 · 48) — 이 건물 거래(`ParcelDeals`)와 구 상가의 층마다 단가(`SigunguFloorPrices`).
 *
 * ⛔ 신고된 거래와 그것을 센 값만 나온다(추정 0) — 이 건물과 구의 값은 나란히 둘 뿐, 견준 판정·비율을 적지 않는다. ⛔ 점 위에 숫자를 쓰지 않는다.
 * ⛔ 점과 막대는 낭독기에서 뺀다(같은 거래가 목록·글로 있다). 접은 줄도 늘 그린다 — 숨김은 styles.css 의 `@media screen` 만(종이에는 전부).
 */

/** 화면에 처음 보이는 거래 수 — 거래 값은 되도록 많이 보인다(결정 0051 · 👤 2026-12-31). */
const DEAL_FIRST = 10;

const count = (n: number) => n.toLocaleString('ko-KR');
/** 「11억 2,000만원」 — `formatWon` 은 만 원 미만일 때만 스스로 「원」을 단다. */
const wonText = (won: number) => {
  const s = formatWon(won);
  return s.endsWith('원') ? s : `${s}원`;
};
/** 「1㎡에 559만원」. */
const unitText = (won: number) => {
  const s = formatManWon(won);
  return `1㎡에 ${s.endsWith('원') ? s : `${s}원`}`;
};
/** 쉼표 든 수만 한 덩이 — 큰 글자라 「1㎡에」까지 묶으면 좁은 전화에서 넘친다. */
const COMMA_ONLY = /(\S*\d,\d\S*)/;
/** 글 속의 「1㎡에 559만원…」과 쉼표 든 수(「1,141만원에서」)를 한 덩이로 — 줄 끝에서 숫자와 단위가 갈리지 않게(사파리 엔진은 쉼표 뒤에서도 줄을 바꾼다). */
function NoBreak({ text, by = /(1㎡\S* \S+|\S*\d,\d\S*)/ }: { text: string; by?: RegExp }) {
  return text.split(by).map((part, k) =>
    k % 2 === 1 ? (
      <span key={k} className="deal__nb">
        {part}
      </span>
    ) : (
      part
    ),
  );
}
/** 「2층 200.5㎡(61평)」 — 넓이를 모르면 층만. */
const placeText = (t: ParcelTransaction) =>
  t.bld_area_m2 === null ? dealFloorText(t.floor_no) : `${dealFloorText(t.floor_no)} ${dealAreaText(t.bld_area_m2)}`;

/** 접는 묶음(나머지 거래 · 일부 몫 · 구 전체 값 · 출처 설명) — 단추 아래로 펼친다(단추 자리가 그대로라 접을 때 화면이 안 튄다). */
function Fold({ label, startOpen = false, children }: { label: string; startOpen?: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(startOpen);
  const id = useId();
  return (
    <>
      <button type="button" className="deal__more" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
        {label}
        <svg viewBox="0 0 14 9" width="14" height="9" aria-hidden="true" focusable="false">
          <path d="m1 1.5 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      </button>
      <div id={id} className={open ? undefined : 'list__folded'}>
        {children}
      </div>
    </>
  );
}

/** 거래 목록 — 해마다 묶는다. `after` = 바로 앞 목록의 마지막 해(같으면 종이에서는 해 이름을 되풀이하지 않는다). */
function DealList({ txs, after }: { txs: ParcelTransaction[]; after?: string }) {
  return groupByYear(txs).map((g, k) => (
    <div key={g.year}>
      <h5 className={`deal__yr${k === 0 && g.year === after ? ' deal__yr--again' : ''}`}>{g.year}년</h5>
      <ul className="deal__list">
        {g.txs.map((t, i) => (
          <li key={i} className="deal__li">
            <span className="deal__m">{Number(t.contract_ym.slice(4))}월</span>
            <span className="deal__f">{dealFloorText(t.floor_no)}</span>
            <span className="deal__p">{formatWon(t.price_won)}</span>
            <span className="deal__s">
              {/* 좁은 칸에서는 「(평)」만 다음 줄로 — 옆 칸의 값과 겹치지 않게. */}
              {dealAreaText(t.bld_area_m2)
                .split(/(?=\()/)
                .map((part, k) => (
                  <Fragment key={k}>
                    {k > 0 && <wbr />}
                    <span>{part}</span>
                  </Fragment>
                ))}
              {t.tx_type !== '집합' && (
                <>
                  {' '}
                  <span>{t.tx_type || '거래유형 미상'}</span>
                </>
              )}
            </span>
            <span className="deal__v">1㎡에 {formatManWon(t.unit_price)}</span>
          </li>
        ))}
      </ul>
    </div>
  ));
}

/** 가로 눈금 글 — 세로선 자리(%)에 선다. */
function AxisRow({ axis }: { axis: TxAxis }) {
  return (
    <div className="fstack__axis">
      <span className="fstack__scale">
        {axis.labels.map((l) => (
          <span key={l.x} className={l.minor ? 'fstack__minor' : undefined} style={{ left: `${l.x}%` }}>
            {l.won === 0 ? '0' : formatManWon(l.won)}
          </span>
        ))}
      </span>
    </div>
  );
}

const plotStyle = (height: number, axis: TxAxis | null) => ({ '--h': `${height}px`, '--t': axis?.parts }) as CSSProperties;

/** 구의 이름 — 자료에 없으면 null. */
const guNameOf = (stats: readonly SigunguTxStat[]) => stats.find((s) => s.sigungu_nm)?.sigungu_nm ?? null;
/** 구 값이 언제 거래부터 센 것인가 — 「2024년 12월 계약분」. */
const windowText = (stats: readonly SigunguTxStat[]) => {
  const from = stats.find((s) => s.window_from)?.window_from ?? null;
  return from && `${formatMonthKo(from) ?? from} 계약분`;
};

/** 고른 층 — undefined = 아무것도 안 고름 · null = 「층 모름」 줄. */
type Picked = number | null | undefined;

/**
 * 층마다 한 줄 = 단추 하나 — 땅 위는 하늘, 땅 밑은 흙, 층 모름은 흰 띠. 점 = 이 건물 거래(가장 최근 · 차례 0 만 노란 큰 점) ·
 * 막대 = 구 같은 층대의 절반 범위. 누르면 아래 문장과 옆 목록이 그 층으로 바뀐다.
 */
function DealStack({
  plot,
  says,
  shown,
  picked,
  guName,
  place,
  onPick,
}: {
  plot: DealPlot;
  says: Array<ReturnType<typeof dealSay>>;
  /** 문장을 보일 층(고른 층 · 안 골랐으면 가장 최근 거래의 층). */
  shown: number | null;
  picked: Picked;
  guName: string | null;
  /** 「이 건물」 | 「이 땅」. */
  place: string;
  onPick: (floor: number | null, row: HTMLElement) => void;
}) {
  return (
    <div className={`deal__fig${plot.dense ? ' deal__fig--dense' : ''}`}>
      <h4 className="deal__sub">
        층마다 <span className="deal__nb">1㎡에</span> 얼마였나요?
      </h4>
      <p className="deal__how">
        오른쪽으로 갈수록 비싼 거래입니다. <span className="deal__how-press">층을 누르면 그 층만 모아 봅니다.</span>
      </p>
      <ul className="deal__key">
        <li>
          <i className="fstack__dot" />
          {place}의 거래 한 건
        </li>
        {plot.rows.some((r) => r.dots.some((d) => d.i === 0)) && (
          <li>
            <i className="fstack__dot fstack__dot--new" />
            가장 최근 거래
          </li>
        )}
        {plot.rows.some((r) => r.bar) && (
          <li>
            <i className="fstack__bar" />
            {guName ?? '이 구'} 같은 층 상가 거래의 절반이 모인 곳(3층부터는 한데 묶음)
          </li>
        )}
      </ul>
      <div className="fstack fstack--deal">
        {plot.rows.map((r) => {
          const [lo, hi] = (txRangeText(r.units) ?? '—').split('~');
          return (
            <button
              key={r.floor ?? 'na'}
              type="button"
              className={`fstack__row fstack__row--${r.zone}`}
              aria-pressed={picked === r.floor}
              onClick={(e) => onPick(r.floor, e.currentTarget)}
            >
              <span className="fstack__nm">
                {dealFloorText(r.floor)} <small>{count(r.n)}건</small>
              </span>
              <span className="fstack__plot" aria-hidden="true" style={plotStyle(r.height, plot.axis)}>
                {r.bar && <i className="fstack__bar" style={{ left: `${r.bar.left}%`, width: `${r.bar.width}%` }} />}
                {/* 가장 최근 거래를 맨 뒤에 그린다 — 겹칠 때 위에 선다. */}
                {[...r.dots].reverse().map((d) => (
                  <i
                    key={d.i}
                    className={`fstack__dot${d.i === 0 ? ' fstack__dot--new' : ''}${r.zone === 'unknown' ? ' fstack__dot--hollow' : ''}`}
                    style={{ left: `${d.x}%`, top: `calc(50% + ${d.y}px)` }}
                  />
                ))}
              </span>
              <span className="fstack__n">
                <strong>
                  {lo}
                  {hi && (
                    <>
                      ~<wbr />
                      <span className="deal__nb">{hi}</span>
                    </>
                  )}
                </strong>
              </span>
            </button>
          );
        })}
        <div aria-hidden="true">
          <AxisRow axis={plot.axis} />
        </div>
      </div>
      {/* 층마다의 문장을 한 자리에 겹쳐 두고 하나만 보인다 — 층을 바꿔도 상자 높이가 그대로라 아래와 옆이 안 밀린다. */}
      <div className="deal__say" aria-live="polite">
        {says.map((s, k) => (
          <p key={plot.rows[k].floor ?? 'na'} className={plot.rows[k].floor === shown ? undefined : 'deal__say-off'}>
            <b>
              {place}
              {s.floor}
            </b> <NoBreak text={`${s.own} ${s.gu}`.trim()} />
          </p>
        ))}
      </div>
      {plot.skipped > 0 && (
        <p className="deal__src">
          <NoBreak text={`1㎡ 값이 없는 거래 ${count(plot.skipped)}건은 점이 없습니다`} />
        </p>
      )}
    </div>
  );
}

/** 거래 목록 한 벌 — 제목 + 처음 10건 + 나머지 접기. */
function DealPage({ txs, title, button }: { txs: ParcelTransaction[]; title: ReactNode; button?: ReactNode }) {
  const first = txs.slice(0, DEAL_FIRST);
  const rest = txs.slice(DEAL_FIRST);
  return (
    <>
      <div className="deal__lh">
        <h4 className="deal__sub" tabIndex={-1}>
          {title}
        </h4>
        {button}
      </div>
      <DealList txs={first} />
      {rest.length > 0 && (
        <Fold label={`나머지 ${count(rest.length)}건 보기`}>
          <DealList txs={rest} after={first[first.length - 1].contract_ym.slice(0, 4)} />
        </Fold>
      )}
    </>
  );
}

/**
 * ① 이 건물 거래 — 지분(일부 몫) 거래는 큰 값·그림·「거래 N건」에서 빼고 따로 접어 둔다.
 * 보통 거래가 있으면 구 단가 칸(`gu`)은 접어서 이 칸 안에 든다(결정 0051 · 👤 48) — 없으면 부르는 쪽이 펼친 채로 따로 세운다.
 */
export function ParcelDeals({
  txs,
  stats,
  basement,
  bldCnt,
}: {
  txs: ParcelTransaction[];
  stats: SigunguTxStat[] | null;
  basement: SigunguBasementTx[] | null;
  /** 이 땅의 건물 수(`bld_cnt_in_pnu`) — 거래는 땅에 붙어 있어, 한 채일 때만 「이 건물」이라 부른다(둘 이상 · 모름 = 「이 땅」). */
  bldCnt: number | null;
}) {
  const { deals, shares } = splitShares(txs);
  const latest = deals[0];
  const guStats = stats ?? [];
  const plot = dealPlot(deals, guStats);
  const [picked, setPicked] = useState<Picked>(undefined);
  // 두 단일 때 왼쪽 단이 목록을 따라 내려온다(styles.css `.deal__stick`) — 화면보다 키가 크면 아래 끝을 맞춰 붙게 제 높이를 CSS 변수로 남긴다.
  const stick = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = stick.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => el.style.setProperty('--own-h', `${el.offsetHeight}px`));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // 서버가 끊는 건수다(한 필지에 852건인 곳이 실재한다) — 잘렸으면 잘렸다고 말한다. 두 종류가 섞였을 때만 「일부 몫 포함」.
  const cut = txs.length >= TX_LIST_CAP;
  const capText = cut ? ` (${latest && shares.length > 0 ? '일부 몫 포함 ' : ''}최근 ${TX_LIST_CAP}건까지)` : '';
  const cap = capText && <span className="deal__cap">{capText}</span>;
  const full = basementComplete(guStats, basement);
  const says = plot ? plot.rows.map((r) => dealSay(r, guStats, full, cut ? TX_LIST_CAP : null)) : [];
  const guName = guNameOf(guStats);
  const guFrom = windowText(guStats);
  const place = bldCnt === 1 ? '이 건물' : '이 땅';

  // 목록이 짧아지면 페이지가 줄어 누른 줄이 화면 밖으로 밀릴 수 있다 — 누른 줄을 제자리에 붙잡는다.
  const pick = (floor: number | null, row: HTMLElement) => {
    const top = row.getBoundingClientRect().top;
    flushSync(() => setPicked(picked === floor ? undefined : floor));
    const from = window.scrollY;
    const moved = () => row.getBoundingClientRect().top - top;
    if (Math.abs(moved()) > 1) window.scrollBy(0, moved());
    // 왼쪽 단이 화면에 붙어 있는 구간에서는 굴려도 줄이 안 움직인다 — 그 구간을 지나 단이 목록의 끝(처음)에 닿는 데까지 굴린다.
    const left = moved();
    const own = stick.current?.getBoundingClientRect();
    const both = stick.current?.parentElement?.getBoundingClientRect();
    if (Math.abs(left) <= 1 || !own || !both) return;
    // 긴 목록을 다 편 채 되누르면 그 거리가 수천 px 라 목록 맨 끝으로 가 버린다 — 앞의 굴림과 더해 화면 둘을 넘으면 굴리지 않는다(줄이 밀리는 편이 낫다).
    const far = left + (left > 0 ? both.bottom - own.bottom : both.top - own.top);
    if (Math.abs(window.scrollY + far - from) <= window.innerHeight * 2) window.scrollBy(0, far);
  };
  // 누른 단추가 사라지므로 초점을 목록 제목으로 옮긴다.
  const showAll = () => {
    flushSync(() => setPicked(undefined));
    list.current?.querySelector('h4')?.focus({ preventScroll: true });
  };
  const some = picked === undefined ? [] : deals.filter((t) => dealFloorKey(t) === picked);

  return (
    <div className="deal">
      {/* 보통 거래가 없으면(지분뿐) 왼쪽에 놓을 것이 없어 넓은 화면에서도 한 단이다. */}
      <div className={latest && 'deal__two'}>
        <div ref={stick} className={latest && 'deal__stick'}>
          <h4 className="deal__q">얼마에 팔렸나요?</h4>
          {latest && (
            <>
              <p className="deal__lead">
                가장 최근 거래, <span className="deal__nb">{formatMonthKo(latest.contract_ym) ?? latest.contract_ym}</span>
              </p>
              <p className="deal__big">
                <NoBreak text={wonText(latest.price_won)} by={COMMA_ONLY} />
              </p>
              <p>
                <span className="deal__nb">{placeText(latest)}의</span> 값입니다.
                {latest.unit_price !== null && <NoBreak text={` 넓이 ${unitText(latest.unit_price)}이었습니다.`} />}
              </p>
            </>
          )}
          {plot && (
            <DealStack
              plot={plot}
              says={says}
              shown={picked === undefined ? dealFloorKey(latest) : picked}
              picked={picked}
              guName={guName}
              place={place}
              onPick={pick}
            />
          )}
        </div>
        <div>
          {picked !== undefined && (
            // 고른 층의 목록은 화면에만 — 종이에는 아래의 전부가 나온다.
            <div key={picked ?? 'na'} className="deal__some">
              <DealPage
                txs={some}
                title={
                  <>
                    {dealFloorText(picked)} 거래{cut ? `, 최근 ${TX_LIST_CAP}건 안에` : ''} {count(some.length)}건
                  </>
                }
                button={
                  <button type="button" className="deal__all" onClick={showAll}>
                    모든 층 보기
                  </button>
                }
              />
            </div>
          )}
          {latest && (
            <div ref={list} className={picked === undefined ? undefined : 'list__folded'}>
              <DealPage
                txs={deals}
                title={
                  <>
                    거래 {count(deals.length)}건, 최근 것부터{cap}
                  </>
                }
              />
            </div>
          )}
          {shares.length > 0 && (
            // 종이에서는 단추가 빠지므로 묶음 이름을 종이에만 다시 적는다.
            <Fold label={`일부 몫만 판 거래 ${count(shares.length)}건${latest ? '' : capText}`} startOpen={!latest}>
              <h4 className="deal__sub deal__sub--print">
                일부 몫만 판 거래 {count(shares.length)}건{!latest && cap}
              </h4>
              <p className="deal__src">
                한 가게를 여럿이 나눠 가진 몫만 판 거래입니다. 값이 낮게 {plot ? '나와 층 그림에서는 뺐습니다.' : '나옵니다.'}
              </p>
              <DealList txs={shares} />
            </Fold>
          )}
          {latest && guStats.length > 0 && (
            <Fold label={`${guName ?? '이 구'} 상가 전체의 층별 값`}>
              <SigunguFloorPrices stats={guStats} basement={basement} />
            </Fold>
          )}
          {/* 막대가 서면 근거도 둘이다 — ⛔ 막대의 등급을 접힘 안에만 두지 않는다(절대 규칙 3). */}
          {plot?.rows.some((r) => r.bar) ? (
            <>
              <p className="deal__src">
                점은 {place}에서 신고된 거래입니다. 국토교통부 실거래가. <b>A등급</b>(신고된 값 그대로)
              </p>
              <p className="deal__src">
                막대는 {guName ?? '이 구'} 상가 거래입니다{guFrom && `(${guFrom}부터)`}. <b>{TX_STAT_BADGE}</b>
              </p>
            </>
          ) : (
            <p className="deal__src">
              국토교통부 실거래가. <b>A등급</b>(신고된 값 그대로)
            </p>
          )}
          <Fold label="이 값은 어디서 왔나요?">
            <p className="deal__src">
              {TX_OPEN_SINCE_LABEL} 계약분부터 보입니다. 그 전 거래와 건물을 통째로 판 거래는 번지가 가려져 있어 아직 붙이지
              못했습니다. 신고 자료에 층이 빈 거래는 「층 모름」으로 두었습니다.
            </p>
          </Fold>
        </div>
      </div>
    </div>
  );
}

const BAND_ROWS = [
  ['3층이상', '3층 이상'],
  ['2층', '2층'],
  ['1층', '1층'],
] as const;

/**
 * ② 구 상가의 층마다 1㎡ 단가 — 지상은 절반 범위 막대 + 가운데값, 지하는 거래마다 점 하나.
 *
 * ⛔ 지하 가운데값은 적지 않는다(`txStatShowsValue`). 낱건(`basement`)을 못 받았거나 요약표의 건수보다 적게 왔으면(서버 상한 100)
 *    점 없이 건수만 — 일부만 찍고 전부인 척하지 않는다.
 */
export function SigunguFloorPrices({ stats, basement }: { stats: SigunguTxStat[]; basement: SigunguBasementTx[] | null }) {
  const guName = guNameOf(stats);
  const from = windowText(stats);
  const total = stats.reduce((sum, s) => sum + s.n, 0);
  const by = (band: string) => stats.find((s) => s.floor_band === band);
  const one = by('1층');
  const na = by('층미상');
  const underN = by('지하')?.n ?? 0;
  const dots = basementComplete(stats, basement);
  const axis = txBandAxis(stats, dots);
  const max = axis?.max ?? null;
  const under = max !== null && dots.length > 0 ? basementView(dots, max) : null;
  const rows = BAND_ROWS.map(([band, name]) => ({ name, s: by(band) })).filter(
    (r): r is { name: (typeof BAND_ROWS)[number][1]; s: SigunguTxStat } => r.s !== undefined,
  );
  const hasBar = rows.some((r) => txBandMark(r.s, max).kind === 'band');
  const gu = guName ?? '이 구';

  return (
    <div className="deal">
      <div className="deal__two">
        <div>
          <h4 className="deal__q">{gu} 상가는 층마다 얼마였나요?</h4>
          {one && txStatShowsValue(one) && (
            <>
              <p className="deal__lead">1층 거래 {count(one.n)}건의 가운데값</p>
              <p className="deal__big">
                <NoBreak text={unitText(one.median_unit_price as number)} by={COMMA_ONLY} />
              </p>
            </>
          )}
          <div className="fstack fstack--gu">
            {rows.map(({ name, s }) => {
              const mark = txBandMark(s, max);
              return (
                <div key={name} className="fstack__row fstack__row--sky">
                  <span className="fstack__nm">{name}</span>
                  <span className="fstack__plot" aria-hidden="true" style={plotStyle(62, axis)}>
                    {mark.kind === 'band' && (
                      <i className="fstack__bar" style={{ left: `${mark.left}%`, width: `${mark.width}%` }} />
                    )}
                    {mark.kind !== 'none' && <i className="fstack__med" style={{ left: `${mark.x}%` }} />}
                  </span>
                  <span className="fstack__n">
                    <strong>{txStatShowsValue(s) ? formatManWon(s.median_unit_price) : '표본 부족'}</strong>
                    {count(s.n)}건
                  </span>
                </div>
              );
            })}
            <div className="fstack__row fstack__row--earth">
              <span className="fstack__nm">지하</span>
              {under ? (
                <>
                  <span className="fstack__plot" aria-hidden="true" style={plotStyle(under.height, axis)}>
                    {under.dots.map((d, i) => (
                      <i key={i} className="fstack__dot" style={{ left: `${d.x}%`, top: `calc(50% + ${d.y}px)` }} />
                    ))}
                  </span>
                  <span className="fstack__n">
                    <strong>{under.range}</strong>
                    {under.buildings !== null && `건물 ${count(under.buildings)}곳, `}
                    {count(dots.length)}건
                  </span>
                </>
              ) : underN > 0 ? (
                <>
                  <span className="fstack__plot" aria-hidden="true" style={plotStyle(62, axis)} />
                  <span className="fstack__n">
                    <strong>{count(underN)}건</strong>
                  </span>
                </>
              ) : (
                <span className="fstack__none">층이 적힌 지하 거래 없음</span>
              )}
            </div>
            {axis && (
              <div aria-hidden="true">
                <AxisRow axis={axis} />
              </div>
            )}
          </div>
        </div>
        <div className="deal__side">
          {hasBar && <p className="deal__src">막대는 거래의 절반이 모인 범위이고, 검은 줄은 가운데값입니다.</p>}
          {under && (
            <p className="deal__src deal__src--ink">
              <b>
                지하는 {under.buildings !== null && `건물 ${count(under.buildings)}곳의 `}거래 {count(dots.length)}건
              </b>
              을 점으로 하나씩 찍었습니다. {guName ?? '구'} 전체의 지하 값은 아닙니다.
            </p>
          )}
          {na && na.n > 0 && (
            <>
              <h4 className="deal__sub">층이 안 적힌 거래 {count(na.n)}건</h4>
              <p>
                {txStatShowsValue(na) && <NoBreak text={`가운데값은 ${unitText(na.median_unit_price as number)}입니다. `} />}
                {TX_BASEMENT_MISSING_SINCE}년부터는 지하층 거래가 층이 빈 채로 신고 자료에 들어와 여기에 섞여 있습니다.
              </p>
            </>
          )}
          <p className="deal__src">
            국토교통부 실거래가, {guName ? `${guName} ` : ''}상가 거래 <span className="deal__nb">{count(total)}건</span>(
            {from && `${from}부터, `}일부 몫만 판 거래는 뺌). <b>{TX_STAT_BADGE}</b>
          </p>
        </div>
      </div>
    </div>
  );
}
