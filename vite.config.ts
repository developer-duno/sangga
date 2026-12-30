import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { stampDeploymentId } from './src/lib/buildingHead.ts'
import { homeHubsFromFiles, renderHomeHubLinks } from './src/lib/hubHead.ts'

// 허브 재료 폴더 — `scripts/build_sitemap.py` 가 굽고 커밋한다(결정 0043).
// ⚠️ `new URL(상대, import.meta.url)` 은 vitest jsdom 에서 http://localhost 로 풀린다(hubHead.test.ts 실측) → 경로로 계산.
const HUB_DIR = join(dirname(fileURLToPath(import.meta.url)), 'public', 'hub')

/**
 * 첫 화면(`/`) 첫 HTML 의 빈 `nav.seo-links` 에 구 허브 링크를 채운다(그집얼마 세션 549 · JS 를 안 돌리는 봇이 첫 화면 → 허브 → 건물로
 * 가는 길). 목록은 매번 `public/hub/*.json` 에서 읽으므로 허브가 늘고 줄면 링크도 따라간다(손으로 적지 않는다 — 소스
 * `index.html` 의 nav 는 비어 있어야 한다: `tests/test_seo_head.py`). 건물·허브 장은 서버 조각이 이 nav 를 통째로 바꾼다.
 */
export function homeHubLinksPlugin(dir: string = HUB_DIR): Plugin {
  return {
    name: 'home-hub-links',
    transformIndexHtml(html) {
      const hubs = homeHubsFromFiles(readdirSync(dir), (name) => readFileSync(join(dir, name), 'utf-8'))
      return renderHomeHubLinks(html, hubs)
    },
  }
}

/** 첫 화면 HTML 에 배포 번호 한 줄(결정 0047 보완) — Vercel 빌드에서만 변수가 있고, 없으면(로컬·CI) HTML 은 그대로다. */
function deploymentIdPlugin(): Plugin {
  return {
    name: 'deployment-id',
    transformIndexHtml: (html) => stampDeploymentId(html, process.env.VERCEL_DEPLOYMENT_ID),
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), homeHubLinksPlugin(), deploymentIdPlugin()],
  // 프론트 테스트. 예전에는 러너 자체가 없어서 화면 로직 버그가 CI를 그대로 통과했다
  // (지하만 있는 건물의 층 표기가 "지하 5층 ~ -1층"으로 나온 것 등, 2026-08-08 적대검증).
  test: {
    // 컴포넌트 렌더링 테스트에 DOM이 필요하다.
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
    // ⚠️ 지도 키는 테스트에서 **항상 비운다.** vitest도 vite라 `.env.local`을 읽는데,
    //    그 파일은 개발자 PC에만 있고 CI에는 없다 — 비워 두지 않으면 내 PC에서만
    //    카카오 스크립트를 실제로 내려받으려 들어 결과가 환경마다 달라진다.
    //    키가 있는 상태가 필요한 테스트는 vi.stubEnv로 그 테스트 안에서만 켠다.
    env: { VITE_KAKAO_JS_KEY: '' },
    // ⚠️ 전체 실행 부하 때 긴 흐름 시험이 5초를 넘긴다(App.wide 후속 커서 6.2초 · hubHead — 혼자 돌리면 5초 안 · 2026-11-01) → 15초. 진짜 매달림은 15초에 잡힌다.
    testTimeout: 15_000,
  },
})
