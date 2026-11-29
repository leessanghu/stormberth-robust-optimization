"""MILPREAL.txt -> 최적증명/시간초과 구분 집계 + CSV."""
import re, csv, statistics as st, pathlib
import pathlib as _pl
_HERE = _pl.Path(__file__).resolve().parent
_LOG  = _HERE / "logs"
_OUT  = _HERE.parent / "output"
_OUT.mkdir(exist_ok=True)

SP = _OUT
pat = re.compile(r"^\s*(\d+)척\s+(\S+)\s+MILP\s+([\d.]+)s\s+(최적증명|시간초과)"
                 r"\s+평가\s+([\d.]+)h\s+\|\s+휴리스틱\s+([\d.]+)h\s+gap\s+([-+][\d.]+)%", re.M)
rows = [(int(a), b, float(c), d, float(e), float(f), float(g))
        for a, b, c, d, e, f, g in pat.findall((_LOG / "milp_verify.txt").read_text(encoding="utf-8"))]
print(f"파싱 {len(rows)}건")

opt = [r for r in rows if r[3] == "최적증명"]
tle = [r for r in rows if r[3] == "시간초과"]
for nm, g in (("최적증명", opt), ("시간초과", tle)):
    gaps = [r[6] for r in g]
    print(f"\n[{nm}] {len(g)}건  선박 {min(r[0] for r in g)}~{max(r[0] for r in g)}척")
    print(f"  gap 평균 {st.mean(gaps):+.2f}%  중앙값 {st.median(gaps):+.2f}%  "
          f"최대 {max(gaps):+.2f}%  최소 {min(gaps):+.2f}%")
    print(f"  MILP 가 이긴 건 {sum(1 for x in gaps if x > 0)}/{len(g)}")

print("\n[최적을 증명했는데 평가에서 진 경우]")
for r in sorted([r for r in opt if r[6] < 0], key=lambda r: r[6]):
    print(f"  {r[0]:>2}척 {r[1]:<32} {r[6]:+.2f}%  ({r[2]:.1f}s 에 증명)")

with (_OUT / "milp_verify.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["instance", "n_vessels", "milp_status", "milp_seconds",
                "milp_eval_h", "heuristic_eval_h", "gap_pct"])
    for r in sorted(rows, key=lambda r: (r[0], r[1])):
        w.writerow([r[1], r[0], "proved_optimal" if r[3] == "최적증명" else "time_limit",
                    r[2], r[4], r[5], r[6]])
print(f"\n-> {_OUT/'milp_verify.csv'}")
