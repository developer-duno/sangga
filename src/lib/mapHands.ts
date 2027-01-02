/**
 * 지도 위의 손 — 누르기·두 번 누르기·휠을 손님이 뜻한 대로 카카오 지도에 전한다(👤 2027-01-02 「지도가 … 잘 클릭 안 되고 막 움직이고」).
 *
 * 카카오가 잘하는 것(끌기 · 두 손가락 벌리기 · 누르기 판정)은 그대로 둔다. 여기서 하는 일은 넷뿐이다:
 *  ① **떨림 막기** — 손가락·마우스가 조금 흔들린 것은 카카오에 아예 안 알린다. 그러면 지도가 안 밀리고 카카오가 스스로 「누르기」로 센다
 *     (우리가 누르기를 따로 만들지 않으니 두 번 세어질 일이 없다).
 *  ② **두 번 누르기 = 확대** — 첫 누르기를 잠깐 쥐었다가, 곧 또 누르면 상권 고르기 대신 그 자리를 확대한다.
 *  ③ **휠·터치패드** — 카카오는 확대 움직임이 도는 동안 온 확대를 **버리고**, 터치패드의 작은 굴림도 한 번에 한 단계로 센다 → 우리가 모아 센다.
 *  ④ **지도 위에 뜬 단추** — 가장자리 표지(`.dmap__off`)와 확대·축소(`.dmap__zoom-btn`)는 손을 통과시키고(styles.css `pointer-events: none`),
 *     단추 위에서 눌렀다 떼면 그 단추를 눌러 준다. 안 그러면 단추 위에 놓인 손가락 하나 때문에 벌리기·끌기가 통째로 안 먹는다.
 *
 * 지도 객체와 칸 요소만 받는다 — 진짜 카카오 지도 위에 이 파일만 얹어 잴 수 있게.
 */

/** 이 시간(ms) 안에 뗀 흔들림만 누르기로 봐준다 — 더 오래 누르고 있으면 천천히 끄는 것이다. */
const PRESS_MS = 500;
/** 봐주는 흔들림(px) — 손가락은 끝이 넓어 더 흔들린다. 카카오 스스로는 손가락 약 10 · 마우스 약 4 를 봐준다(실측). */
const TOUCH_SLOP = 16;
const MOUSE_SLOP = 8;
/** 두 번 누르기를 기다리는 시간(ms) — 한 번 누르기의 반응이 이만큼 늦다(0.3초를 넘기지 않는다). */
export const DOUBLE_MS = 280;
/** 두 번 누르기로 칠 두 자리의 거리(px). */
const DOUBLE_SLOP = 30;
/** 굴림이 이만큼(ms) 끊기면 한 번의 쓸기가 끝난 것이다. */
const WHEEL_GAP_MS = 200;
/** 터치패드 굴림 몇 px 이 한 단계인가 · 한 번 쓸기(뒤따르는 미끄러짐까지)에 바꾸는 가장 많은 단계. */
const PAD_STEP_PX = 100;
const PAD_MAX_STEPS = 2;
/** 한 단계를 못 채우고 끝난 쓸기도 이만큼은 밀었으면 한 단계로 친다 — 쓸었는데 아무 일도 없으면 고장으로 보인다. */
const PAD_MIN_PX = 30;
/** 터치패드 두 손가락 벌리기(브라우저가 ctrl+휠로 준다)는 값이 작다 — 두 배로 벌리면 약 70px. */
const PINCH_STEP_PX = 60;
/** 카카오 일반 지도의 배율 범위(작을수록 확대). */
export const NEAREST_LEVEL = 1;
export const KAKAO_FARTHEST = 14;

/** 눌렀다 뗄 때까지의 흔들림인가 — 참이면 누르기로 봐준다. */
export function isJitter(dx: number, dy: number, ms: number, touch: boolean): boolean {
  return ms <= PRESS_MS && Math.hypot(dx, dy) <= (touch ? TOUCH_SLOP : MOUSE_SLOP);
}

type WheelLike = Pick<WheelEvent, 'deltaX' | 'deltaY' | 'deltaMode' | 'ctrlKey'>;

/**
 * 휠 사건들 → 배율을 몇 단계 바꾸나(양수 = 멀리). `turn` 은 사건 하나, `end` 는 굴림이 끊겼을 때 부른다.
 * ⓘ 마우스 휠과 터치패드는 브라우저가 안 알려 준다 — 쓸기의 **첫 값**으로 가른다: 마우스는 첫 칸부터 크게(보통 100) 오고 터치패드는 작게 시작한다.
 * ⓘ 4px 이상 하나만 오고 끊기면 마우스 한 칸으로 친다(맥의 마우스 휠은 천천히 굴리면 한 칸이 4px 남짓이다). 더 작으면 터치패드에 손이 스친 것.
 */
export function wheelCounter() {
  let mouse = false;
  let events = 0;
  let steps = 0;
  let sum = 0;
  let last = 0;
  return {
    turn(e: WheelLike): number {
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return 0; // 옆으로 미는 것은 배율과 상관없다.
      const dy = e.deltaMode === 0 ? e.deltaY : e.deltaMode === 1 ? e.deltaY * 33 : Math.sign(e.deltaY) * 100;
      if (dy === 0) return 0;
      if (events === 0) mouse = Math.abs(dy) >= 50;
      if (events > 0 && Math.sign(dy) !== Math.sign(last)) {
        // 방향을 되돌렸다 — 모은 것을 버리고 그쪽으로 새로 센다.
        sum = 0;
        steps = 0;
      }
      events += 1;
      last = dy;
      if (mouse) {
        const n = Math.sign(dy) * Math.max(1, Math.round(Math.abs(dy) / 100));
        steps += n;
        return n;
      }
      sum += dy;
      let n = Math.trunc(sum / (e.ctrlKey ? PINCH_STEP_PX : PAD_STEP_PX));
      sum -= n * (e.ctrlKey ? PINCH_STEP_PX : PAD_STEP_PX);
      if (!e.ctrlKey) n = Math.sign(n) * Math.min(Math.abs(n), PAD_MAX_STEPS - Math.abs(steps));
      steps += n;
      return n;
    },
    end(): number {
      const enough = events === 1 ? Math.abs(last) >= 4 : Math.abs(sum) >= PAD_MIN_PX;
      const rest = steps === 0 && enough ? Math.sign(last) : 0;
      events = 0;
      steps = 0;
      sum = 0;
      return rest;
    },
  };
}

/**
 * 얼마나 멀리까지 축소하게 둘까 — 구 상권 전체가 칸에 들어오는 배율보다 한 단계 더.
 * `span` = 지금 배율(`level`)에서 구 전체 상자가 화면에서 차지하는 px. 배율 한 단계 = 두 배.
 * ⛔ 지금 배율보다 가깝게는 안 준다 — 칸이 커진 것만으로 손님 화면이 저절로 확대되면 안 된다.
 */
export function farthestLevel(
  span: { w: number; h: number },
  size: { w: number; h: number },
  level: number,
): number {
  const fit = level + Math.ceil(Math.log2(Math.max(span.w / size.w, span.h / size.h)));
  return Math.min(KAKAO_FARTHEST, Math.max(level, fit + 1));
}

/** 누른 자리 아래로 이만큼은 보이게 한다 — 카카오 로고·축척과 아래 줄 표지 높이. */
const CLEAR_BELOW_PX = 84;

/** 판이 올라와 누른 자리가 가렸으면 그림을 얼마나 올리나(px) — 보일 만큼만. 이미 보이면 0. */
export function liftToShow(y: number, height: number): number {
  // 칸이 아주 낮으면(가로로 눕힌 휴대폰) 가운데까지만.
  return Math.max(0, Math.ceil(y - Math.max(height - CLEAR_BELOW_PX, height / 2)));
}

export type MapHands = {
  /** 카카오가 「눌렀다」고 알렸다. */
  tap: (at: kakao.maps.LatLng) => void;
  /** 배율을 n 단계(양수 = 멀리) — 기준 자리를 안 주면 가운데. */
  zoomBy: (n: number, anchor?: kakao.maps.LatLng) => void;
  setFarthest: (level: number) => void;
  detach: () => void;
};

export function attachMapHands(
  map: kakao.maps.Map,
  el: HTMLElement,
  onTap: (at: kakao.maps.LatLng) => void,
): MapHands {
  /* ── 배율 ── 카카오는 움직이는 동안 온 setLevel 을 버린다 → 목표만 고쳐 두고 멈추면(idle) 마저 간다. */
  let moving = false;
  let goal: { level: number; anchor?: kakao.maps.LatLng } | null = null;
  let farthest = KAKAO_FARTHEST;
  const go = () => {
    if (!goal) return;
    const from = map.getLevel();
    if (goal.level !== from) map.setLevel(goal.level, { animate: Math.abs(goal.level - from) <= 2, anchor: goal.anchor });
    if (!moving) goal = null;
  };
  const zoomBy = (n: number, anchor?: kakao.maps.LatLng) => {
    const now = map.getLevel();
    // `farthest` 가 지금보다 가까울 수 있다(구를 막 바꿔 아직 못 쟀을 때) — 축소를 눌렀는데 확대되면 안 된다.
    const level = Math.min(Math.max(farthest, now), Math.max(NEAREST_LEVEL, (goal?.level ?? now) + n));
    // 움직이는 동안은 처음 기준 자리를 지킨다 — 그때 화면에서 잰 자리는 아직 가는 중이다.
    goal = { level, anchor: goal ? goal.anchor : anchor };
    if (!moving) go();
  };
  const onZoomStart = () => {
    moving = true;
  };
  const onIdle = () => {
    moving = false;
    go();
  };
  kakao.maps.event.addListener(map, 'zoom_start', onZoomStart);
  kakao.maps.event.addListener(map, 'idle', onIdle);

  const latLngAt = (e: { clientX: number; clientY: number }) => {
    const r = map.getNode().getBoundingClientRect();
    return map.getProjection().coordsFromContainerPoint(new kakao.maps.Point(e.clientX - r.left, e.clientY - r.top));
  };

  /* ── 지도 위에 뜬 단추 ── */
  const buttonAt = (x: number, y: number) =>
    ['.dmap__zoom-btn', '.dmap__off'].flatMap((s) => [...el.querySelectorAll<HTMLElement>(s)]).find((b) => {
      const r = b.getBoundingClientRect();
      return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
    }) ?? null;
  let lit: HTMLElement | null = null;
  const light = (b: HTMLElement | null) => {
    if (b === lit) return;
    lit?.removeAttribute('data-over');
    b?.setAttribute('data-over', '');
    el.toggleAttribute('data-over', b !== null);
    lit = b;
  };

  /* ── 누르기 ── */
  let wait: { timer: ReturnType<typeof setTimeout>; x: number; y: number; at: kakao.maps.LatLng | null } | null = null;
  const pickLater = (ms: number) =>
    setTimeout(() => {
      const at = wait?.at;
      wait = null;
      if (at) onTap(at);
    }, ms);
  const tap = (at: kakao.maps.LatLng) => {
    const r = map.getNode().getBoundingClientRect();
    const p = map.getProjection().containerPointFromCoords(at);
    if (buttonAt(r.left + p.x, r.top + p.y)) return; // 단추는 손을 뗄 때 이미 눌렀다(`release`).
    const again = wait !== null && Math.hypot(p.x - wait.x, p.y - wait.y) <= DOUBLE_SLOP;
    if (wait) clearTimeout(wait.timer); // 먼 자리를 잇달아 눌렀으면 나중 것만 남는다.
    if (again) zoomBy(-1, at);
    // 확대한 뒤에도 잠깐 쥔다(고를 자리 없이) — 톡톡톡 이어 누르면 계속 확대되고, 끝에 남은 한 번이 상권 고르기가 되지 않는다.
    wait = { x: p.x, y: p.y, at: again ? null : at, timer: pickLater(DOUBLE_MS) };
  };
  /** 같은 자리에 또 손이 닿았다 — 둘째 누르기가 끝날 때까지 첫 누르기를 더 쥔다(안 그러면 조금 길게 누른 둘째 톡이 늦은 것이 된다). */
  const holdTap = (x: number, y: number) => {
    const r = map.getNode().getBoundingClientRect();
    if (!wait || Math.hypot(x - r.left - wait.x, y - r.top - wait.y) > DOUBLE_SLOP) return;
    clearTimeout(wait.timer);
    wait.timer = pickLater(PRESS_MS);
  };

  /* ── 떨림 막기 ── 시각은 손이 닿은 때(`timeStamp`)로 잰다 — 우리가 처리한 때로 재면 느린 기기에서 짧은 누르기도 끌기가 된다. */
  let press: { x: number; y: number; t: number } | null = null;
  const hold = (e: Event, x: number, y: number, touch: boolean) => {
    if (!press) return;
    if (isJitter(x - press.x, y - press.y, e.timeStamp - press.t, touch)) e.stopPropagation();
    else press = null;
  };
  /**
   * 눌렀다 그 자리에서 뗐고 거기가 뜬 단추면 눌러 준다.
   * ⛔ 카카오의 「눌렀다」(`tap`)를 기다리지 않는다 — 카카오는 확대가 도는 동안 누르기를 안 알려, 「+」를 빨리 세 번 눌러도 한 단계만 간다(실측).
   */
  const release = (e: Event) => {
    const button = press && buttonAt(press.x, press.y);
    press = null;
    if (!button) return;
    e.preventDefault(); // 손가락을 뗀 뒤 브라우저가 흉내 내는 마우스 누르기까지 오면 두 번 눌린다.
    button.click();
  };
  const onTouchStart = (e: TouchEvent) => {
    const t = e.touches[0];
    press = e.touches.length === 1 ? { x: t.clientX, y: t.clientY, t: e.timeStamp } : null;
    holdTap(t.clientX, t.clientY);
  };
  const onTouchMove = (e: TouchEvent) => hold(e, e.touches[0].clientX, e.touches[0].clientY, true);
  const onMouseDown = (e: MouseEvent) => {
    press = e.button === 0 ? { x: e.clientX, y: e.clientY, t: e.timeStamp } : null;
    holdTap(e.clientX, e.clientY);
  };
  const onMouseMove = (e: MouseEvent) => {
    if (e.buttons === 0) {
      press = null;
      light(buttonAt(e.clientX, e.clientY));
    } else hold(e, e.clientX, e.clientY, false);
  };
  const onMouseLeave = () => light(null);
  // 카카오의 두 번 누르기 확대는 끈다 — 위 `tap` 이 휴대폰·PC 를 같게 한다.
  const onDblClick = (e: Event) => e.stopPropagation();

  /* ── 휠 ── */
  const counter = wheelCounter();
  let quiet: ReturnType<typeof setTimeout> | null = null;
  const onWheel = (e: WheelEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const at = latLngAt(e);
    const n = counter.turn(e);
    if (n !== 0) zoomBy(n, at);
    if (quiet) clearTimeout(quiet);
    quiet = setTimeout(() => {
      const rest = counter.end();
      if (rest !== 0) zoomBy(rest, at);
    }, WHEEL_GAP_MS);
  };

  const off = new AbortController();
  // ⛔ 전부 `capture` — 카카오가 지도 칸 안쪽에 건 것보다 먼저 받아야 막을 수 있다.
  const on = { capture: true, signal: off.signal };
  el.addEventListener('touchstart', onTouchStart, { ...on, passive: true });
  el.addEventListener('touchmove', onTouchMove, { ...on, passive: true });
  el.addEventListener('touchend', release, { ...on, passive: false });
  el.addEventListener('mouseup', release, on);
  el.addEventListener('mousedown', onMouseDown, on);
  el.addEventListener('mousemove', onMouseMove, on);
  el.addEventListener('mouseleave', onMouseLeave, { signal: off.signal });
  el.addEventListener('dblclick', onDblClick, on);
  el.addEventListener('wheel', onWheel, { ...on, passive: false });

  return {
    tap,
    zoomBy,
    setFarthest: (level) => {
      farthest = level;
      map.setMaxLevel(level);
    },
    detach: () => {
      off.abort();
      kakao.maps.event.removeListener(map, 'zoom_start', onZoomStart);
      kakao.maps.event.removeListener(map, 'idle', onIdle);
      if (wait) clearTimeout(wait.timer);
      if (quiet) clearTimeout(quiet);
      light(null);
    },
  };
}
