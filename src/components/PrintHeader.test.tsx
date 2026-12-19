import { describe, it, expect, afterEach, beforeEach, vi } from 'vitest';
import { render, cleanup, fireEvent } from '@testing-library/react';
import { PrintHeader } from './PrintHeader';

/**
 * 종이에만 나오는 머리글.
 *
 * 여기서 지키는 것은 셋이다:
 *   ① 이 종이가 **무슨 건물인지**(이름·주소) — 없는 건물이 실재하므로 빈칸을 안 만든다
 *   ② **언제 뽑았는지** — 화면을 열어 두고 한참 뒤에 인쇄하는 것이 오히려 흔하다
 *   ③ **원본이 어디인지**(주소) — 링크 복사 버튼과 **같은 곳**이어야 한다(호스트만 사람이 읽는 한글로)
 *
 * ⚠️ 화면에서 안 보인다는 것은 CSS 라 여기서 못 본다(jsdom 은 우리 스타일시트를 안 읽는다).
 *    그건 E2E 가 인쇄 매체를 흉내 내 확인한다.
 */
const AT = new Date(2026, 7, 25, 3, 20); // 월은 0부터라 7 = 8월

beforeEach(() => {
  // Date 만 가짜로 세운다 — 타이머까지 가짜로 만들면 리액트의 비동기 도구가 멈춘다.
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(AT);
});

afterEach(() => {
  vi.useRealTimers();
  cleanup();
});

const URL_ = 'https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=1168010100106350002_1024112';
const PRINTED = 'https://그상가얼마.com/?sgg=11680&bld=1168010100106350002_1024112';

describe('PrintHeader — 종이 머리글', () => {
  it('건물 이름·주소·원본 주소를 적는다', () => {
    const { container } = render(
      <PrintHeader name="한국과학기술회관" address="서울특별시 강남구 테헤란로7길 22" url={URL_} />,
    );
    expect(container.querySelector('.printmeta__title')?.textContent).toBe('한국과학기술회관');
    expect(container.querySelector('.printmeta__addr')?.textContent).toBe(
      '서울특별시 강남구 테헤란로7길 22',
    );
    expect(container.querySelector('.printmeta__url')?.textContent).toBe(PRINTED);
    // 같은 곳인가 — 한글 주소를 브라우저가 읽으면 원래 주소가 된다.
    expect(new URL(PRINTED).href).toBe(URL_);
  });

  it('이름·주소가 없는 건물이면 빈칸 대신 그렇다고 적는다', () => {
    // 이름 없는 건물·주소 없는 건물이 실재한다. 빈 줄을 남기면 종이가 고장 난 것처럼 보인다.
    const { container } = render(<PrintHeader name={null} address={null} url={URL_} />);
    expect(container.querySelector('.printmeta__title')?.textContent).toBe('(이름 없는 건물)');
    expect(container.querySelector('.printmeta__addr')?.textContent).toBe('주소 없음');
  });

  it('처음 그릴 때 그 시각을 적는다', () => {
    const { container } = render(<PrintHeader name="가" address="나" url={URL_} />);
    expect(container.querySelector('.printmeta__when')?.textContent).toBe('2026-08-25 03:20 뽑음');
  });

  it('인쇄가 시작되기 직전에 시각을 다시 맞춘다 (오래 열어 둔 화면을 뽑는 경우)', () => {
    const { container } = render(<PrintHeader name="가" address="나" url={URL_} />);

    // 화면을 한참 열어 뒀다.
    vi.setSystemTime(new Date(2026, 7, 25, 6, 5));
    fireEvent(window, new Event('beforeprint'));

    // 열었을 때(03:20)가 아니라 뽑는 지금(06:05)이 적힌다.
    expect(container.querySelector('.printmeta__when')?.textContent).toBe('2026-08-25 06:05 뽑음');
  });

  it('사라진 뒤에는 인쇄 신호를 안 듣는다 (치우지 않으면 없는 화면을 고치려 든다)', () => {
    const { unmount } = render(<PrintHeader name="가" address="나" url={URL_} />);
    unmount();
    // 걷어내지 않았다면 여기서 없는 컴포넌트에 상태를 밀어 넣어 경고가 난다.
    expect(() => fireEvent(window, new Event('beforeprint'))).not.toThrow();
  });

  it('서비스 이름을 함께 적는다 — 종이만 받은 사람이 출처를 알 수 있게', () => {
    const { container } = render(<PrintHeader name="가" address="나" url={URL_} />);
    expect(container.querySelector('.printmeta__app')?.textContent).toBe('그상가얼마');
  });
});

/**
 * 머리 오른쪽 사무소 상자(결정 0036 결정 3 · 물결 1-C2). 역할 판단은 App 이 한다(중개사일 때만 `office` 를 준다).
 * 여기서는 ① 빈 칸뿐이면 상자 자체가 없고 ② 채운 칸만 정해진 차례로 찍힌다.
 */
describe('PrintHeader — 사무소 상자', () => {
  const EMPTY = { name: '', rep: '', regNo: '', phone: '', memo: '' };

  it('안 주거나 칸이 전부 비면(공백만이어도) 상자가 없다', () => {
    const a = render(<PrintHeader name="가" address="나" url={URL_} />);
    expect(a.container.querySelector('.printmeta__office')).toBeNull();
    cleanup();
    const b = render(<PrintHeader name="가" address="나" url={URL_} office={{ ...EMPTY, rep: '   ' }} />);
    expect(b.container.querySelector('.printmeta__office')).toBeNull();
  });

  it('채운 칸만 차례대로 — 빈 칸은 줄째 빠진다 · 양성 대조: 한 칸만 채워도 상자가 선다', () => {
    const { container } = render(
      <PrintHeader
        name="가"
        address="나"
        url={URL_}
        office={{ ...EMPTY, name: '역삼공인중개사', phone: '02-0000-0000', memo: '평일 9시~6시\n주차 가능' }}
      />,
    );
    const box = container.querySelector('.printmeta__office')!;
    expect([...box.querySelectorAll('p')].map((p) => p.textContent)).toEqual([
      '역삼공인중개사',
      '전화 02-0000-0000',
      '평일 9시~6시\n주차 가능',
    ]);
    expect(box.textContent).not.toContain('대표');
    expect(box.textContent).not.toContain('등록번호');
  });
});
