import { Children, useEffect, useId, useState, type ReactNode } from 'react';
import { cardSourceLine, type CardSourceKey } from '../lib/dataFreshness';
import { loadDataFreshness } from '../lib/loadDataFreshness';
import type { CardKey, SectionPlan } from '../lib/sectionCards';
import { countOnce } from '../lib/usageCount';
import type { DataFreshnessRow } from '../types';

/**
 * 층별 화면 섹션을 감싸는 **공통 카드 틀** — 로드맵 Wave 2 『한 장 요약 접힘 틀』.
 *
 * 하는 일은 셋뿐이다(더 늘리지 말 것):
 *  ① 제목 + 역할 태그를 한 줄로 얹는다
 *  ② 접기/펼치기 — 버튼 시맨틱(`aria-expanded`·`aria-controls`)이라 키보드·읽어 주는
 *     기기에서도 눌린다
 *  ③ **접혀 있어도 핵심 한 줄(`summary`)은 그대로 보인다**
 *  (+ 표에 `sources` 가 있으면 제목 바로 아래 '자료: … 날짜' 한 줄 — S3 · 👤 2026-10-16 · 아래 `CardSourceLine`)
 *
 * ⚠️ ③이 이 틀의 존재 이유다. 접힘이 "숨김"이 되면 한 장 요약이 아니라 그냥 잠긴 서랍이
 *    된다 — 접힌 카드에서도 "몇 건인지 · 무엇이 있는지"는 읽을 수 있어야 한다.
 * ⚠️ **본문이 없으면 버튼을 만들지 않는다**(아래 `hasBody`). 눌러도 아무 일도 안 하는데
 *    "펼칠 수 있음"이라고 말하는 버튼은, 눈으로 보는 사람에게는 그냥 안 열리는 화살표지만
 *    읽어 주는 기기를 쓰는 사람에게는 **없는 내용을 찾아 헤매게 만드는 거짓말**이다.
 *    발동 지점은 로딩 카드(업종 분포의 "불러오는 중…")다 — 옛 참고 시세 카드는 결정 0041 로 내렸다.
 * ⓘ 상태는 **이 카드 안의 `useState` 하나**다. 위에서 내려 주는 전역 상태로 만들면 카드
 *    다섯 장이 한 덩어리가 되고, 카드를 하나 더 붙일 때마다 부모를 고쳐야 한다.
 */
type Props = {
  /** 이 카드의 열쇠 — 펼친 것을 셀 때 쓴다(제목이 달라지는 갈래 카드도 제 자리의 열쇠를 준다). */
  cardKey: CardKey;
  /** `SECTION_PLAN` 의 한 칸. 제목·역할·기본 펼침이 전부 거기서 온다(정본 한 곳). */
  plan: SectionPlan;
  /** 겉 `<section>` 에 함께 붙일 class. 기존 스타일·시험이 이 이름으로 카드를 찾는다. */
  className: string;
  /** 접혀 있어도 항상 보이는 핵심 한 줄. 없으면(null) 요약 줄 자체를 안 그린다. */
  summary: ReactNode;
  /** 펼쳤을 때 나오는 본문. 없으면 본문 칸도 접기 버튼도 안 만든다. */
  children?: ReactNode;
  /**
   * **밖에서 이 카드를 펼치라고 부르는 신호.** 값이 바뀔 때마다(보통 1씩 올린다) 펼친다.
   *
   * 왜 boolean 이 아니라 **바뀌는 숫자**인가 — "펼쳐라"는 명령은 같은 요청이 여러 번 올 수
   * 있는데(시세 줄을 두 번 누르는 등), boolean 은 이미 true 면 아무 일도 안 일어난다.
   *
   * ⚠️ 값이 정해져 있으면 **첫 렌더에도 한 번 펼친다.** 그래서 이 prop 은 `defaultOpen`
   *    이 참인 카드에만 준다(지금은 층 목록 하나). 접힌 채로 시작해야 하는 카드에 주면
   *    첫 화면 펼침 상한이 조용히 깨진다.
   */
  openSignal?: number;
  /**
   * 펼침/접힘이 바뀔 때 밖에 알린다.
   *
   * 이 카드 안의 내용을 **가리키는 다른 카드**가 있을 때만 쓴다 — 다른 카드의 줄이
   * `aria-expanded` 로 "그 층이 펼쳐져 있다"고 말하는데, 정작 층 목록 카드가 접혀 있으면
   * 그 말이 거짓이 된다(처음 쓴 곳 = 옛 참고 시세 줄 · 결정 0041 로 내렸다). 상태를 위로
   * 끌어올리지 않고 **알려 주기만** 한다.
   */
  onToggle?: (open: boolean) => void;
  /**
   * 날짜 줄의 자료 조각 중 **카드가 제 줄들로 아는 기준 글**(이름 뒤 글 전체 · `cardSourceLine` 의 `basisOverride`).
   * 지금은 부동산원 조각만(결정 0046 — 임대 동향 · 층별 공표값 카드). 안 주면 서버 표 값 그대로 · null 이면 그 조각을 뺀다.
   */
  sourceBasis?: Partial<Record<CardSourceKey, string | null>>;
};

export function SectionCard({
  cardKey,
  plan,
  className,
  summary,
  children,
  openSignal,
  onToggle,
  sourceBasis,
}: Props) {
  const [open, setOpen] = useState(plan.defaultOpen);
  const bodyId = useId();

  /*
    역할을 바꾸면 카드 표가 **다른 객체**로 온다 — 그때 펼침을 새 표대로 다시 세운다(결정 0036
    결정 18 · `useState` 초기값은 첫 렌더 한 번만 읽히므로 그냥 두면 옛 역할의 펼침이 남는다).
    ⓘ 그리는 도중에 상태를 맞추는 React 공식 꼴이다(effect 로 하면 옛 펼침이 한 번 그려진다).
    ⚠️ 같은 역할이면 같은 객체여야 한다 — `sectionPlansFor` 가 역할마다 한 번만 만들어 둔다.
  */
  const [shownPlan, setShownPlan] = useState(plan);
  if (shownPlan !== plan) {
    setShownPlan(plan);
    setOpen(plan.defaultOpen);
  }

  // ⚠️ `Children.count` 를 쓰면 안 된다 — `false`·`null` 같은 "안 그리는 것"도 하나로 센다
  //    (`{cond && <p/>}` 가 거짓일 때가 정확히 그 경우다). `toArray` 는 그것들을 걸러 낸다.
  const hasBody = Children.toArray(children).length > 0;

  useEffect(() => {
    if (openSignal !== undefined) setOpen(true);
  }, [openSignal]);

  useEffect(() => {
    onToggle?.(open);
  }, [open, onToggle]);

  // 본문이 없으면 접힌 것이 아니라 **접을 것이 없는** 상태다. 표시용 class 도 안 붙인다.
  const collapsed = hasBody && !open;

  return (
    <section className={`card ${className}${collapsed ? ' card--closed' : ''}`}>
      {/*
        WAI-ARIA 아코디언 표준형: 제목(h3) 안에 버튼 하나. 버튼을 h3 밖에 두면 제목이
        목차에서 사라지고, 반대로 h3 를 버튼 안에 넣으면 문법에 어긋난다(button 안에는
        문단 요소를 못 넣는다).
      */}
      <h3 className="card__h">
        {hasBody ? (
          <button
            type="button"
            className="card__toggle"
            aria-expanded={open}
            // 본문은 접혀 있어도 자리에 있으므로(아래 주석) 늘 그것을 가리킨다 — WAI-ARIA
            // 아코디언 표준형이다. 버튼 자체가 `hasBody` 일 때만 생기니 가리킬 곳은 항상 있다.
            aria-controls={bodyId}
            onClick={() => {
              if (!open) countOnce('card_open', cardKey);
              setOpen((v) => !v);
            }}
          >
            <span className="card__title">{plan.title}</span>
            <span className="card__role">{plan.role}</span>
            {/* 화살표는 상태를 눈으로 보여줄 뿐이다 — 읽어 주는 기기에는 aria-expanded 가
                이미 같은 말을 하므로 겹쳐 읽히지 않게 감춘다. */}
            <span className="card__caret" aria-hidden="true">
              {open ? '▲' : '▼'}
            </span>
          </button>
        ) : (
          <span className="card__head">
            <span className="card__title">{plan.title}</span>
            <span className="card__role">{plan.role}</span>
          </span>
        )}
      </h3>

      {plan.sources && plan.sources.length > 0 && <CardSourceLine sources={plan.sources} basis={sourceBasis} />}

      {summary !== null && summary !== undefined && <p className="card__summary">{summary}</p>}

      {/*
        ⛔ 접혀 있어도 **본문을 그려 둔다** — 감추기만 한다(예전에는 아예 안 그렸다).

        왜 바꿨나 — 그러지 않으면 **종이로 뽑을 때 그 카드가 통째로 빠진다.** 인쇄 규칙(CSS)은
        보이는 것을 바꿀 뿐, 화면에 아예 없는 것을 되살릴 수는 없다. 2026-08-25 실측에서 접힌
        『참고 매매 시세』가 제목만 남고 값이 전부 사라진 종이가 나왔다(결정 0020).

        그려 두고 감추면 인쇄 규칙 한 줄로 되살아나고, 무엇보다 사용자가 **Ctrl+P 를 직접
        누르거나 브라우저 메뉴로 인쇄해도** 똑같은 종이가 나온다 — "인쇄 버튼을 눌렀을 때만
        펼치는" 방식은 그 길들을 막지 못한다.

        ⓘ `hidden` 은 눈에서만 감추는 것이 아니라 **읽어 주는 기기에서도 감춘다**(UA 가
          `display:none` 을 준다). 접힘의 뜻은 그대로 지켜진다.
        ⚠️ 그래서 시험은 "DOM 에 없다"가 아니라 **"안 보인다"**를 봐야 한다 — 앞의 것은 이제
          거짓이고, 사용자가 실제로 겪는 것은 뒤의 것이다.
      */}
      {hasBody && (
        <div className="card__body" id={bodyId} hidden={!open}>
          {children}
        </div>
      )}
    </section>
  );
}

/**
 * 제목 바로 아래 '자료: 이름 날짜 · …' 한 줄(S3 · 👤 2026-10-16 · 결정 ① 글 꼴 「자료 이름 + 날짜」 · ③ 13px 회색).
 *
 * ⛔ 날짜는 서버 신선도 표에서만 온다(`loadDataFreshness` — 맨 아래 표와 **같은 한 번의 요청**). 코드에 날짜를 적지 않는다.
 * ⛔ 표를 못 받았거나 그 자료 줄이 없으면 **그리지 않는다**(카드는 그대로 — 맨 아래 표가 실패를 따로 안내한다).
 * ⓘ 접혀 있어도 보인다(요약 줄과 같은 자리 성격) · 종이에도 나온다. 13px 은 `@media screen` 묶음에만 있다.
 */
function CardSourceLine({
  sources,
  basis,
}: {
  sources: readonly CardSourceKey[];
  basis?: Partial<Record<CardSourceKey, string | null>>;
}) {
  const [rows, setRows] = useState<DataFreshnessRow[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    void loadDataFreshness().then((data) => {
      if (!cancelled) setRows(data);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const line = cardSourceLine(sources, rows, basis);
  return line === null ? null : <p className="card__src">{line}</p>;
}
