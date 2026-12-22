// 구 입구 주소(`/?sgg=<5자리>` · bld 없음)의 첫 HTML — 레포 루트 middleware.ts(Routing Middleware)가 여기로 보낸다(결정 0043).
// `/api/hub?sgg=…` 직접 호출도 같게 동작한다. 본체는 src/lib/hubHandler.ts(시험은 그쪽).
// 되돌리기 = middleware.ts 의 `?? hubRewriteTarget(…)` 를 지운다(이 파일은 남아도 안 불린다).
import type { HomeMemo } from '../src/lib/buildingHandler.js';
import { handleHub } from '../src/lib/hubHandler.js';

// 첫 화면 HTML 의 60초 기억 — 함수 인스턴스마다 하나(넣고 꺼내는 조건은 buildingHandler.ts 의 fetchHome).
const homeMemo: HomeMemo = { saved: null };

export default {
  fetch: (request: Request) => handleHub(request, { fetch: globalThis.fetch, env: process.env, homeMemo }),
};
