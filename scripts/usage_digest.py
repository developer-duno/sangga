# -*- coding: utf-8 -*-
"""방문 세는 장치의 지난주 신호 한 낱말을 받아 온다 (결정 0048 물결 2).

`api.get_usage_signal()` 을 한 번 불러 셋 중 하나를 GitHub Actions 에 넘긴다 — 의견함 주간 알림 워크플로의
「신호를 고정 글에 적는다」 걸음이 그 낱말을 글로 바꿔 이슈 하나에 고쳐 쓴다.

  counting  지난주에 사람 방문이 있었다
  no_human  화면은 열렸는데 사람 몸짓이 0
  suspect   화면 열림도 0 — 장치 고장 의심

⛔ 이 스크립트는 **숫자를 못 본다**(서버 함수가 낱말만 돌려준다). 레포가 공개라 방문 숫자는 이슈·로그에 안 적는다 —
   자세한 숫자는 본 폴더에서 `python scripts/dbx.py -c "select * from get_usage_stats(2)"` 로만 읽는다.

종료 코드: 0 정상 · 1 조회 실패(모르는 낱말 포함) · 2 변수 없음.
⚠️ 표준 라이브러리만 쓴다 — 워크플로에 설치 단계가 없다.
"""

from __future__ import annotations

import argparse
import os
import sys

from feedback_digest import CallFailed, _emit_output, rpc

SIGNAL_FN = "get_usage_signal"
SIGNALS = ("counting", "no_human", "suspect")


def fetch_signal(base_url: str, anon_key: str) -> str:
    """지난주 신호 한 낱말. 셋 밖의 답은 실패다 — 모르는 글자를 공개 이슈로 흘리지 않는다."""
    signal = rpc(base_url, anon_key, SIGNAL_FN, {})
    if signal not in SIGNALS:
        raise CallFailed(f"{SIGNAL_FN} 응답이 정해 둔 낱말이 아닙니다.")
    return signal


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="방문 세는 장치의 지난주 신호를 읽는다(숫자는 안 본다).")
    parser.add_argument(
        "--url",
        default=os.environ.get("SANGGA_SUPABASE_URL"),
        help="Supabase 프로젝트 URL (기본값: 환경변수 SANGGA_SUPABASE_URL)",
    )
    parser.add_argument(
        "--anon-key",
        default=os.environ.get("SANGGA_SUPABASE_ANON_KEY"),
        help="Supabase 공개(anon) 키 (기본값: 환경변수 SANGGA_SUPABASE_ANON_KEY)",
    )
    args = parser.parse_args(argv)

    if not args.url or not args.anon_key:
        print("SANGGA_SUPABASE_URL / SANGGA_SUPABASE_ANON_KEY 가 필요합니다.")
        return 2

    try:
        signal = fetch_signal(args.url.rstrip("/"), args.anon_key)
    except CallFailed as ex:
        print(f"[실패] {ex}")
        return 1

    print(f"[신호] {signal}")
    _emit_output("signal", signal)
    return 0


if __name__ == "__main__":
    sys.exit(main())
