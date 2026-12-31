import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, cleanup, within, fireEvent } from '@testing-library/react';

/**
 * 화면 맨 아래 — 「함께 보면 좋은 사이트」 구역 시험(2026-10-06 · 그집얼마 인계 10-05).
 *
 * 여기서 지키는 것 둘:
 *  ① **링크 두 개의 글자·주소·새 창·`rel`** — `rel` 이 없으면 새 창으로 열린 쪽이 우리 창을
 *     되돌려 다른 주소로 보낼 수 있다. 눈으로는 절대 안 보이는 종류라 시험이 방어선이다.
 *  ② **이 이름의 구역이 하나뿐** — 넘기기 구역(`HandoffLinks`) 안에 섞이거나 두 번 그려지면
 *     읽어 주는 기기에서 같은 이름의 길잡이가 겹친다.
 *
 * 신선도 표·의견함은 서버를 부르므로 그 입구만 막아 둔다(답이 없으면 신선도 표는 조용히 빈다).
 */

vi.mock('../lib/supabase', () => ({
  supabase: {
    rpc: () => Promise.resolve({ data: null, error: { code: 'PGRST202', message: 'none' } }),
  },
}));

const { AppFooter } = await import('./AppFooter');

afterEach(cleanup);

const FAMILY = [
  { label: '그집얼마(아파트 매물·시세)', href: 'https://xn--2i0b17tjtjo6d.com' },
  { label: '미분양 아파트 비교', href: 'https://xn--hg3bi2ac4o1ig57cnoa.com' },
];

describe('AppFooter — 함께 보면 좋은 사이트', () => {
  it('접근 이름 「함께 보면 좋은 사이트」의 nav 가 하나 서고 머리말이 보인다', () => {
    render(<AppFooter />);

    const navs = screen.getAllByRole('navigation', { name: '함께 보면 좋은 사이트' });
    expect(navs).toHaveLength(1);
    expect(within(navs[0]).getByText('함께 보면 좋은 사이트')).toBeTruthy();
  });

  it('★ 링크 두 개 — 글자 그대로 · 주소 · 새 창 + rel', () => {
    render(<AppFooter />);

    const nav = screen.getByRole('navigation', { name: '함께 보면 좋은 사이트' });
    const links = within(nav).getAllByRole('link');
    expect(links).toHaveLength(FAMILY.length);

    for (const f of FAMILY) {
      const a = within(nav).getByRole('link', { name: f.label });
      expect(a.getAttribute('href'), `${f.label} 주소`).toBe(f.href);
      expect(a.getAttribute('target'), `${f.label} 새 창`).toBe('_blank');
      expect(a.getAttribute('rel'), `${f.label} rel`).toBe('noopener noreferrer');
    }
  });

  it('넘기기 구역(「더 필요하면 여기서」) 안에 섞이지 않는다', () => {
    render(<AppFooter />);

    const handoff = screen.getByRole('heading', { name: '더 필요하면 여기서' }).closest('section');
    expect(handoff).not.toBeNull();
    for (const f of FAMILY) {
      expect(within(handoff as HTMLElement).queryByRole('link', { name: f.label })).toBeNull();
    }
  });
});

describe('AppFooter — 휴대폰 더보기 차례(결정 0039 W4a)', () => {
  it('★ 의견함은 차례를 바꿔도 같은 자리(맨 뒤) — 폰을 돌려 휴대폰 ↔ 넓은 꼴이 바뀌어도 쓰던 글이 남는다(검사 🟡 F8)', () => {
    const lead = <section className="role">역할 줄</section>;
    const { container, rerender } = render(<AppFooter lead={lead} phoneOrder />);
    const foot = container.querySelector('footer.foot')!;
    expect(foot.classList.contains('foot--phone')).toBe(true);
    expect(foot.firstElementChild?.classList.contains('role')).toBe(true);
    expect(foot.lastElementChild?.classList.contains('fb')).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '의견 보내기' }));
    const box = within(foot as HTMLElement).getByRole('textbox') as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: '쓰던 글' } });

    rerender(<AppFooter />);
    expect(foot.classList.contains('foot--phone')).toBe(false);
    expect(foot.firstElementChild?.classList.contains('foot__notice')).toBe(true);
    const after = within(foot as HTMLElement).getByRole('textbox') as HTMLTextAreaElement;
    expect(after).toBe(box); // 같은 물건 — 다시 태어나지 않았다
    expect(after.value).toBe('쓰던 글');
  });
});

describe('AppFooter — 이 화면을 어디까지 믿어도 되나 (결정 0041 보완 1차 B8)', () => {
  it('추정값 문장 대신 「원본 그대로 · 집계·비교값 표시」 문장이 선다', () => {
    const { container } = render(<AppFooter />);
    const list = container.querySelector('.foot__list') as HTMLElement;
    expect(list.textContent).toContain(
      "신고·고시·조사된 값은 원본 그대로 나르고, 우리가 세어 낸 집계에는 '집계'·'비교값'이라고 적습니다.",
    );
    // 참고 시세(추정)를 내렸으니 "추정이라고 적는다"는 약속은 화면에서 빠진다.
    expect(list.textContent).not.toContain('"추정"이라고');
  });
});

describe('AppFooter — 사업자 정보 한 줄 (👤 2026-12-25)', () => {
  it('사업자등록증 글자 그대로 한 번만 나오고, 주소 줄 바로 앞에 선다', () => {
    const { container } = render(<AppFooter />);
    const lines = container.querySelectorAll('.foot__biz');
    expect(lines).toHaveLength(1);
    expect(lines[0].textContent).toBe('이로움기획 | 대표 김상원 | 사업자등록번호 267-02-01775');
    expect(lines[0].nextElementSibling?.classList.contains('foot__addr')).toBe(true);
  });
});

describe('AppFooter — 방문 세기 안내 (👤 2026-12-31 「가」)', () => {
  it('고르신 세 문장 그대로 한 번만 나오고, 의견함 바로 앞에 선다 · 누를 것은 없다', () => {
    const { container } = render(<AppFooter />);
    const lines = container.querySelectorAll('.foot__count');
    expect(lines).toHaveLength(1);
    expect(lines[0].textContent).toBe(
      "방문 횟수를 익명 숫자로만 셉니다. 누가, 어느 건물을 봤는지는 세지 않습니다. 다시 오셨는지 알려고 이 기기에 '처음 온 날' 표시 하나를 남깁니다.",
    );
    expect(lines[0].querySelector('a, button, details')).toBeNull();
    expect(lines[0].nextElementSibling?.classList.contains('fb')).toBe(true);
  });
});

describe('AppFooter — 주소·이메일 한 줄 (👤 2026-12-31)', () => {
  it('승인받은 글자 그대로 한 번만 나오고, 방문 세기 안내 바로 앞에 선다', () => {
    const { container } = render(<AppFooter />);
    const lines = container.querySelectorAll('.foot__addr');
    expect(lines).toHaveLength(1);
    expect(lines[0].textContent).toBe(
      '대전광역시 유성구 계룡로38번길 92, 201호(구암동, 황제빌라) | 이메일 kyh11kyh@gmail.com',
    );
    expect(lines[0].nextElementSibling?.classList.contains('foot__count')).toBe(true);
  });

  it('이메일만 링크다 — 글자도 주소도 그 메일', () => {
    const { container } = render(<AppFooter />);
    const links = container.querySelectorAll('.foot__addr a');
    expect(links).toHaveLength(1);
    expect(links[0].textContent).toBe('kyh11kyh@gmail.com');
    expect(links[0].getAttribute('href')).toBe('mailto:kyh11kyh@gmail.com');
  });

  it('전화번호와 통신판매업 신고번호는 바닥글에 없다', () => {
    const { container } = render(<AppFooter />);
    const foot = container.querySelector('footer.foot')!;
    expect(foot.textContent).not.toMatch(/0\d{1,2}-\d{3,4}-\d{4}/);
    expect(foot.textContent).not.toContain('통신판매');
    expect(foot.querySelector('a[href^="tel:"]')).toBeNull();
  });
});
