import type { ReactNode } from 'react';
import type { FeedbackContext } from '../lib/feedback';

import { DataFreshness } from './DataFreshness';
import { FeedbackBox } from './FeedbackBox';
import { HandoffLinks } from './HandoffLinks';
import { HomeScreenHint } from './HomeScreenHint';

const BIZ_ADDRESS = '대전광역시 유성구 계룡로38번길 92, 201호(구암동, 황제빌라)';
const BIZ_EMAIL = 'kyh11kyh@gmail.com';

/**
 * 화면 맨 아래 — 이 자료를 어떻게 받아들여야 하는지 + 한마디 남기는 자리.
 *
 * 왜 필요한가 — 배포 전까지 이 앱에는 하단 영역이 아예 없었다. 그래서 보는 사람은
 * ①이 숫자를 어디까지 믿어도 되는지 ②이상한 걸 봤을 때 어디에 말해야 하는지를
 * 알 길이 없었다. 둘 다 "다 보고 난 다음"에 필요한 것이라 같은 자리에 둔다.
 *
 * ⛔ 안내 문구에 '적정가격·감정가·평가액·가치평가' 를 쓰지 않는다(절대 규칙 2 — 감정평가는
 *    감정평가사 독점 업무다). 여기서는 그 반대를 말한다: **이것은 평가가 아니다.**
 * ⛔ 자료 출처(공공누리 1유형 의무)를 여기에 모아 적지 않는다. 출처는 그 자료를 실제로
 *    쓴 섹션이 **자기가 쓴 것만** 적는다(지도·상권 카드) — 여기에 모아 두면 안 쓴 출처를
 *    덧붙이게 되고 그건 지어낸 출처다.
 * ⓘ 넘기기 구역 바로 뒤의 「함께 보면 좋은 사이트」는 형제 사이트(그집얼마·미분양 아파트
 *    비교) 링크 두 개뿐이다(2026-10-06 · 그집얼마 인계 10-05). 남의 서비스로 넘기는 구역과
 *    성격이 달라 따로 세우고, 종이에서는 빠진다. ⛔ 그룹 이름은 붙이지 않고 링크만 둔다 —
 *    그집얼마 가 네이버 매물을 보여 주는 사이트라 한 그룹으로 묶어 부르지 않는다(사장님 결정).
 */

interface Props {
  /** 무엇을 보던 중이었나. 의견함이 함께 실어 보낸다. */
  feedbackContext?: FeedbackContext;
  /** 의견함을 열라는 신호(`FeedbackBox` 의 `openSignal`). */
  feedbackSignal?: number;
  /**
   * 휴대폰 「더보기」 탭(결정 0039 W4a · 메인 판단 ⑨) — 맨 앞에 끼울 것(작은 역할 단추 줄)과 차례 바꾸기.
   * 눈 차례 = 맨 앞 → 의견함 → 안내 → 넘기기 링크 → 형제 사이트 → 자료 신선도 — CSS `order`(`.foot--phone` · 720 화면 묶음)로만 바꾼다.
   * ⛔ 의견함 DOM 자리는 늘 맨 뒤(넓은 화면과 같은 자리) — 폰을 돌려 720 경계를 넘어도 의견함이 다시 태어나 쓰던 글이 지워지지
   *    않게(검사 🟡 F8). 그래서 낭독기·탭 키 차례는 의견함이 맨 뒤다.
   * ⓘ 넓은 화면은 둘 다 안 준다 — 지금 차례 그대로. 종이는 `screen` 묶음이 안 먹어 DOM 차례 그대로.
   */
  lead?: ReactNode;
  phoneOrder?: boolean;
}

export function AppFooter({ feedbackContext, feedbackSignal, lead = null, phoneOrder = false }: Props) {
  return (
    <footer className={`foot${phoneOrder ? ' foot--phone' : ''}`}>
      {lead}
      {/*
        홈 화면에 두고 앱처럼 쓰기(👤 2026-10-19 W4b 3번 「가」) — 휴대폰 「더보기」에서만(넓은 화면 DOM 0). 눈 차례 = 역할 줄 → 의견함 →
        **이 상자** → 안내 → …(의견함만 order 1 · 나머지는 order 2 라 DOM 차례대로 — 그래서 안내 앞 DOM 자리에 둔다).
      */}
      {phoneOrder && <HomeScreenHint />}
      <div className="foot__notice">
        <p className="foot__lead">이 화면을 어디까지 믿어도 되나</p>
        <ul className="foot__list">
          <li>
            공공데이터(건축물대장·상권정보·실거래·상권경계)를 가공한 <strong>참고 자료</strong>
            입니다. 감정평가가 아니며, 그 대신으로 쓸 수 없습니다.
          </li>
          <li>
            <strong>
              신고·고시·조사된 값은 원본 그대로 나르고, 우리가 세어 낸 집계에는 '집계'·'비교값'이라고
              적습니다.
            </strong>
          </li>
          <li>
            원본이 안 적어 둔 칸은 <strong>"미상"</strong>으로 보입니다 — 값이 0이라는 뜻이
            아닙니다.
          </li>
          <li>
            실제 계약 전에는 등기부등본·건축물대장 원본과 <strong>현장 확인</strong>이
            필요합니다.
          </li>
        </ul>
      </div>

      {/*
        넘기기 링크 구역(결정 0014 §5) — 안내 문구 **바로 뒤**다. "여기까지가 우리가 아는
        것"을 말한 다음에 "그 다음은 저기서"가 오는 순서라, 이 두 덩어리 사이에 다른 것이
        끼면 말이 끊긴다. 종이에서는 이 구역만 통째로 빠진다(`@media print` 의 `.links`).
      */}
      <HandoffLinks />
      {/*
        형제 사이트 링크 — 넘기기 구역 **안에 섞지 않는다**. 저건 "이 일을 잘하는 남의 곳으로
        넘기기"이고 이건 같은 사람이 만든 다른 사이트라 성격이 다르다. 종이에서는 이 구역도
        통째로 빠진다(`@media print` 의 `.family`).
      */}
      <nav aria-label="함께 보면 좋은 사이트" className="family">
        <p className="family__h">함께 보면 좋은 사이트</p>
        <ul className="family__list">
          <li>
            {/* ⚠️ 새 창으로 열되 `rel` 을 함께 준다 — 넘기기 링크와 같은 규칙. */}
            <a
              className="family__a"
              href="https://xn--2i0b17tjtjo6d.com"
              rel="noopener noreferrer"
              target="_blank"
            >
              그집얼마(아파트 매물·시세)
            </a>
          </li>
          <li>
            <a
              className="family__a"
              href="https://xn--hg3bi2ac4o1ig57cnoa.com"
              rel="noopener noreferrer"
              target="_blank"
            >
              미분양 아파트 비교
            </a>
          </li>
        </ul>
      </nav>
      {/* "언제 것인가"는 "어디까지 믿어도 되나"의 나머지 절반이다 — 근거와 한계를 읽은
          바로 다음에 오는 것이 자연스럽다. 서버가 못 답하면 이 자리만 조용히 빈다. */}
      <DataFreshness />

      {/* 사업자 정보 한 줄(👤 2026-12-25 「그림대로 넣기」) — 미분양 사이트 꼬리말과 같은 글, 값은 사업자등록증 그대로.
          그룹 이름은 여전히 붙이지 않는다. 종이에서는 빠진다(`@media print` 의 `.foot__biz`). */}
      <p className="foot__biz">
        이로움기획 | 대표 김상원 | <span className="foot__biz-no">사업자등록번호 267-02-01775</span>
      </p>
      {/* 주소·이메일(👤 2026-12-31) — 그집얼마 바닥글 둘째 줄과 같은 글. 전화번호·통신판매 신고번호는 넣지 않는다. 종이에서 빠진다. */}
      <p className="foot__addr">
        {BIZ_ADDRESS} | 이메일{' '}
        <a className="foot__mail" href={`mailto:${BIZ_EMAIL}`}>
          {BIZ_EMAIL}
        </a>
      </p>
      {/* 방문 세기 안내(👤 2026-12-31 「가」 · 결정 0049) — ⛔ 고르신 글 그대로. 세는 것·이 기기에 남기는 것(`lib/usageCount.ts`)이
          바뀌면 이 글이 거짓이 된다 → 먼저 여쭙는다. 종이에서 빠진다. */}
      <p className="foot__count">
        방문 횟수를 익명 숫자로만 셉니다. 누가, 어느 건물을 봤는지는 세지 않습니다. 다시 오셨는지 알려고 이 기기에{' '}
        <span className="foot__count-mark">'처음 온 날'</span> 표시 하나를 남깁니다.
      </p>

      <FeedbackBox context={feedbackContext} openSignal={feedbackSignal} />
    </footer>
  );
}
