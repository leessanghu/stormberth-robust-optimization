"""교수님 코멘트 5번의 FCFS 정의를 그대로 구현하고, 그 위에서 다시 묻는다.

코멘트 원문: "여기서의 FCFS는 선박의 도착 순서에 따라 먼저 serve하는게 아니라
선박의 기존 스케쥴 순서에 따라 먼저 serve하는 형태의 FCFS가 현실적으로 보인다."

order_limit.py 의 역전 제약은 **우리 FCFS(도착순서)** 를 기준으로 삼았다.
교수님이 말하는 기준은 **기존 스케줄 순서**다. 우리 데이터에는 태풍 전 예약
스케줄이 없으므로(PortWatch 는 접안 사건만 센다) 대리변수를 쓴다.

    스케줄 순위 = arrival_h + N(0, sigma)

sigma=0 이면 도착순서와 같아 order_limit.py 의 k=0 결과를 재현해야 한다 (자체 검증).
sigma 를 키우면 스케줄 순서가 도착 순서에서 점점 멀어진다.

묻는 것: **어떤 순서를 고정하든 선석 재배정의 이득이 남는가?**
  남는다 -> 우리 주장은 '무슨 순서를 지키느냐'와 무관하다. 코멘트 5 는 닫힌다.
  사라진다 -> 이득이 '도착순서라는 특정 기준' 덕이었다는 뜻이고 주장을 접어야 한다.

실행:  python 3-model/verify/sched_order.py [--one]
"""
from __future__ import annotations
import sys, json, glob, time, csv, random, argparse, pathlib, statistics as st

HERE  = pathlib.Path(__file__).resolve().parent
MODEL = HERE.parent
OUT   = MODEL / "output"
sys.path.insert(0, str(MODEL))

from core.schema import load_instance, validate_stage1
from core.recourse import recourse
from core.evaluate import evaluate
from core.planutil import fits, assign_cranes, nominal_scenario
import run_all as ra
import tasks.saa.plan as saa_mod
sys.path.insert(0, str(HERE))
import order_limit as L                # 같은 폴더의 제약 탐색을 재사용

SIGMAS = [0.0, 6.0, 12.0, 24.0]        # 스케줄 순서가 도착 순서에서 벗어난 정도 (시간)
_SCHED_SEED = 4_242_424


def sched_fcfs(inst: dict, rank: dict) -> dict:
    """교수님의 FCFS — **rank 순서대로** 가장 먼저 비는 선석에 붙인다.

    ★ tasks/fcfs/plan.py 의 그리디를 **그대로** 옮기고 정렬 키만 arrival_h -> rank 로
      바꾼다. 선석 선택은 `가장 먼저 비는 선석`(available_h 기준, 도착시각을 안 봄),
      처리시간은 workload/(q*rate) 로 kappa 를 곱하지 않는다 — 둘 다 tasks/fcfs 와
      같아야 sigma=0 에서 공식 FCFS 를 그대로 재현한다.
      (core/planutil.py:fcfs_sequence 는 규칙이 달라 33건 전부 다른 배치를 낸다.)
    시작 시각은 여기서 안 정한다 (recourse 의 몫). 이건 '순서'만 정하는 계획이다.
    """
    B = {b["id"]: b for b in inst["berths"]}
    V = {v["id"]: v for v in inst["vessels"]}
    F = fits(inst)
    R  = inst["cranes"]["rate_tph"]
    t0 = inst["recovery"]["t_reopen_h"]
    free = {b: float(t0) for b in B}
    seq = {b: [] for b in B}
    for i in sorted(V, key=lambda x: (rank[x], x)):
        v = V[i]
        b = min(F[i], key=lambda b: (free[b], b))          # tasks/fcfs 와 동일
        q = max(v["q_min"], min(v["q_max"], B[b]["q_max"]))
        free[b] = max(free[b], v["arrival_h"]) + v["workload_t"] / (q * R)
        seq[b].append(i)
    s1 = {"sequence": seq, "cranes": {}}
    s1["cranes"] = assign_cranes(inst, seq)
    return s1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true")
    a = ap.parse_args()

    cfg = ra.load_cfg()
    seed, iters, restarts = saa_mod._budget(cfg)
    sc, unc = cfg["scenario"], cfg["uncertainty"]
    n_real = int(cfg["run"]["n_realization"])

    paths = sorted(glob.glob(str(MODEL / "instances" / "ep_*.json")))
    paths = [p for p in paths if not p.endswith(".real.json")]
    if a.one:
        paths = paths[:1]

    rows, t0 = [], time.perf_counter()
    for idx, p in enumerate(paths):
        inst  = load_instance(p)
        reals = json.loads(pathlib.Path(p.replace(".json", ".real.json")).read_text())[:n_real]
        nom   = nominal_scenario(inst)
        scen  = saa_mod.saa_scenarios(inst, int(sc["n_scenario_saa"]),
                                      seed + saa_mod._SCENARIO_SEED_OFFSET,
                                      float(unc["workload_cv_error"]),
                                      float(unc["arrival_jitter_h"]))
        row = {"id": inst["id"], "n": len(inst["vessels"])}
        for sg in SIGMAS:
            rnd = random.Random(_SCHED_SEED + idx * 97 + int(sg))
            rank = {v["id"]: v["arrival_h"] + (rnd.gauss(0.0, sg) if sg > 0 else 0.0)
                    for v in inst["vessels"]}
            sB = sched_fcfs(inst, rank); validate_stage1(inst, sB)
            stB = L.plan_order(inst, sB, nom)
            pairs, npair = L.ordered_pairs(stB)

            s1, _, tried, blocked = L.constrained_search(
                inst, scen, saa_mod._mean, iters, seed, restarts,
                0.0, pairs, npair, nom, sB)
            validate_stage1(inst, s1)

            def mp(x):
                v = [evaluate(inst, recourse(inst, x, r))[L.METRIC] for r in reals]
                return st.mean(v)
            key = f"{sg:g}"
            row[f"base_{key}"] = mp(sB)
            row[f"k0_{key}"]   = mp(s1)
            row[f"blk_{key}"]  = blocked / tried * 100.0 if tried else 0.0
        rows.append(row)
        cells = "  ".join(f"σ{sg:g}: {row[f'base_{sg:g}']:6.1f}->{row[f'k0_{sg:g}']:6.1f}"
                          for sg in SIGMAS)
        print(f"  {row['id']:<30}{row['n']:>3}척  {cells}", flush=True)

    print(f"\n{'='*84}\n실측 {len(rows)}건, 선박 {sum(r['n'] for r in rows)}척  "
          f"({time.perf_counter()-t0:.0f}초)\n")
    print(f"{'스케줄 흐트러짐':<16}{'기준 FCFS':>12}{'순서고정 최적':>14}{'절감':>9}"
          f"{'평균절감%':>10}{'t':>7}{'이김':>8}{'탈락%':>8}")
    for sg in SIGMAS:
        k = f"{sg:g}"
        F = sum(r[f"base_{k}"] for r in rows); S = sum(r[f"k0_{k}"] for r in rows)
        d = [(r[f"base_{k}"] - r[f"k0_{k}"]) / r[f"base_{k}"] * 100.0 for r in rows]
        m = st.mean(d)
        t = m / (st.stdev(d) / len(d) ** 0.5) if len(d) > 1 and st.stdev(d) > 0 else float("nan")
        nm = "σ=0 (도착순서)" if sg == 0 else f"σ={sg:g}h"
        print(f"{nm:<16}{F:>11.1f}h{S:>13.1f}h{F-S:>8.1f}h{m:>9.2f}%{t:>7.2f}"
              f"{sum(1 for v in d if v > 1e-6):>5}/{len(rows)}"
              f"{st.mean(r[f'blk_{k}'] for r in rows):>7.1f}")

    OUT.mkdir(exist_ok=True)
    f = OUT / "sched_order.csv"
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
