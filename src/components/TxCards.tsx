import { Fragment, useEffect, useId, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { TX_BASEMENT_MISSING_SINCE, TX_LIST_CAP, TX_OPEN_SINCE_LABEL } from '../lib/appConstants';
import { TX_STAT_BADGE } from '../lib/floorGap';
import { formatManWon, formatMonthKo, formatWon } from '../lib/format';
import {
  basementView,
  dealAreaText,
  dealFloorText,
  dealPlot,
  groupByYear,
  splitShares,
  txBandAxis,
  txBandMark,
  txStatShowsValue,
  type DealPlot,
  type TxAxis,
} from '../lib/txViz';
import type { ParcelTransaction, SigunguBasementTx, SigunguTxStat } from '../types';

/**
 * 실거래 기록 카드의 두 칸(결정 0051 · 👤 41~43) — 이 땅 거래(`ParcelDeals`)와 구 상가의 층마다 단가(`SigunguFloorPrices`).
 *
 * ⛔ 신고된 거래와 그것을 센 값만 나온다(추정 0). ⛔ 점 위에 숫자를 쓰지 않는다 — 점을 누르면 그림 아래 한 줄이 그 거래로 바뀐다.
 * ⛔ 그림은 낭독기에서 뺀다(같은 거래가 목록·글로 있다). 접은 줄도 늘 그린다 — 숨김은 styles.css 의 `@media screen` 만(종이에는 전부).
 */

/** 화면에 처음 보이는 거래 수 — 거래 값은 되도록 많이 보인다(결정 0051 · 👤 2026-12-31). */
const DEAL_FIRST = 10;

const count = (n: number) => n.toLocaleString('ko-KR');
/** 「11억 2,000만원」 — `formatWon` 은 만 원 미만일 때만 스스로 「원」을 단다. */
const wonText = (won: number) => {
  const s = formatWon(won);
  return s.endsWith('원') ? s : `${s}원`;
};
/** 「㎡당 559만원」. */
const unitText = (won: number) => {
  const s = formatManWon(won);
  return `㎡당 ${s.endsWith('원') ? s : `${s}원`}`;
};
/** 「2층 200.5㎡(61평)」 — 넓이를 모르면 층만. */
const placeText = (t: ParcelTransaction) =>
  t.bld_area_m2 === null ? dealFloorText(t.floor_no) : `${dealFloorText(t.floor_no)} ${dealAreaText(t.bld_area_m2)}`;

/** 「나머지 N건 보기」·「일부 몫만 판 거래 N건」 — 단추 아래로 펼친다(단추 자리가 그대로라 접을 때 화면이 안 튄다). */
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
              {/* 좁은 칸에서는 「(평)」만 다음 줄로 — 옆 칸의 ㎡당 값과 겹치지 않게. */}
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
            <span className="deal__v">㎡당 {formatManWon(t.unit_price)}</span>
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

/** 층마다 한 줄 — 땅 위는 하늘, 땅 밑은 흙, 층 모름은 흰 띠. 가장 최근 거래(차례 0)만 노란 큰 점. */
function DealStack({ plot, deals }: { plot: DealPlot; deals: ParcelTransaction[] }) {
  const [picked, setPicked] = useState<number | null>(null);
  const t = deals[picked ?? 0];
  return (
    // 낭독기에서 뺀 그림이라 점을 눌러도 초점은 옮기지 않는다.
    <div className="deal__fig" aria-hidden="true" onMouseDown={(e) => e.preventDefault()}>
      <div className="fstack">
        {plot.rows.map((r) => (
          <div key={r.floor ?? 'na'} className={`fstack__row fstack__row--${r.zone}`}>
            <span className="fstack__nm">{dealFloorText(r.floor)}</span>
            <span className="fstack__plot" style={plotStyle(r.height, plot.axis)}>
              {/* 가장 최근 거래를 맨 뒤에 그린다 — 겹칠 때 위에 선다(z-index 를 쓰면 누르는 자리가 옆 점을 덮는다). */}
              {[...r.dots].reverse().map((d) => (
                <button
                  key={d.i}
                  type="button"
                  tabIndex={-1}
                  className={`fstack__dot${d.i === 0 ? ' fstack__dot--new' : ''}${r.zone === 'unknown' ? ' fstack__dot--hollow' : ''}${d.i === picked ? ' fstack__dot--on' : ''}`}
                  style={{ left: `${d.x}%`, top: `calc(50% + ${d.y}px)` }}
                  onClick={() => setPicked(d.i)}
                />
              ))}
            </span>
            <span className="fstack__n">{count(r.n)}건</span>
          </div>
        ))}
        <AxisRow axis={plot.axis} />
      </div>
      <p className="deal__tip">
        {(picked ?? 0) === 0 && <i className="deal__key" />}
        <span>{formatMonthKo(t.contract_ym) ?? t.contract_ym}</span>, <span>{placeText(t)}.</span> <span>{wonText(t.price_won)}</span>
        {t.unit_price !== null && (
          <>
            , <span>{unitText(t.unit_price)}</span>
          </>
        )}
      </p>
      {plot.skipped > 0 && <p className="deal__src">㎡당 값이 없는 거래 {count(plot.skipped)}건은 점이 없습니다</p>}
    </div>
  );
}

/** ① 이 땅 거래 — 지분(일부 몫) 거래는 큰 값·그림·「거래 N건」에서 빼고 따로 접어 둔다. */
export function ParcelDeals({ txs }: { txs: ParcelTransaction[] }) {
  const { deals, shares } = splitShares(txs);
  const latest = deals[0];
  const plot = dealPlot(deals);
  const first = deals.slice(0, DEAL_FIRST);
  const rest = deals.slice(DEAL_FIRST);
  // 두 단일 때 왼쪽 단이 목록을 따라 내려온다(styles.css `.deal__stick`) — 화면보다 키가 크면 안 따라오게 제 높이를 CSS 변수로 남긴다.
  const stick = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = stick.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => el.style.setProperty('--own-h', `${el.offsetHeight}px`));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  // 서버가 끊는 건수다(한 필지에 852건인 곳이 실재한다) — 잘렸으면 잘렸다고 말한다. 두 종류가 섞였을 때만 「일부 몫 포함」.
  const capText = txs.length >= TX_LIST_CAP ? ` (${latest && shares.length > 0 ? '일부 몫 포함 ' : ''}최근 ${TX_LIST_CAP}건까지)` : '';
  const cap = capText && <span className="deal__cap">{capText}</span>;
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
              <p className="deal__big">{wonText(latest.price_won)}</p>
              <p>
                <span className="deal__nb">{placeText(latest)}의</span> 값
                {latest.unit_price === null ? (
                  '입니다.'
                ) : (
                  <>
                    이고, <span className="deal__nb">{unitText(latest.unit_price)}입니다.</span>
                  </>
                )}
              </p>
            </>
          )}
          {plot && (
            <>
              <h4 className="deal__sub">층마다 ㎡당 얼마였나</h4>
              <DealStack plot={plot} deals={deals} />
            </>
          )}
        </div>
        <div>
          {latest && (
            <>
              <h4 className="deal__sub">
                거래 {count(deals.length)}건{cap}
              </h4>
              <DealList txs={first} />
              {rest.length > 0 && (
                <Fold label={`나머지 ${count(rest.length)}건 보기`}>
                  <DealList txs={rest} after={first[first.length - 1].contract_ym.slice(0, 4)} />
                </Fold>
              )}
            </>
          )}
          {shares.length > 0 && (
            // 종이에서는 단추가 빠지므로 묶음 이름을 종이에만 다시 적는다.
            <Fold label={`일부 몫만 판 거래 ${count(shares.length)}건${latest ? '' : capText}`} startOpen={!latest}>
              <h4 className="deal__sub deal__sub--print">
                일부 몫만 판 거래 {count(shares.length)}건{!latest && cap}
              </h4>
              <p className="deal__src">
                한 가게를 여럿이 나눠 가진 몫만 팔린 거래입니다. ㎡당 값이 낮게{' '}
                {plot ? '나와 층 그림에서는 뺐습니다.' : '나옵니다.'}
              </p>
              <DealList txs={shares} />
            </Fold>
          )}
          <p className="deal__src">
            국토교통부 실거래가, {TX_OPEN_SINCE_LABEL} 계약분부터. <b>A등급</b>(신고된 값 그대로)
          </p>
          <p className="deal__src">
            <b>{TX_OPEN_SINCE_LABEL} 이후 계약분만 보입니다.</b> 그 전 거래는 지번이 가려져 이 땅에 붙일 수 없고, 건물 한 채를
            통째로 사고파는 거래도 같은 이유로 빠집니다. {TX_BASEMENT_MISSING_SINCE}년부터는 층이 빈 값으로 오는 거래가 많아{' '}
            <b>층 모름</b>으로 남습니다.
          </p>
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
 * ② 구 상가의 층마다 ㎡당 단가 — 지상은 절반 범위 막대 + 가운데값, 지하는 거래마다 점 하나.
 *
 * ⛔ 지하 가운데값은 적지 않는다(`txStatShowsValue`). 낱건(`basement`)을 못 받았거나 요약표의 건수보다 적게 왔으면(서버 상한 100)
 *    점 없이 건수만 — 일부만 찍고 전부인 척하지 않는다.
 */
export function SigunguFloorPrices({ stats, basement }: { stats: SigunguTxStat[]; basement: SigunguBasementTx[] | null }) {
  const guName = stats.find((s) => s.sigungu_nm)?.sigungu_nm ?? null;
  const from = stats.find((s) => s.window_from)?.window_from ?? null;
  const total = stats.reduce((sum, s) => sum + s.n, 0);
  const by = (band: string) => stats.find((s) => s.floor_band === band);
  const one = by('1층');
  const na = by('층미상');
  const underN = by('지하')?.n ?? 0;
  const dots = basement !== null && basement.length > 0 && basement.length >= underN ? basement : [];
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
              <p className="deal__big">{unitText(one.median_unit_price as number)}</p>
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
                {txStatShowsValue(na) && `가운데값은 ${unitText(na.median_unit_price as number)}입니다. `}
                {TX_BASEMENT_MISSING_SINCE}년부터는 지하층 거래가 층이 빈 채로 신고 자료에 들어와 여기에 섞여 있습니다.
              </p>
            </>
          )}
          <p className="deal__src">
            국토교통부 실거래가, {guName ? `${guName} ` : ''}상가 거래 {count(total)}건(
            {from ? `${formatMonthKo(from) ?? from} 계약분부터, ` : ''}일부 몫만 판 거래는 뺌). <b>{TX_STAT_BADGE}</b>
          </p>
        </div>
      </div>
    </div>
  );
}
