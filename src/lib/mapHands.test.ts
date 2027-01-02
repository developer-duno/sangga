import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { attachMapHands, DOUBLE_MS, farthestLevel, isJitter, liftToShow, wheelCounter } from './mapHands';

const wheel = (deltaY: number, over: Partial<WheelEvent> = {}) => ({ deltaX: 0, deltaY, deltaMode: 0, ctrlKey: false, ...over });
/** 한 번의 쓸기 — 사건을 다 넣고 끊긴 것까지. */
const sweep = (events: ReturnType<typeof wheel>[]) => {
  const c = wheelCounter();
  return events.reduce((n, e) => n + c.turn(e), 0) + c.end();
};
const times = (n: number, e: ReturnType<typeof wheel>) => Array.from({ length: n }, () => e);

describe('isJitter — 떨림인가 끌기인가', () => {
  it('손가락은 16px · 마우스는 8px 까지 누르기', () => {
    expect(isJitter(16, 0, 100, true)).toBe(true);
    expect(isJitter(17, 0, 100, true)).toBe(false);
    expect(isJitter(0, -8, 100, false)).toBe(true);
    expect(isJitter(0, -9, 100, false)).toBe(false);
  });
  it('비스듬한 흔들림은 곧은 거리로 잰다', () => {
    expect(isJitter(12, 12, 100, true)).toBe(false);
    expect(isJitter(11, 11, 100, true)).toBe(true);
  });
  it('0.5초가 넘으면 조금 움직여도 끌기', () => {
    expect(isJitter(5, 0, 500, true)).toBe(true);
    expect(isJitter(5, 0, 501, true)).toBe(false);
  });
});

describe('wheelCounter — 휠 사건을 배율 단계로', () => {
  it('마우스 휠은 한 칸이 한 단계 · 빨리 네 칸이면 네 단계', () => {
    expect(sweep([wheel(-100)])).toBe(-1);
    expect(sweep(times(4, wheel(100)))).toBe(4);
  });
  it('한 사건에 두 칸이 뭉쳐 오면 두 단계', () => expect(sweep([wheel(200)])).toBe(2));
  it('줄 단위(파이어폭스 — 한 칸 3줄)도 한 칸이 한 단계', () => expect(sweep([wheel(3, { deltaMode: 1 })])).toBe(1));
  it('터치패드 작은 굴림은 모아 센다 — 8px 스무 번이면 한 단계', () => expect(sweep(times(20, wheel(-8)))).toBe(-1));
  it('세게 쓸어도 한 번 쓸기에 두 단계까지', () => {
    expect(sweep([wheel(10), ...times(30, wheel(70))])).toBe(2);
  });
  it('끊긴 뒤의 다음 쓸기는 새로 센다', () => {
    const c = wheelCounter();
    const once = () => times(30, wheel(20)).reduce((n, e) => n + c.turn(e), 0) + c.end();
    expect([once(), once()]).toEqual([2, 2]);
  });
  it('옆으로 미는 것은 배율을 안 바꾼다', () => expect(sweep(times(20, wheel(8, { deltaX: 12 })))).toBe(0));
  it('4px 하나만 오고 끊기면 마우스 한 칸(맥) · 더 작으면 손이 스친 것', () => {
    expect(sweep([wheel(4)])).toBe(1);
    expect(sweep([wheel(-2)])).toBe(0);
  });
  it('한 단계를 못 채우고 끝난 쓸기 — 30px 을 넘게 밀었으면 한 단계, 손만 스쳤으면 0', () => {
    expect(sweep(times(5, wheel(8)))).toBe(1);
    expect(sweep(times(5, wheel(-4)))).toBe(0);
  });
  it('방향을 되돌리면 모아 둔 것을 버린다', () => {
    expect(sweep([...times(11, wheel(8)), ...times(13, wheel(-8))])).toBe(-1);
  });
  it('터치패드 벌리기(ctrl+휠)는 작은 값으로도 확대되고 두 단계에서 멈추지 않는다', () => {
    expect(sweep(times(10, wheel(-6, { ctrlKey: true })))).toBe(-1);
    expect(sweep(times(30, wheel(-6, { ctrlKey: true })))).toBe(-3);
  });
});

describe('farthestLevel — 어디까지 축소하나', () => {
  const size = { w: 400, h: 600 };
  it('구 전체가 딱 들어오는 배율보다 한 단계 더', () => {
    expect(farthestLevel({ w: 400, h: 100 }, size, 7)).toBe(8);
    expect(farthestLevel({ w: 410, h: 100 }, size, 7)).toBe(9);
  });
  it('높이가 더 넘치면 높이로 잰다', () => expect(farthestLevel({ w: 100, h: 2400 }, size, 5)).toBe(8));
  it('많이 확대해 있을 때도 답이 같다', () => {
    expect(farthestLevel({ w: 800, h: 100 }, size, 7)).toBe(farthestLevel({ w: 3200, h: 400 }, size, 5));
  });
  it('지금보다 가깝게는 안 준다 · 카카오 끝(14)을 안 넘는다', () => {
    expect(farthestLevel({ w: 10, h: 10 }, size, 9)).toBe(9);
    expect(farthestLevel({ w: 4000, h: 100 }, size, 13)).toBe(14);
  });
});

describe('liftToShow — 판에 가린 누른 자리를 보일 만큼만', () => {
  it('보이면 0', () => expect(liftToShow(200, 317)).toBe(0));
  it('가렸으면 모자란 만큼만 — 가운데까지 끌지 않는다', () => expect(liftToShow(341, 317)).toBe(108));
  it('아주 낮은 칸이면 가운데까지', () => expect(liftToShow(150, 100)).toBe(100));
});

// ── 사건 배선 ─ 지도 객체만 가짜. 카카오가 안쪽 층에 거는 것과 같은 자리(`inner`)에 귀를 대고 무엇이 새어 들어가나 본다.
describe('attachMapHands — 사건', () => {
  type At = { x: number; y: number };
  const listeners = new Map<string, () => void>();
  const at = (x: number, y: number) => ({ x, y }) as unknown as kakao.maps.LatLng;
  let level: number;
  let el: HTMLDivElement;
  let inner: HTMLDivElement;
  let setLevel: ReturnType<typeof vi.fn>;
  let map: kakao.maps.Map;
  const heard = vi.fn();
  const onTap = vi.fn();

  beforeEach(() => {
    vi.useFakeTimers();
    heard.mockReset();
    onTap.mockReset();
    listeners.clear();
    level = 7;
    vi.stubGlobal('kakao', {
      maps: {
        Point: class {
          constructor(x: number, y: number) {
            Object.assign(this, { x, y });
          }
        },
        event: {
          addListener: (_m: unknown, t: string, f: () => void) => listeners.set(t, f),
          removeListener: (_m: unknown, t: string) => listeners.delete(t),
        },
      },
    });
    el = document.createElement('div');
    inner = document.createElement('div');
    el.append(inner);
    document.body.append(el);
    for (const t of ['mousemove', 'touchmove', 'wheel', 'dblclick']) inner.addEventListener(t, (e) => heard(e.type));
    // 진짜 카카오처럼: 움직임 있는 확대는 zoom_start 를 바로 쏘고, 도는 동안 온 것은 버린다(2027-01-02 진짜 지도 실측).
    let busy = false;
    setLevel = vi.fn((n: number, o: { animate: boolean }) => {
      if (busy) return;
      listeners.get('zoom_start')?.();
      if (!o.animate) {
        level = n;
        listeners.get('idle')?.();
        return;
      }
      busy = true;
      setTimeout(() => {
        busy = false;
        level = n;
        listeners.get('idle')?.();
      }, 300);
    });
    map = {
      getLevel: () => level,
      setLevel,
      setMaxLevel: vi.fn(),
      getNode: () => inner,
      getProjection: () => ({ coordsFromContainerPoint: (p: At) => p, containerPointFromCoords: (p: At) => p }),
    } as unknown as kakao.maps.Map;
  });
  afterEach(() => {
    el.remove();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  /** 손이 닿은 시각 — 흉내 시계로(jsdom 의 timeStamp 는 진짜 시계다). */
  const fire = (e: Event, when = performance.now()) => {
    Object.defineProperty(e, 'timeStamp', { value: when });
    inner.dispatchEvent(e);
  };
  const mouse = (type: string, x: number, buttons = 1, when?: number) =>
    fire(new MouseEvent(type, { bubbles: true, clientX: x, clientY: 0, buttons }), when);
  const touch = (type: string, ...xs: number[]) => {
    const e = new Event(type, { bubbles: true, cancelable: true });
    Object.assign(e, { touches: xs.map((x) => ({ clientX: x, clientY: 0 })) });
    fire(e);
    return e;
  };
  const roll = (deltaY: number, x = 0) => {
    const e = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY, clientX: x });
    inner.dispatchEvent(e);
    return e;
  };

  it('마우스: 8px 까지의 떨림은 카카오에 안 닿고, 넘으면 그때부터 되돌아와도 다 닿는다', () => {
    attachMapHands(map, el, onTap);
    mouse('mousedown', 100);
    mouse('mousemove', 106);
    expect(heard).not.toHaveBeenCalled();
    mouse('mousemove', 110);
    mouse('mousemove', 101);
    expect(heard).toHaveBeenCalledTimes(2);
  });
  it('기기가 바빠 사건이 늦게 처리돼도, 손이 움직인 시각이 짧으면 누르기', () => {
    attachMapHands(map, el, onTap);
    const t0 = performance.now();
    mouse('mousedown', 100, 1, t0);
    vi.advanceTimersByTime(900);
    mouse('mousemove', 106, 1, t0 + 80);
    expect(heard).not.toHaveBeenCalled();
  });
  it('손가락: 15px 떨림은 막고 · 0.5초 넘게 눌렀다 움직이면 안 막는다', () => {
    attachMapHands(map, el, onTap);
    touch('touchstart', 100);
    touch('touchmove', 115);
    expect(heard).not.toHaveBeenCalled();
    vi.advanceTimersByTime(600);
    touch('touchmove', 110);
    expect(heard).toHaveBeenCalledTimes(1);
  });
  it('두 손가락은 조금만 움직여도 그대로 카카오에 — 벌리기를 안 건드린다', () => {
    attachMapHands(map, el, onTap);
    touch('touchstart', 100);
    touch('touchstart', 100, 200);
    touch('touchmove', 99, 202);
    expect(heard).toHaveBeenCalledTimes(1);
  });

  it('한 번 누르면 잠깐 뒤 한 번만 알린다(0.3초를 안 넘긴다)', () => {
    const h = attachMapHands(map, el, onTap);
    h.tap(at(50, 60));
    expect(onTap).not.toHaveBeenCalled();
    vi.advanceTimersByTime(300);
    expect(onTap.mock.calls).toEqual([[at(50, 60)]]);
    vi.advanceTimersByTime(2000);
    expect(onTap).toHaveBeenCalledTimes(1);
  });
  it('같은 자리를 잇달아 두 번 누르면 그 자리로 한 단계 확대 — 누르기로 안 센다', () => {
    const h = attachMapHands(map, el, onTap);
    h.tap(at(50, 60));
    vi.advanceTimersByTime(DOUBLE_MS - 20);
    h.tap(at(60, 66));
    vi.advanceTimersByTime(2000);
    expect(onTap).not.toHaveBeenCalled();
    expect(setLevel.mock.calls).toEqual([[6, { animate: true, anchor: at(60, 66) }]]);
  });
  it.each([
    ['손가락', () => touch('touchstart', 52)],
    ['마우스', () => mouse('mousedown', 52)],
  ])('%s: 둘째 누르기가 제때 닿았으면 조금 늦게 떼도 확대다', (_name, press) => {
    const h = attachMapHands(map, el, onTap);
    h.tap(at(50, 0));
    vi.advanceTimersByTime(DOUBLE_MS - 20);
    press();
    vi.advanceTimersByTime(200);
    h.tap(at(52, 0));
    vi.advanceTimersByTime(2000);
    expect(onTap).not.toHaveBeenCalled();
    expect(setLevel).toHaveBeenCalledTimes(1);
  });
  it('둘째 손이 누르기가 아니었으면(끌기) 첫 누르기는 한 번 온다 · 먼 자리에 닿은 손은 안 기다린다', () => {
    const h = attachMapHands(map, el, onTap);
    h.tap(at(50, 0));
    touch('touchstart', 52);
    touch('touchmove', 150);
    vi.advanceTimersByTime(2000);
    expect(onTap.mock.calls).toEqual([[at(50, 0)]]);
    h.tap(at(50, 0));
    touch('touchstart', 150);
    vi.advanceTimersByTime(DOUBLE_MS);
    expect(onTap).toHaveBeenCalledTimes(2);
    expect(setLevel).not.toHaveBeenCalled();
  });
  it('톡톡톡 이어 누르면 누를 때마다 확대 — 끝에 남은 한 번이 상권 고르기가 되지 않는다', () => {
    const h = attachMapHands(map, el, onTap);
    for (let i = 0; i < 3; i++) {
      h.tap(at(50, 60));
      vi.advanceTimersByTime(150);
    }
    vi.advanceTimersByTime(2000);
    expect(onTap).not.toHaveBeenCalled();
    expect(level).toBe(5);
    h.tap(at(50, 60)); // 쉬었다 누르면 다시 한 번 누르기다.
    vi.advanceTimersByTime(DOUBLE_MS);
    expect(onTap).toHaveBeenCalledTimes(1);
  });
  it('먼 두 자리를 잇달아 누르면 확대가 아니라 나중 자리 한 번', () => {
    const h = attachMapHands(map, el, onTap);
    h.tap(at(50, 60));
    h.tap(at(150, 60));
    vi.advanceTimersByTime(2000);
    expect(setLevel).not.toHaveBeenCalled();
    expect(onTap.mock.calls).toEqual([[at(150, 60)]]);
  });
  it('카카오의 두 번 누르기 확대는 막는다(두 단계가 안 되게)', () => {
    attachMapHands(map, el, onTap);
    mouse('dblclick', 10);
    expect(heard).not.toHaveBeenCalled();
  });

  it.each(['dmap__off', 'dmap__zoom-btn'])('단추(%s) 위에서 눌렀다 떼면 그 단추를 누른다 — 상권 고르기는 안 한다 · 마우스를 올리면 표시', (name) => {
    const b = document.createElement('button');
    b.className = name;
    b.getBoundingClientRect = () => ({ left: 200, right: 260, top: -20, bottom: 24 }) as DOMRect;
    const pressed = vi.fn();
    b.addEventListener('click', pressed);
    el.append(b);
    const h = attachMapHands(map, el, onTap);
    // 확대가 도는 동안에는 카카오가 「눌렀다」(tap)를 안 알린다 — 그래도 누른 만큼 눌린다.
    for (let i = 0; i < 3; i++) {
      touch('touchstart', 230);
      touch('touchend');
    }
    expect(pressed).toHaveBeenCalledTimes(3);
    mouse('mousedown', 230);
    mouse('mouseup', 230, 0);
    h.tap(at(230, 0)); // 뒤따라온 카카오의 알림 — 또 누르지도, 상권을 고르지도 않는다.
    vi.advanceTimersByTime(2000);
    expect([pressed.mock.calls.length, onTap.mock.calls.length]).toEqual([4, 0]);
    // 단추에서 시작한 끌기 · 한 손가락이 단추 위인 벌리기는 누르기가 아니다.
    mouse('mousedown', 230);
    mouse('mousemove', 120);
    mouse('mouseup', 120, 0);
    touch('touchstart', 230);
    touch('touchstart', 230, 100);
    touch('touchend', 100);
    touch('touchend');
    expect(pressed).toHaveBeenCalledTimes(4);
    mouse('mousemove', 230, 0);
    expect([b.hasAttribute('data-over'), el.hasAttribute('data-over')]).toEqual([true, true]);
    mouse('mousemove', 100, 0);
    expect([b.hasAttribute('data-over'), el.hasAttribute('data-over')]).toEqual([false, false]);
  });

  it('표지와 확대·축소 단추가 겹친 자리는 확대·축소가 눌린다 — 표지가 문서에서 먼저여도(낮은 지도 칸 · 지도가 그쪽으로 뛰지 않게)', () => {
    const pressed: string[] = [];
    for (const name of ['dmap__off', 'dmap__zoom-btn']) {
      const b = document.createElement('button');
      b.className = name;
      const left = name === 'dmap__off' ? 200 : 240;
      b.getBoundingClientRect = () => ({ left, right: left + 50, top: -20, bottom: 24 }) as DOMRect;
      b.addEventListener('click', () => pressed.push(name));
      el.append(b);
    }
    attachMapHands(map, el, onTap);
    touch('touchstart', 245);
    touch('touchend');
    touch('touchstart', 210); // 겹치지 않은 곳은 표지 그대로
    touch('touchend');
    expect(pressed).toEqual(['dmap__zoom-btn', 'dmap__off']);
  });

  it('단추에서 손가락을 떼면 뒤따르는 흉내 마우스 누르기를 막는다(한 번이 두 번으로 안 세이게) · 지도에서 뗀 것은 안 막는다', () => {
    const b = document.createElement('button');
    b.className = 'dmap__zoom-btn';
    b.getBoundingClientRect = () => ({ left: 200, right: 260, top: -20, bottom: 24 }) as DOMRect;
    el.append(b);
    attachMapHands(map, el, onTap);
    touch('touchstart', 230);
    expect(touch('touchend').defaultPrevented).toBe(true);
    touch('touchstart', 100);
    expect(touch('touchend').defaultPrevented).toBe(false);
  });
  it.each(['dmap__off', 'dmap__zoom-btn'])('마우스 오른쪽·가운데 단추로는 %s 가 안 눌린다', (name) => {
    const b = document.createElement('button');
    b.className = name;
    b.getBoundingClientRect = () => ({ left: 200, right: 260, top: -20, bottom: 24 }) as DOMRect;
    const pressed = vi.fn();
    b.addEventListener('click', pressed);
    el.append(b);
    attachMapHands(map, el, onTap);
    const click = (button: number) => {
      for (const type of ['mousedown', 'mouseup']) fire(new MouseEvent(type, { bubbles: true, clientX: 230, clientY: 0, button }));
    };
    click(2);
    click(1);
    expect(pressed).not.toHaveBeenCalled();
    click(0); // 양성 대조
    expect(pressed).toHaveBeenCalledTimes(1);
  });

  it('휠: 확대가 도는 동안 커서가 움직여도 처음 기준 자리를 지킨다 · 다 끝난 뒤에는 새 자리', () => {
    attachMapHands(map, el, onTap);
    roll(-100, 70);
    roll(-100, 130);
    vi.advanceTimersByTime(3000);
    roll(-100, 130);
    vi.advanceTimersByTime(3000);
    expect(setLevel.mock.calls.map((c) => [c[0], (c[1] as { anchor: At }).anchor.x])).toEqual([[6, 70], [5, 70], [4, 130]]);
  });
  it('휠: 카카오·페이지로 안 새고, 움직이는 동안 온 칸도 안 버린다 — 네 칸이면 네 단계 · 커서 자리 기준', () => {
    attachMapHands(map, el, onTap);
    const e = roll(-100, 70);
    for (let i = 0; i < 3; i++) roll(-100, 70);
    expect(e.defaultPrevented).toBe(true);
    expect(heard).not.toHaveBeenCalled();
    vi.advanceTimersByTime(3000);
    expect(level).toBe(3);
    for (const c of setLevel.mock.calls) expect((c[1] as { anchor: At }).anchor.x).toBe(70);
  });
  it('확대·축소는 끝(1 · 가장 먼 배율)에서 멈춘다 · 먼 끝이 지금보다 가까워도 축소가 확대로 바뀌지 않는다', () => {
    const h = attachMapHands(map, el, onTap);
    h.setFarthest(8);
    expect(map.setMaxLevel).toHaveBeenCalledWith(8);
    h.zoomBy(5);
    vi.advanceTimersByTime(3000);
    expect(level).toBe(8);
    h.zoomBy(-20);
    vi.advanceTimersByTime(3000);
    expect(level).toBe(1);
    level = 10;
    h.zoomBy(1);
    vi.advanceTimersByTime(3000);
    expect(level).toBe(10);
  });
  it('떼면 아무것도 안 듣고, 기다리던 누르기도 안 온다', () => {
    const h = attachMapHands(map, el, onTap);
    h.tap(at(1, 1));
    h.detach();
    vi.advanceTimersByTime(2000);
    roll(-100);
    expect(onTap).not.toHaveBeenCalled();
    expect(setLevel).not.toHaveBeenCalled();
    expect(heard).toHaveBeenCalledWith('wheel');
    expect(listeners.size).toBe(0);
  });
});
