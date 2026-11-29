"""혼잡도 rho 와 SAA 절감률의 산점도를 SVG 로 그린다.

rho_cont.py 의 [A] 와 같은 값을 쓴다. 외부 라이브러리 없이 표준 라이브러리만.
출력: docs/figures/rho-saa.svg
"""
from __future__ import annotations
import re, json, math, pathlib, statistics as st

HERE = pathlib.Path(__file__).resolve().parent
LOG  = HERE / "logs" / "run_36instances.txt"
INST = HERE.parent / "instances"
OUT  = HERE.parents[1] / "docs" / "figures" / "rho-saa.svg"

KEY = {"FCFS": "fcfs", "결정론 nominal": "nominal", "SAA": "saa",
       "로버스트": "robust", "완전정보": "perfect"}

def load():
    txt = LOG.read_text(encoding="utf-8")
    rows = []
    for b in re.split(r"^=== ", txt, flags=re.M)[1:]:
        m = re.match(r"(\S+)\s+\(선박 (\d+)척", b)
        if not m or not m.group(1).startswith("ep_"):
            continue
        d = {}
        for line in b.splitlines():
            for k, v in KEY.items():
                if line.startswith(k):
                    d[v] = float(line[len(k):].split()[0])
        if len(d) == 5:
            rows.append((m.group(1), int(m.group(2)), d))
    return rows

def rho(name):
    f = INST / f"{name}.json"
    if not f.exists():
        return None
    o = json.loads(f.read_text())
    W = sum(v["workload_t"] for v in o["vessels"])
    return (W / o["cranes"]["rate_tph"]) / (
        o["cranes"]["total"] * (o["horizon_h"] - o["recovery"]["t_reopen_h"]))

def ols(xs, ys):
    n = len(xs); mx, my = st.mean(xs), st.mean(ys)
    sxx = sum((a - mx) ** 2 for a in xs)
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    b1 = sxy / sxx; b0 = my - b1 * mx
    res = [b - (b0 + b1 * a) for a, b in zip(xs, ys)]
    se = math.sqrt(sum(e * e for e in res) / (n - 2) / sxx)
    return b0, b1, b1 / se

def pearson(xs, ys):
    n = len(xs); mx, my = st.mean(xs), st.mean(ys)
    sx, sy = st.stdev(xs), st.stdev(ys)
    return sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / ((n - 1) * sx * sy)

# ---- 데이터 ----
pts = []
for name, n, d in load():
    x = rho(name)
    if x is None:
        continue
    y = (d["fcfs"] - d["saa"]) / d["fcfs"] * 100
    pts.append((x, y, name, n))

xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
b0, b1, tb = ols(xs, ys)
r = pearson(xs, ys)
breakeven = -b0 / b1

# ---- 좌표계 ----
W, H = 760, 460
L, R, T, B = 68, 24, 44, 56          # 여백
X0, X1 = 0.3, 1.8                    # rho 축 범위
Y0, Y1 = -10, 25                     # 절감% 축 범위 (실측 -4.7 ~ +20.2 를 담는다)
px = lambda v: L + (v - X0) / (X1 - X0) * (W - L - R)
py = lambda v: T + (Y1 - v) / (Y1 - Y0) * (H - T - B)

s = []
a = s.append
a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
  f'font-family="-apple-system,BlinkMacSystemFont,AppleSDGothicNeo-Regular,sans-serif">')
a('<style>'
  '.ax{stroke:#9aa0a6;stroke-width:1}'
  '.gr{stroke:#e3e5e8;stroke-width:1}'
  '.tl{fill:#5f6368;font-size:11px}'
  '.lb{fill:#3c4043;font-size:12.5px}'
  '.ti{fill:#202124;font-size:15px;font-weight:600}'
  '.dot{fill:#1a73e8;fill-opacity:.72}'
  '.fit{stroke:#d93025;stroke-width:2.2;fill:none}'
  '.be{stroke:#d93025;stroke-width:1.2;stroke-dasharray:5 4}'
  '.zero{stroke:#80868b;stroke-width:1.2;stroke-dasharray:3 3}'
  '@media (prefers-color-scheme:dark){'
  '.tl{fill:#9aa0a6}.lb{fill:#c9ccd1}.ti{fill:#e8eaed}'
  '.gr{stroke:#35373b}.ax{stroke:#5f6368}'
  '.dot{fill:#8ab4f8}.fit{stroke:#f28b82}.be{stroke:#f28b82}}'
  '</style>')
a(f'<rect width="{W}" height="{H}" fill="none"/>')

# 격자 + 눈금
for gx in [0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8]:
    a(f'<line class="gr" x1="{px(gx):.1f}" y1="{T}" x2="{px(gx):.1f}" y2="{H-B}"/>')
    a(f'<text class="tl" x="{px(gx):.1f}" y="{H-B+16}" text-anchor="middle">{gx:.1f}</text>')
for gy in range(-10, 26, 5):
    a(f'<line class="gr" x1="{L}" y1="{py(gy):.1f}" x2="{W-R}" y2="{py(gy):.1f}"/>')
    a(f'<text class="tl" x="{L-8}" y="{py(gy)+4:.1f}" text-anchor="end">{gy:+d}%</text>')

# 0% 선
a(f'<line class="zero" x1="{L}" y1="{py(0):.1f}" x2="{W-R}" y2="{py(0):.1f}"/>')

# 회귀선
a(f'<line class="fit" x1="{px(X0):.1f}" y1="{py(b0+b1*X0):.1f}" '
  f'x2="{px(X1):.1f}" y2="{py(b0+b1*X1):.1f}"/>')

# 손익분기 수직선
a(f'<line class="be" x1="{px(breakeven):.1f}" y1="{py(Y0):.1f}" '
  f'x2="{px(breakeven):.1f}" y2="{T+8}"/>')
a(f'<text class="lb" x="{px(breakeven)+6:.1f}" y="{T+20}" fill="#d93025">'
  f'손익분기 ρ={breakeven:.2f}</text>')

# 점
for x, y, name, n in pts:
    a(f'<circle class="dot" cx="{px(x):.1f}" cy="{py(y):.1f}" r="5"><title>'
      f'{name} ({n}척)  ρ={x:.2f}  절감 {y:+.1f}%</title></circle>')

# 축
a(f'<line class="ax" x1="{L}" y1="{H-B}" x2="{W-R}" y2="{H-B}"/>')
a(f'<line class="ax" x1="{L}" y1="{T}" x2="{L}" y2="{H-B}"/>')

# 라벨
a(f'<text class="ti" x="{L}" y="24">혼잡도가 높을 때만 SAA 가 이득을 낸다 (실측 33건)</text>')
a(f'<text class="lb" x="{(L+W-R)/2:.0f}" y="{H-14}" text-anchor="middle">'
  f'혼잡도 ρ = 총작업시간 / 복구 후 가용 크레인시간</text>')
a(f'<text class="lb" transform="translate(16,{(T+H-B)/2:.0f}) rotate(-90)" '
  f'text-anchor="middle">FCFS 대비 SAA 절감률</text>')
a(f'<text class="tl" x="{W-R}" y="{T-10}" text-anchor="end">'
  f'절감% = {b0:.1f} + {b1:.1f}ρ   r={r:.2f}  t={tb:.2f}  n={len(pts)}</text>')
a('</svg>')

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(s), encoding="utf-8")
print(f"점 {len(pts)}개,  ρ {min(xs):.2f}~{max(xs):.2f}")
print(f"절감% = {b0:.1f} + {b1:.1f}*rho   r={r:.3f}  t={tb:.2f}  손익분기 rho={breakeven:.2f}")
print(f"저장: {OUT}")
