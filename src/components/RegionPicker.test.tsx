import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup, fireEvent, waitFor } from '@testing-library/react';
import { SIDOS } from '../lib/regions';
import type { OpenSigungu } from '../types';

/**
 * 지역 게이트 + 구 고르기 테스트 (결정 0006 + 2026-08-13e 사장님 결정).
 *
 * 핵심 불변식 둘:
 * ① 전국을 다 보여주되 열린 곳만 열려 있다고 말한다 — 지역명을 테스트에 박지 않는다.
 * ② 열린 시도를 누르면 실제로 자료가 있는 구만 서버(`list_open_sigungu`)에서 받아
 *    보여주고, 고른 구가 코드+이름으로 부모에 전달된다.
 */

const rpc = vi.fn();
vi.mock('../lib/supabase', () => ({
  supabase: { rpc: (...args: unknown[]) => rpc(...args) },
}));

const { RegionPicker } = await import('./RegionPicker');

function gu(over: Partial<OpenSigungu> = {}): OpenSigungu {
  return {
    sido_code: '11',
    sido_nm: '서울',
    sigungu_code: '11680',
    sigungu_nm: '강남구',
    building_cnt: 14223,
    ...over,
  };
}

beforeEach(() => {
  rpc.mockReset();
  rpc.mockResolvedValue({ data: [gu()], error: null });
});

afterEach(() => cleanup());

// ── regions.ts ──────────────────────────────────────────────────────────

describe('regions.ts', () => {
  it('전국 시도를 담는다(광주·전남 통합 반영 후 16개)', () => {
    expect(SIDOS).toHaveLength(16);
  });

  it('시도 코드는 2자리 숫자이고 중복이 없다', () => {
    const codes = SIDOS.map((s) => s.code);
    expect(new Set(codes).size).toBe(codes.length);
    for (const c of codes) expect(c).toMatch(/^\d{2}$/);
  });

  it('옛 광주(29)·전남(46) 코드는 목록에 없다 — 전남광주(12)로 통합됐다', () => {
    const codes = new Set(SIDOS.map((s) => s.code));
    expect(codes.has('29')).toBe(false);
    expect(codes.has('46')).toBe(false);
    expect(codes.has('12')).toBe(true);
  });

  it('화면 문구는 코드에 박힌 목록을 쓰지 않는다 — 진실은 서버 목록 하나뿐이다', async () => {
    // 서버가 서울만 준 상황: 문구도 "서울"이어야 한다. 하드코딩을 쓰면 "서울·대전"이 나온다.
    rpc.mockResolvedValue({ data: [gu()], error: null });
    render(<RegionPicker selectedSigungu={null} onSelectSigungu={vi.fn()} />);
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());
    expect(screen.queryByText(/서울·대전/)).toBeNull();
  });
});

// ── RegionPicker — 시도 목록·잠긴 지역 안내 (기존 동작 유지) ────────────────

describe('RegionPicker — 시도 목록', () => {
  function setup(
    over: Partial<Parameters<typeof RegionPicker>[0]> = {},
    list: OpenSigungu[] = [
      gu(),
      gu({ sigungu_code: '11440', sigungu_nm: '마포구' }),
      gu({ sido_code: '30', sido_nm: '대전광역시', sigungu_code: '30200', sigungu_nm: '유성구' }),
    ],
  ) {
    rpc.mockResolvedValue({ data: list, error: null });
    const onSelectSigungu = vi.fn();
    const rendered = render(
      <RegionPicker selectedSigungu={null} onSelectSigungu={onSelectSigungu} {...over} />,
    );
    return { onSelectSigungu, ...rendered };
  }

  it('자료가 없는 지역은 아예 보여주지 않는다', async () => {
    // 사장님 결정(2026-08-13): "굳이 서비스 안 하는 도시를 보여줘야 할까?"
    // 예전에는 전국 17개를 다 그리고 잠긴 곳을 🔒 로 표시했다. 누를 수 없는 칩을
    // 늘어놓는 대신 안내 문장 한 줄로 대신한다.
    setup();
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());

    const shown = SIDOS.filter((s) =>
      screen.queryByRole('button', { name: new RegExp(`^${s.name}$`) }),
    );
    expect(shown.map((s) => s.code).sort()).toEqual(['11', '30']);
    expect(screen.queryByText(/🔒/)).toBeNull();
  });

  it('목록은 서버 응답에서 뽑는다 — 프론트에 박아 두지 않는다', async () => {
    // 자료가 한 시도만 오면 한 칩만 보여야 한다. 하드코딩이면 이 검사가 깨진다.
    setup({}, [gu()]);
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());
    expect(screen.queryByRole('button', { name: '대전' })).toBeNull();
  });

  it('강조는 한 번에 하나뿐이다 — 여러 도시가 동시에 선택된 것처럼 보이면 안 된다', async () => {
    // 사장님이 실제로 발견한 버그(2026-08-13): `--on` 이 "열린 지역"을 뜻해서
    // 열린 시도가 전부 파랗게 칠해졌고, 자료 있는 곳만 남기자 모든 칩이 선택된
    // 것처럼 보였다. 이제 `--on` 은 "지금 펼친 시도" 하나만 가리킨다.
    setup();
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());

    const chips = () =>
      ['서울', '대전'].map((n) => screen.getByRole('button', { name: n }));
    expect(chips().filter((b) => b.className.includes('region__chip--on'))).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: '대전' }));
    const on = chips().filter((b) => b.className.includes('region__chip--on'));
    expect(on).toHaveLength(1);
    expect(on[0].textContent).toBe('대전');
  });

  it('시도를 누르면 그 시도의 구만 펼쳐지고, 다시 누르면 접힌다', async () => {
    setup();
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: '서울' }));
    expect(screen.getByRole('button', { name: /^강남구/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^유성구/ })).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: '서울' }));
    expect(screen.queryByRole('button', { name: /^강남구/ })).toBeNull();
  });

  it('다른 시도를 누르면 그쪽 구로 갈아탄다', async () => {
    setup();
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());

    fireEvent.click(screen.getByRole('button', { name: '서울' }));
    fireEvent.click(screen.getByRole('button', { name: '대전' }));
    expect(screen.getByRole('button', { name: /^유성구/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^강남구/ })).toBeNull();
  });

  it('"다른 지역은 준비 중" 안내는 남긴다 — 목록에서 뺐다고 영영 안 된다는 뜻은 아니다', async () => {
    const { container } = setup();
    await waitFor(() => expect(screen.getByRole('button', { name: '서울' })).toBeTruthy());
    expect(screen.getByText(/준비 중/)).toBeTruthy();
    // 안내 문구가 실제로 지역 이름을 적는지도 함께 본다 — "준비 중"만 검사하면 이름이
    // 통째로 빠져도 초록이다. ⛔ 이 '서울·대전'은 **서버가 준 목록**에서 나온 값이다
    // (setup 기본 응답이 두 시도를 준다). 코드에 박힌 목록으로 되돌리지 말 것.
    expect(container.querySelector('.region__lead')?.textContent ?? '').toContain('서울·대전');
  });
});

// ── RegionPicker — 구 고르기 (2026-08-13 신설) ──────────────────────────────

describe('RegionPicker — 구 목록', () => {
  function setup(over: Partial<Parameters<typeof RegionPicker>[0]> = {}) {
    const onSelectSigungu = vi.fn();
    render(
      <RegionPicker selectedSigungu={null} onSelectSigungu={onSelectSigungu} {...over} />,
    );
    return { onSelectSigungu };
  }

  it('구 목록을 서버에서 받아 그린다 — 열린 시도를 누르면 그 시도의 구만 보인다', async () => {
    rpc.mockResolvedValue({
      data: [
        gu({ sigungu_code: '11680', sigungu_nm: '강남구' }),
        gu({ sigungu_code: '30170', sido_code: '30', sido_nm: '대전', sigungu_nm: '서구' }),
      ],
      error: null,
    });
    setup();
    await waitFor(() => expect(rpc).toHaveBeenCalledWith('list_open_sigungu'));

    fireEvent.click(screen.getByRole('button', { name: /^서울$/ }));
    await waitFor(() => expect(screen.getByRole('button', { name: /^강남구/ })).toBeTruthy());
    // 대전 구는 서울을 펼쳤을 때 안 섞여 나온다.
    expect(screen.queryByRole('button', { name: /^서구/ })).toBeNull();
  });

  it('구 칩에 그 구의 건물 수를 함께 적는다 — 서버가 이미 주는 값이다', async () => {
    // 고르기 전에 "여기는 볼 게 얼마나 있나"를 알 수 있게 한다(로드맵 Wave 2 PR-A).
    // ⚠️ 숫자를 화면에 박지 않는다 — 자료가 늘면 서버 값이 저절로 따라와야 한다.
    rpc.mockResolvedValue({
      data: [gu({ sigungu_code: '11680', sigungu_nm: '강남구', building_cnt: 14223 })],
      error: null,
    });
    setup();
    await waitFor(() => expect(screen.getByRole('button', { name: /^서울$/ })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /^서울$/ }));

    const chip = screen.getByRole('button', { name: /^강남구/ });
    expect(chip.textContent).toContain('14,223동');
  });

  it('건물 수가 0이면 그 칸을 아예 안 적는다 — "0동"은 고장난 것처럼 보인다', async () => {
    rpc.mockResolvedValue({
      data: [gu({ sigungu_code: '11680', sigungu_nm: '강남구', building_cnt: 0 })],
      error: null,
    });
    setup();
    await waitFor(() => expect(screen.getByRole('button', { name: /^서울$/ })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /^서울$/ }));

    const chip = screen.getByRole('button', { name: /^강남구/ });
    expect(chip.textContent).toBe('강남구');
  });

  it('구를 고르면 코드와 이름을 부모에게 알린다', async () => {
    rpc.mockResolvedValue({
      data: [gu({ sigungu_code: '11680', sigungu_nm: '강남구' })],
      error: null,
    });
    const { onSelectSigungu } = setup();
    // ⚠️ 시도 칩도 서버 응답(list_open_sigungu)을 받은 뒤에 그려진다 — 기다렸다 누른다.
    await waitFor(() => expect(screen.getByRole('button', { name: /^서울$/ })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /^서울$/ }));
    fireEvent.click(screen.getByRole('button', { name: /^강남구/ }));
    expect(onSelectSigungu).toHaveBeenCalledWith('11680', '강남구');
  });

  it('이미 고른 구를 다시 누르면 해제한다', async () => {
    rpc.mockResolvedValue({
      data: [gu({ sigungu_code: '11680', sigungu_nm: '강남구' })],
      error: null,
    });
    const { onSelectSigungu } = setup({ selectedSigungu: '11680' });
    await waitFor(() => expect(screen.getByRole('button', { name: /^서울$/ })).toBeTruthy());
    fireEvent.click(screen.getByRole('button', { name: /^서울$/ }));
    fireEvent.click(screen.getByRole('button', { name: /^강남구/ }));
    expect(onSelectSigungu).toHaveBeenCalledWith(null, null);
  });

  it('선택한 구가 있으면 화면에 알려주고, 해제 버튼으로 해제할 수 있다', async () => {
    rpc.mockResolvedValue({
      data: [gu({ sigungu_code: '11680', sigungu_nm: '강남구' })],
      error: null,
    });
    const { onSelectSigungu } = setup({ selectedSigungu: '11680' });
    await waitFor(() => expect(screen.getByText(/선택한 지역/)).toBeTruthy());
    // ⓘ 구 칩(링크)도 숨은 채 DOM 에 있어(결정 0042) '강남구' 글자는 둘 — 고른 지역 줄 안에서 본다.
    expect(screen.getByText(/선택한 지역/).textContent).toContain('강남구');

    fireEvent.click(screen.getByRole('button', { name: '선택 해제' }));
    expect(onSelectSigungu).toHaveBeenCalledWith(null, null);
  });

  describe('구 칩 = 진짜 링크(결정 0042 H4)', () => {
    const LIST = [
      gu({ sigungu_code: '11680', sigungu_nm: '강남구' }),
      gu({ sigungu_code: '11440', sigungu_nm: '마포구' }),
      gu({ sigungu_code: '30170', sido_code: '30', sido_nm: '대전', sigungu_nm: '서구' }),
    ];

    it('★ 시도를 안 펼쳐도 열린 구 전부가 `/?sgg=<코드>` 링크로 DOM 에 있다 — 펼치지 않은 것은 숨김', async () => {
      rpc.mockResolvedValue({ data: LIST, error: null });
      const { container } = render(<RegionPicker selectedSigungu={null} onSelectSigungu={vi.fn()} />);
      await waitFor(() => expect(screen.getByRole('button', { name: /^서울$/ })).toBeTruthy());
      const links = [...container.querySelectorAll<HTMLAnchorElement>('a[href^="/?sgg="]')];
      expect(links.map((a) => a.getAttribute('href'))).toEqual(['/?sgg=11680', '/?sgg=11440', '/?sgg=30170']);
      expect(links.every((a) => a.closest('.region__gus')!.hasAttribute('hidden'))).toBe(true);
      // 보이는 모습은 예전 그대로 — 펼친 시도의 구만 낭독기·눈에 보인다.
      fireEvent.click(screen.getByRole('button', { name: /^대전$/ }));
      expect(screen.getByRole('button', { name: /^서구/ })).toBeTruthy();
      expect(screen.queryByRole('button', { name: /^강남구/ })).toBeNull();
    });

    it('★ 보통 왼쪽 누름은 화면이 가로채 고르기 · Ctrl·Cmd·Shift·가운데 누름은 그대로 링크 · 스페이스로도 고른다', async () => {
      rpc.mockResolvedValue({ data: LIST, error: null });
      const onSelectSigungu = vi.fn();
      render(<RegionPicker selectedSigungu={null} onSelectSigungu={onSelectSigungu} />);
      await waitFor(() => expect(screen.getByRole('button', { name: /^서울$/ })).toBeTruthy());
      fireEvent.click(screen.getByRole('button', { name: /^서울$/ }));
      const chip = screen.getByRole('button', { name: /^마포구/ });
      expect(chip.tagName).toBe('A');
      expect(chip.getAttribute('aria-pressed')).toBe('false');

      for (const mod of [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }]) {
        expect(fireEvent.click(chip, mod), JSON.stringify(mod)).toBe(true); // preventDefault 안 함
      }
      expect(onSelectSigungu).not.toHaveBeenCalled();

      expect(fireEvent.click(chip)).toBe(false); // preventDefault
      expect(onSelectSigungu).toHaveBeenCalledWith('11440', '마포구');
      fireEvent.keyDown(chip, { key: ' ' });
      expect(onSelectSigungu).toHaveBeenCalledTimes(2);
    });
  });

  it('지역 목록을 못 받으면 이유를 말하고 다시 시도할 길을 준다', async () => {
    // 목록이 서버에서 오므로 실패하면 고를 것이 없다. 그때 조용히 빈 화면을 두면
    // "고장난 것"처럼 보인다 — 무슨 일인지 말하고 다시 시도 버튼을 준다.
    rpc.mockResolvedValue({ data: null, error: { message: 'network error' } });
    setup();
    await waitFor(() => expect(screen.getByText(/불러오지 못했습니다/)).toBeTruthy());
    expect(screen.getByRole('button', { name: '다시 시도' })).toBeTruthy();
    // 불러오기는 이미 끝났다 — 실패 옆에 "불러오는 중"이 남으면 기다리면 될 것처럼 읽힌다
    // (2026-12-31 결정 0048 물결 1 — 예전 시험은 거꾸로 남아 있는 것을 정답으로 봤다).
    expect(screen.queryByText(/불러오는 중/)).toBeNull();
  });

  it('「불러오는 중이에요」는 불러오는 동안에만 — 실패하면 사라지고, 다시 시도를 누르면 다시 선다', async () => {
    const LOADING = '볼 수 있는 지역을 불러오는 중이에요.';
    let answerFirst!: (v: unknown) => void;
    rpc.mockReturnValueOnce(new Promise((r) => (answerFirst = r)));
    setup();
    expect(screen.getAllByText(LOADING)).toHaveLength(1);

    answerFirst({ data: null, error: { message: 'network error' } });
    await waitFor(() => expect(screen.getAllByText(/지역 목록을 불러오지 못했습니다/)).toHaveLength(1));
    expect(screen.queryByText(LOADING)).toBeNull();

    let answerRetry!: (v: unknown) => void;
    rpc.mockReturnValueOnce(new Promise((r) => (answerRetry = r)));
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }));
    expect(screen.getAllByText(LOADING)).toHaveLength(1);

    answerRetry({ data: [gu()], error: null });
    await waitFor(() => expect(screen.getByText(/지금 보실 수 있는 지역은/)).toBeTruthy());
    expect(screen.queryByText(LOADING)).toBeNull();
  });

  it('받은 목록이 비어 있으면 「아직 볼 수 있는 지역이 없습니다」만 말한다 — 불러오는 중이 아니다', async () => {
    rpc.mockResolvedValue({ data: [], error: null });
    setup();
    await waitFor(() => expect(screen.getByText('아직 볼 수 있는 지역이 없습니다.')).toBeTruthy());
    expect(screen.queryByText(/불러오는 중/)).toBeNull();
  });
});
