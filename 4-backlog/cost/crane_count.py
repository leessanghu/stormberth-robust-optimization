"""크레인 총대수 민감도 — 8 · 10 · 12 · 14 · 16 기.

인스턴스의 크레인 총대수만 바꾸고 ①②③ 계획을 그 대수에서 다시 만든다.
① 은 선석마다 총대수 // 선석 수 (8·10기 → 2기, 12·14기 → 3기, 16기 → 4기) 를
고정한다. 10·14기에서 남는 2기는 ① 이 쓰지 못하므로 ③ vs ① 은 계단처럼 튄다.
그래서 **주 지표는 ③ vs ②** 다. ② 와 ③ 은 둘 다 총대수 전체를 매 사건 나눠 쓴다.

실행 (저장소 루트에서):  python 4-backlog/cost/crane_count.py      # 약 3~5분 (8 프로세스)
출력: output/crane_count.csv  (총대수 × 인스턴스 × 방법)
"""
from __future__ import annotations
import argparse, csv, glob, json, pathlib, statistics as st, sys, time
from multiprocessing import Pool

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import compare as CMP                                   # noqa: E402
from cost_wait import hourly_cost, metrics, tstat      # noqa: E402

TOTALS = (8, 10, 12, 14, 16)
ARGS = None


def one(job):
    total, path = job
    inst = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    inst["cranes"]["total"] = total                     # 원본 파일은 건드리지 않는다
    reals = json.loads(pathlib.Path(path.replace(".json", ".real.json")).read_text())
    nom = {v["id"]: v["workload_t"] for v in inst["vessels"]}
    C = {v["id"]: hourly_cost(v["loa_m"], False) for v in inst["vessels"]}
    p1, p2 = CMP.fcfs(inst, False), CMP.fcfs(inst, True)
    p3 = CMP.search(inst, p2, nom, ARGS.iters, ARGS.seed, ARGS.restarts, False)
    out = []
    for name, plan, dyn in (("1_fcfs", p1, False), ("2_dynamic", p2, True), ("3_opt", p3, True)):
        ms = [metrics(inst, plan, r["workload_t"], dyn, C) for r in reals]
        out.append({"total": total, "id": inst["id"], "method": name,
                    "static_q": CMP.static_q(inst),
                    "turnaround_h": st.mean(m["ref_stay_h"] for m in ms),
                    "cost_usd": st.mean(m["cost_usd"] for m in ms)})
    return out


def init(a):
    global ARGS
    ARGS = a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iters", type=int, default=700)
    ap.add_argument("--restarts", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--procs", type=int, default=8)
    ap.add_argument("--one", action="store_true")
    a = ap.parse_args()

    paths = sorted(p for p in glob.glob(str(HERE.parent / "instances" / "bk_*.json"))
                   if not p.endswith(".real.json"))
    if a.one:
        paths = paths[:2]
    t0 = time.perf_counter()
    with Pool(a.procs, initializer=init, initargs=(a,)) as pool:
        rows = [r for rs in pool.map(one, [(q, p) for q in TOTALS for p in paths]) for r in rs]

    (HERE / "output").mkdir(exist_ok=True)
    f = HERE / "output" / "crane_count.csv"
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    by = {}
    for r in rows:
        by.setdefault((r["total"], r["id"]), {})[r["method"]] = r
    n = len(paths)
    print(f"인스턴스 {n}건 · {time.perf_counter() - t0:.0f}초\n")
    print(f"{'총대수':>5}{'①기/선석':>9}{'① 재항':>10}{'② 재항':>10}{'③ 재항':>10}"
          f"{'③ vs ②':>16}{'이김':>7}{'③ vs ①':>10}{'② vs ①':>10}{'③ vs ② 비용':>13}")
    for q in TOTALS:
        ks = [k for k in by if k[0] == q]
        tot = {m: sum(by[k][m]["turnaround_h"] for k in ks) for m in ("1_fcfs", "2_dynamic", "3_opt")}
        d32 = [(by[k]["2_dynamic"]["turnaround_h"] - by[k]["3_opt"]["turnaround_h"])
               / by[k]["2_dynamic"]["turnaround_h"] * 100 for k in ks]
        d31 = st.mean((by[k]["1_fcfs"]["turnaround_h"] - by[k]["3_opt"]["turnaround_h"])
                      / by[k]["1_fcfs"]["turnaround_h"] * 100 for k in ks)
        d21 = st.mean((by[k]["1_fcfs"]["turnaround_h"] - by[k]["2_dynamic"]["turnaround_h"])
                      / by[k]["1_fcfs"]["turnaround_h"] * 100 for k in ks)
        c32 = st.mean((by[k]["2_dynamic"]["cost_usd"] - by[k]["3_opt"]["cost_usd"])
                      / by[k]["2_dynamic"]["cost_usd"] * 100 for k in ks)
        mu, t = tstat(d32)
        win = sum(x > 1e-6 for x in d32)
        print(f"{q:>5}{by[ks[0]]['1_fcfs']['static_q']:>8}{tot['1_fcfs']:>10.0f}{tot['2_dynamic']:>10.0f}"
              f"{tot['3_opt']:>10.0f}{mu:>8.2f}% t={t:5.2f}{win:>4}/{n}{d31:>9.2f}%{d21:>9.2f}%{c32:>12.2f}%")
    print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
