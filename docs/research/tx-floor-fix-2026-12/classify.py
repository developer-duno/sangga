"""애매한 거래 목록(ambiguous.tsv)을 만든 가름 — 결정 0050 의 설계 때 쓴 셈에서 이 목록에 필요한 부분만 남겼다.

쓰는 법: python classify.py tx.txt ledger.txt ambiguous.tsv   (앞 둘 = 1-tx.sql · 2-ledger.sql 의 출력 · DB 접속 0)
⛔ 바른 층의 정본은 요약표 mv_tx_floor_fix(supabase/schema.sql)다. 이 파일은 2026-12-31 의 목록을 되짚는 기록이고,
화면이나 적재는 이것을 부르지 않는다.
"""
import collections
import io
import re
import sys

C = collections.Counter
DD = collections.defaultdict
COLS = ['tx_id', 'pnu', 'sgg', 'tx_type', 'f', 'a', 'ym', 'dd', 'main_use', 'is_share', 'up', 'by', 'bf_top', 'gf_top', 'u_top',
        'n_bld', 'n_unit', 'n_lead', 'lead_null', 'lead_floors', 'n_k', 'k_floors', 'k_blds', 'k_bld', 'n_same', 'same_floors']
INT = {'f', 'dd', 'by', 'bf_top', 'gf_top', 'u_top', 'n_bld', 'n_unit', 'n_lead', 'lead_null', 'n_k', 'k_blds', 'n_same'}
rows = []
for l in io.open(sys.argv[1], encoding='utf-8', errors='replace'):
    if not l.startswith('T|'):
        continue
    p = l.rstrip('\n').split('|')[1:]
    assert len(p) == len(COLS), (len(p), l[:200])
    r = dict(zip(COLS, p))
    for k in INT:
        r[k] = int(r[k]) if r[k] != '' else None
    r['a'] = float(r['a']) if r['a'] else None
    rows.append(r)


def fl(s):
    return [] if not s else [None if x == 'N' else int(x) for x in s.split(',')]

def judge(r):
    """돌려줌: (갈래 이름, 바른 층 또는 None). 대상 = 집합 · 층 > 0 · 땅 있음."""
    tops = [x for x in (r['bf_top'], r['gf_top'], r['u_top']) if x is not None]
    if not tops: return ('최고층 모름', None)
    top = max(tops); f = r['f']
    kf, lf, sf = fl(r['k_floors']), fl(r['lead_floors']), fl(r['same_floors'])
    k1 = len(kf) == 1 and kf[0] is not None                       # 앞자리·면적 둘 다 맞는 호가 전부 한 층
    na = k1 and (r['lead_null'] or 0) == 0 and len(lf) == 1      # 나: 그 앞자리 호 전부가 한 층
    ga = k1 and len(sf) == 1 and sf[0] is not None                # 가: 그 면적 호 전부가 한 층(+앞자리 맞는 호 있음)
    ga0 = (r['n_same'] or 0) > 0 and len(sf) == 1 and sf[0] is not None   # 면적만으로 한 층(앞자리 무관)
    if f <= top:
        if k1 and kf[0] != f: return ('안쪽·갈림', kf[0])
        if k1: return ('안쪽·같음', None)
        return ('안쪽·그 밖', None)
    if na or ga:
        L = kf[0]
        if L == f: return ('위·같은 층(대장 최고층이 낮게 적힘)', None)
        return ('분명·' + ('가나' if na and ga else '나' if na else '가'), L)
    if k1: return ('위·느슨(짝 호는 한 층 · 앞자리도 면적도 다른 층에 또 있음)', kf[0])
    if len(kf) > 1: return ('위·두 층 걸림', None)
    if ga0: return ('위·면적만 한 층(앞자리 맞는 호 없음)', sf[0])
    return ('위·짝 없음', None)


G, U = {}, DD(list)
for l in io.open(sys.argv[2], encoding='utf-8', errors='replace'):
    p = l.rstrip('\n').split('|')
    if p[0] == 'G':
        G[p[1]] = dict(nm=p[6], dong=p[7])
    elif p[0] == 'U':
        U[p[1][:19]].append((p[1], int(p[2]) if p[2] else None, p[3], p[4]))


def lead(h):
    h = re.sub(r'\s+', '', h or ''); h = re.sub(r'호$', '', h)
    m = re.search(r'(\d{1,3})\d{2}$', h)
    return int(m.group(1)) if m else None
def nm_of(pnu, bld=None):
    c = C()
    for b, g in G.items():
        if b[:19] == pnu and (bld is None or b == bld):
            if g['nm']: c[g['nm']] += 1
    return c.most_common(1)[0][0] if c else ''

for r in rows:
    if r['tx_type'] != '집합' or r['f'] is None or r['f'] < 0: r['cls'], r['L'] = ('대상 아님', None)
    else: r['cls'], r['L'] = judge(r)
def near_floors(r):
    us = [u for u in U[r['pnu']] if lead(u[2]) == r['f'] and u[3] and r['a'] is not None and abs(float(u[3]) - r['a']) < 0.0101]
    return sorted({u[1] for u in us if u[1] is not None})
for r in rows:
    c = r['cls']
    if c.startswith('분명') or c.startswith('위·느슨'):
        nf = near_floors(r)
        if len(nf) > 1:
            r['cls'], r['L'], r['k_floors'] = '위·두 층 걸림', None, ','.join(map(str, nf)); continue
    if c == '분명·가' and r['f'] >= 10 and r['f'] // 10 == r['L'] and r['L'] >= 1:
        r['cls'] = '위·지하에도 같은 번호(면적으로만 가려짐)'
for r in rows:
    if r['cls'].startswith('분명') and not (r['f'] >= 10 and r['f'] // 10 == r['L'] and r['L'] >= 1):
        r['cls'] = '위·대장으로는 한 층인데 꼴이 다름(끝 한 자리 뗌 아님)'

amb = [r for r in rows if (r['cls'].startswith('위·') and not r['cls'].startswith('위·같은')) or r['cls'] == '안쪽·갈림']
WHAT = {
 '위·두 층 걸림': '그 호가 지상인지 지하인지(같은 번호·같은 면적 호가 두 층에 있음) — 건물 안내판이나 매물 글의 층',
 '위·지하에도 같은 번호': '앞 숫자가 같은 호가 지하와 지상에 다 있고 면적이 같은 호는 지상 한 층뿐 — 그 호가 지상인지 지하인지',
 '위·느슨': '번호와 면적이 다 맞는 호는 한 층뿐이나 같은 번호 호·같은 면적 호가 다른 층에도 있음 — 그 호의 실제 층',
 '위·면적만': '면적이 같은 호는 한 층뿐이나 호 번호가 거래 층 숫자와 이어지지 않음 — 거래된 호가 그 호가 맞는지',
 '위·짝 없음': '대장에 짝이 되는 호가 없음 — 건물 층수와 그 면적 호가 있는지',
 '위·대장으로는': '대장으로는 한 층으로 정해지나 80→8 꼴이 아님(동 번호가 붙었거나 한 층 어긋나거나 지하) — 현장 층 표기',
 '안쪽·갈림': '거래 층이 건물에 실제로 있는 층인데 대장의 같은 번호·같은 면적 호는 다른 층 — 어느 쪽이 맞는지',
}
grp = DD(list)
for r in amb:
    key = next(k for k in WHAT if r['cls'].startswith(k))
    kf = r['k_floors'] or r['same_floors'] or ''
    grp[(r['pnu'], key, r['f'], kf if r['L'] is None else str(r['L']))].append(r)
lines = []
for (pnu, key, f, other), rs in grp.items():
    r0 = rs[0]
    cand = [u for u in U[pnu] if lead(u[2]) == f and u[3] and abs(float(u[3]) - (r0['a'] or -1)) < 0.005] or \
           [u for u in U[pnu] if u[3] and abs(float(u[3]) - (r0['a'] or -1)) < 0.005]
    ex = '; '.join('{}({}층·{}㎡)'.format(u[2].strip(), u[1], u[3]) for u in cand[:3])
    b = cand[0][0] if cand else None
    g = G.get(b, {})
    name = (nm_of(pnu, b) or nm_of(pnu)) + ((' ' + g.get('dong', '')) if g.get('dong') else '')
    lines.append((key, len(rs), [name.strip(), pnu, r0['sgg'], str(len(rs)), str(f), other, min(x['ym'] for x in rs) + '~' + max(x['ym'] for x in rs), ex, WHAT[key]]))
ORDER = list(WHAT)
lines.sort(key=lambda x: (ORDER.index(x[0]), -x[1]))
with io.open(sys.argv[3], 'w', encoding='utf-8', newline='\n') as fh:
    fh.write('갈래\t건물 이름\t땅(PNU)\t구 코드\t거래 건수\t실거래에 적힌 층\t대장이 가리키는 층(둘 이상이면 쉼표)\t계약 달(처음~끝)\t본보기 호(대장 층·전유면적)\t무엇을 확인하면 정해지나\n')
    for key, n, cols in lines: fh.write(key.replace('위·', '최고층 위 · ').replace('안쪽·', '최고층 안쪽 · ') + '\t' + '\t'.join(cols) + '\n')
print('줄', len(lines), '거래', sum(n for _, n, _ in lines), '땅', len({c[1] for _, _, c in lines}))
