import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { buildingRewriteTarget, hubRewriteTarget } from './buildingRoute';

const BLD = '1168010600109420015_10241100257870';
const HERE = dirname(fileURLToPath(import.meta.url));

describe('buildingRewriteTarget — middleware 판정(결정 0037)', () => {
  it('bld 가 건물 번호 꼴이면 /api/building 으로 · sgg·bld 를 넘긴다', () => {
    expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=${BLD}`)).toBe(
      `https://xn--o39a90bi5t73ggug.com/api/building?sgg=11680&bld=${BLD}`,
    );
    // sgg 가 없어도 bld 앞 5자리로 채운다
    expect(buildingRewriteTarget(`https://x.vercel.app/?bld=${BLD}`)).toBe(`https://x.vercel.app/api/building?sgg=11680&bld=${BLD}`);
  });

  it('sgg·bld 두 값만 다시 조립한다 — 낯선 인자는 사라지고 순서는 sgg 먼저', () => {
    expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?x=123&bld=${BLD}&utm_source=a&sgg=11680`)).toBe(
      `https://xn--o39a90bi5t73ggug.com/api/building?sgg=11680&bld=${BLD}`,
    );
    // 같은 bld 를 두 번 적어도 첫 값 하나만
    expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?bld=${BLD}&bld=${BLD}9`)).toBe(
      `https://xn--o39a90bi5t73ggug.com/api/building?sgg=11680&bld=${BLD}`,
    );
  });

  it('받은 sgg 는 버리고 bld 앞 5자리로 — 어떤 sgg 든 넘기는 주소(캐시 칸)는 하나', () => {
    const want = `https://xn--o39a90bi5t73ggug.com/api/building?sgg=11680&bld=${BLD}`;
    for (const sgg of ['11680', '30110', '00000', 'abc', '', '116800', '11680&sgg=30110']) {
      expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?sgg=${sgg}&bld=${BLD}`), sgg).toBe(want);
    }
    // 대전 건물도 그 건물의 앞 5자리
    const dj = '3017011200100120003_10011100012345';
    expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=${dj}`)).toBe(
      `https://xn--o39a90bi5t73ggug.com/api/building?sgg=30170&bld=${dj}`,
    );
  });

  it('bld 가 없으면 null', () => {
    expect(buildingRewriteTarget('https://xn--o39a90bi5t73ggug.com/')).toBeNull();
    expect(buildingRewriteTarget('https://xn--o39a90bi5t73ggug.com/?sgg=11680')).toBeNull();
  });

  it('bld 꼴이 틀리면 null', () => {
    for (const bad of ['1168010600109420015', 'abc', `${BLD}x`, '', `${'1'.repeat(19)}_${'1'.repeat(33)}`]) {
      expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?bld=${encodeURIComponent(bad)}`), bad).toBeNull();
    }
  });

  it('다른 경로는 bld 가 있어도 null(정적 파일·함수 주소를 안 건드린다)', () => {
    for (const p of ['/index.html', '/districts.geojson', '/api/building', '/assets/index-x.js']) {
      expect(buildingRewriteTarget(`https://xn--o39a90bi5t73ggug.com${p}?bld=${BLD}`), p).toBeNull();
    }
  });

  it('건물 번호 꼴은 화면 urlState.ts 의 BLD_RE 와 같은 글자다(buildingHead.ts 대조)', () => {
    const re = (file: string) => readFileSync(resolve(HERE, file), 'utf-8').match(/const BLD_RE = (\/.*\/);/)?.[1];
    expect(re('urlState.ts')).toBeDefined();
    expect(re('buildingHead.ts')).toBe(re('urlState.ts'));
  });

  it('middleware.ts 는 matcher "/" · 이 판정을 .js 확장자로 부른다', () => {
    const src = readFileSync(resolve(HERE, '../../middleware.ts'), 'utf-8');
    expect(src).toContain("matcher: '/'");
    expect(src).toContain("from './src/lib/buildingRoute.js'");
    // 건물 갈래가 먼저 · 허브는 그다음(결정 0043) — bld 있는 주소가 허브로 새지 않는다.
    expect(src).toContain('buildingRewriteTarget(request.url) ?? hubRewriteTarget(request.url)');
  });
});

/** middleware 본체와 같은 차례(건물 먼저 → 허브). */
function route(u: string): string | null {
  return buildingRewriteTarget(u) ?? hubRewriteTarget(u);
}

describe('hubRewriteTarget — 구 입구 허브 갈래(결정 0043)', () => {
  it('/ 이고 bld 가 없고 sgg 가 5자리면 /api/hub?sgg= 로', () => {
    expect(hubRewriteTarget('https://xn--o39a90bi5t73ggug.com/?sgg=11680')).toBe('https://xn--o39a90bi5t73ggug.com/api/hub?sgg=11680');
    expect(route('https://xn--o39a90bi5t73ggug.com/?sgg=30140')).toBe('https://xn--o39a90bi5t73ggug.com/api/hub?sgg=30140');
  });

  it('sgg 하나만 다시 조립한다 — 낯선 인자는 사라진다(같은 허브 주소)', () => {
    const want = 'https://xn--o39a90bi5t73ggug.com/api/hub?sgg=11680';
    for (const q of ['?sgg=11680&x=1', '?utm_source=a&sgg=11680', '?sgg=11680&sgg=30140', '?sgg=11680&role=investor']) {
      expect(route(`https://xn--o39a90bi5t73ggug.com/${q}`), q).toBe(want);
    }
  });

  it('sgg 꼴이 틀리거나 없으면 null(손대지 않음)', () => {
    for (const q of ['', '?sgg=1168', '?sgg=116800', '?sgg=abcde', '?sgg=', '?sgg=11680%20', '?x=11680']) {
      expect(route(`https://xn--o39a90bi5t73ggug.com/${q}`), q).toBeNull();
    }
  });

  it('bld 인자가 있으면 허브가 아니다 — 꼴이 맞으면 건물 갈래 · 틀리면 손대지 않음', () => {
    expect(hubRewriteTarget(`https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=${BLD}`)).toBeNull();
    expect(route(`https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=${BLD}`)).toBe(
      `https://xn--o39a90bi5t73ggug.com/api/building?sgg=11680&bld=${BLD}`,
    );
    for (const bad of ['abc', '', BLD.slice(0, 19)]) {
      const u = `https://xn--o39a90bi5t73ggug.com/?sgg=11680&bld=${encodeURIComponent(bad)}`;
      expect(hubRewriteTarget(u), bad).toBeNull();
      expect(route(u), bad).toBeNull();
    }
  });

  it('다른 경로는 sgg 가 있어도 null', () => {
    for (const p of ['/index.html', '/hub/11680.json', '/api/hub', '/sitemap.xml']) {
      expect(route(`https://xn--o39a90bi5t73ggug.com${p}?sgg=11680`), p).toBeNull();
    }
  });
});
