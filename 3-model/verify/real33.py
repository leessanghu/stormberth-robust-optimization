"""실측 33건만의 공식 수치. NOULSAN.txt 의 인스턴스별 %에서 직접 낸다."""
import re, statistics as st, math, csv, pathlib
import pathlib as _pl
_HERE = _pl.Path(__file__).resolve().parent
_LOG  = _HERE / "logs"
_OUT  = _HERE.parent / "output"
_OUT.mkdir(exist_ok=True)

SP = _OUT
txt = (_LOG / "run_36instances.txt").read_text(encoding="utf-8")

pat = re.compile(r"^\s+(\S+): nominal\s+([-+][\d.]+)%\s+robust\s+([-+][\d.]+)%"
                 r"\s+saa\s+([-+][\d.]+)%\s+perfect\s+([-+][\d.]+)%", re.M)
rows = [(m.group(1), *map(float, m.groups()[1:])) for m in pat.finditer(txt)]
real = [r for r in rows if r[0].startswith("ep_")]
print(f"전체 {len(rows)}건 중 실측 {len(real)}건\n")

def tstat(xs):
    n = len(xs); m = st.mean(xs); s = st.stdev(xs)
    return m, m / (s / math.sqrt(n)), sum(1 for x in xs if x > 0), n

print(f"{'방법':<10}{'평균 절감%':>11}{'t':>8}{'이긴 인스턴스':>14}")
out = {}
for i, name in enumerate(["nominal", "robust", "saa", "perfect"], start=1):
    xs = [r[i] for r in real]
    m, t, w, n = tstat(xs)
    out[name] = (m, t, w, n)
    print(f"{name:<10}{m:>+10.2f}%{t:>8.2f}{f'{w}/{n}':>14}")

with (_OUT / "results_real33.csv").open("w", newline="", encoding="utf-8") as f:
    wr = csv.writer(f)
    wr.writerow(["instance", "nominal_pct", "robust_pct", "saa_pct", "perfect_pct"])
    wr.writerows(real)
print(f"\n인스턴스별 -> {_OUT/'results_real33.csv'}")
