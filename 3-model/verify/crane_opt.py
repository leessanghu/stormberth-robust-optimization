"""크레인 배분을 실제 결정변수로 만들면 달라지나.

swap_test.py 에서 드러난 것: 지금 모형은 크레인 수를 탐색하지 않는다.
core/planutil.assign_cranes 가 q = min(선박 q_max, 선석 q_max) 로 고정하는데,
모든 선박·선석이 4 이므로 **누구나 항상 4대**다. 그래서 '크레인만 바꾼' 계획이
FCFS 와 완전히 같아져 비교가 성립하지 않았다.

여기서는 크레인 수를 세 번째 이동으로 넣어 다시 본다.

  A  FCFS 선석·순서 + 크레인 4대 고정          = 지금의 FCFS
  B  FCFS 선석·순서 **고정** + 크레인 1~4 탐색  <- 줄을 안 건드리고 크레인만
  C  SAA  선석·순서 + 크레인 4대 고정          = 지금의 SAA
  D  선석·순서·크레인 전부 탐색

★ 기존 결과를 건드리지 않는다. core/ 와 tasks/ 는 읽기만 하고,
  탐색은 이 파일 안에서 따로 돈다. 3-model/output/results_real33.csv 는 그대로다.

공정성
  · 시나리오: tasks.saa.plan.saa_scenarios 를 그대로 호출한다 (같은 분포·같은 시드)
  · 예산:     cfg 의 search_iters / restarts / seed 를 네 방법이 똑같이 쓴다
  · 평가:     core.recourse + core.evaluate, 실현 60개 공통
  · 용량:     선석 4개, 크레인 총 12대. 동시 가용량은 recourse 가 free_q 로 강제한다

실행
  python 3-model/verify/crane_opt.py --one     # 1건 스모크
  python 3-model/verify/crane_opt.py           # 33건 본실험
  python 3-model/verify/crane_opt.py --scale   # 탐색 반복수 민감도만
"""
from __future__ import annotations
import sys, json, glob, time, random, argparse, pathlib, importlib, statistics as st

HERE  = pathlib.Path(__file__).resolve().parent
MODEL = HERE.parent
OUT   = MODEL / "output"
sys.path.insert(0, str(MODEL))

from core.schema import load_instance, validate_stage1
from core.recourse import recourse
from core.evaluate import evaluate
from core.planutil import fits, score
import run_all as ra

saa_mod = importlib.import_module("tasks.saa.plan")
fcfs_plan = importlib.import_module("tasks.fcfs.plan").plan
saa_plan  = saa_mod.plan

METRIC = "total_port_h"
EPS = 1e-9


# ── 크레인을 포함한 국소탐색 ────────────────────────────────────────────────
def _qbounds(inst: dict, s1: dict) -> dict:
    """선박별 허용 크레인 범위 (현재 배정된 선석 기준)."""
    B = {b["id"]: b for b in inst["berths"]}
    V = {v["id"]: v for v in inst["vessels"]}
    out = {}
    for b, seq in s1["sequence"].items():
        for i in seq:
            out[i] = (V[i]["q_min"], min(V[i]["q_max"], B[b]["q_max"], inst["cranes"]["total"]))
    return out


def _copy(s1: dict) -> dict:
    return {"sequence": {b: list(s) for b, s in s1["sequence"].items()},
            "cranes": dict(s1["cranes"])}


def _one_pass(inst, scenarios, agg, iters, seed, start, moves):
    """moves: {'berth','swap','crane'} 중 허용할 이동."""
    rnd = random.Random(seed)
    F = fits(inst)
    cur = _copy(start)
    best = score(inst, cur, scenarios, agg)
    ids = [v["id"] for v in inst["vessels"]]
    kinds = sorted(moves)

    for _ in range(iters):
        cand = _copy(cur)
        i = rnd.choice(ids)
        kind = rnd.choice(kinds)

        if kind == "berth":
            src = next(b for b, s in cand["sequence"].items() if i in s)
            tgt = rnd.choice(F[i])
            cand["sequence"][src].remove(i)
            cand["sequence"][tgt].insert(rnd.randint(0, len(cand["sequence"][tgt])), i)
            lo, hi = _qbounds(inst, cand)[i]
            cand["cranes"][i] = min(max(cand["cranes"][i], lo), hi)   # 선석 상한 재적용
        elif kind == "swap":
            src = next(b for b, s in cand["sequence"].items() if i in s)
            s = cand["sequence"][src]
            if len(s) < 2:
                continue
            p, q = rnd.sample(range(len(s)), 2)
            s[p], s[q] = s[q], s[p]
        else:                                                          # crane
            lo, hi = _qbounds(inst, cand)[i]
            if hi <= lo:
                continue
            choices = [q for q in range(lo, hi + 1) if q != cand["cranes"][i]]
            cand["cranes"][i] = rnd.choice(choices)

        val = score(inst, cand, scenarios, agg)
        if val < best - 1e-9:
            cur, best = cand, val
    return cur, best


def search(inst, scenarios, iters, seed, restarts, start, moves):
    bs, bv = None, float("inf")
    for r in range(max(1, restarts)):
        s1, v = _one_pass(inst, scenarios, saa_mod._mean, iters,
                          seed + 1009 * r, start, moves)
        if v < bv:
            bs, bv = s1, v
    return bs, bv


# ── 지표 ──────────────────────────────────────────────────────────────────
def metrics(inst: dict, s1: dict, reals: list) -> dict | None:
    """재항시간 + 크레인 활용률 + 동시 작업 선박 수."""
    Q  = inst["cranes"]["total"]
    t0 = inst["recovery"]["t_reopen_h"]
    port, util, conc = [], [], []
    for real in reals:
        sch = recourse(inst, s1, real)
        m = evaluate(inst, sch)
        if not m["feasible"]:
            return None
        port.append(m[METRIC])
        span = m["makespan_h"] - t0
        if span <= EPS:
            continue
        busy = sum(s1["cranes"][v] * (sch["end_h"][v] - sch["start_h"][v]) for v in sch["end_h"])
        ship = sum(sch["end_h"][v] - sch["start_h"][v] for v in sch["end_h"])
        util.append(busy / (Q * span) * 100.0)
        conc.append(ship / span)
    return {"port": st.mean(port),
            "q_mean": st.mean(s1["cranes"].values()),
            "util": st.mean(util) if util else float("nan"),
            "conc": st.mean(conc) if conc else float("nan")}


def build(inst, cfg, scenarios, iters, seed, restarts) -> dict:
    """네 방법의 1단계 결정."""
    sA = fcfs_plan(inst, cfg); validate_stage1(inst, sA)
    sC = saa_plan(inst, cfg);  validate_stage1(inst, sC)
    sB, _ = search(inst, scenarios, iters, seed, restarts, sA, {"crane"})
    validate_stage1(inst, sB)
    sD, _ = search(inst, scenarios, iters, seed, restarts, sA, {"berth", "swap", "crane"})
    validate_stage1(inst, sD)
    return {"A": sA, "B": sB, "C": sC, "D": sD}


def scenarios_for(inst, cfg):
    seed, iters, restarts = saa_mod._budget(cfg)
    sc  = (cfg or {}).get("scenario") or {}
    unc = (cfg or {}).get("uncertainty") or {}
    scen = saa_mod.saa_scenarios(
        inst, int(sc.get("n_scenario_saa", 15)),
        seed + saa_mod._SCENARIO_SEED_OFFSET,
        float(unc.get("workload_cv_error", 0.20)),
        float(unc.get("arrival_jitter_h", 4.0)))
    return scen, seed, iters, restarts


def paths(limit=None):
    ps = sorted(p for p in glob.glob(str(MODEL / "instances" / "ep_*.json"))
                if not p.endswith(".real.json"))
    return ps[:limit] if limit else ps


def load(p, cfg):
    inst  = load_instance(p)
    reals = json.loads(pathlib.Path(p.replace(".json", ".real.json")).read_text())
    return inst, reals[: cfg["run"]["n_realization"]]


# ── 본실험 ────────────────────────────────────────────────────────────────
def main_run(limit=None):
    cfg = ra.load_cfg()
    rows, t0 = [], time.perf_counter()
    for p in paths(limit):
        inst, reals = load(p, cfg)
        scen, seed, iters, restarts = scenarios_for(inst, cfg)
        s = build(inst, cfg, scen, iters, seed, restarts)
        r = {"id": inst["id"], "n": len(inst["vessels"])}
        ok = True
        for k in "ABCD":
            m = metrics(inst, s[k], reals)
            if m is None:
                ok = False; break
            r[k] = m["port"]; r[k + "_q"] = m["q_mean"]
            r[k + "_util"] = m["util"]; r[k + "_conc"] = m["conc"]
        if not ok:
            print(f"! {inst['id']} 실행 불가 — 건너뜀"); continue
        rows.append(r)
        print(f"  {r['id']:<34}{r['n']:>3}척  "
              f"A {r['A']:7.1f}  B {r['B']:7.1f}  C {r['C']:7.1f}  D {r['D']:7.1f}   "
              f"q(B) {r['B_q']:.2f}  q(D) {r['D_q']:.2f}")

    if not rows:
        print("결과 없음"); return
    report(rows, time.perf_counter() - t0)

    import csv
    OUT.mkdir(exist_ok=True)
    f = OUT / "crane_opt.csv"
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"\n저장: {f}")


def report(rows, secs):
    n = len(rows)
    tot = {k: sum(r[k] for r in rows) for k in "ABCD"}
    A = tot["A"]
    LAB = {"A": "A  FCFS (기준)", "B": "B  순서고정+크레인탐색",
           "C": "C  SAA (크레인 4 고정)", "D": "D  전부 탐색"}
    print(f"\n{'='*86}\n실측 {n}건, 선박 {sum(r['n'] for r in rows)}척  ({secs:.0f}초)\n")
    print(f"{'':<26}{'총 재항시간':>12}{'절감':>10}{'평균 절감%':>11}{'t':>7}"
          f"{'이김':>7}{'평균 크레인':>11}{'활용률':>8}{'동시척수':>9}")
    for k in "ABCD":
        d = [(r["A"] - r[k]) / r["A"] * 100.0 for r in rows]
        m = st.mean(d)
        sd = st.stdev(d) if n > 1 else 0.0
        t = m / (sd / n ** 0.5) if sd > 0 else float("nan")
        w = sum(1 for v in d if v > 1e-9)
        print(f"{LAB[k]:<26}{tot[k]:>11.1f}h{A-tot[k]:>9.1f}h{m:>10.2f}%{t:>7.2f}"
              f"{w:>5}/{n}{st.mean(r[k+'_q'] for r in rows):>11.2f}"
              f"{st.mean(r[k+'_util'] for r in rows):>7.1f}%{st.mean(r[k+'_conc'] for r in rows):>9.2f}")

    print(f"\n[짝지은 비교]  {'비교':<24}{'평균차%':>10}{'t':>8}{'이김':>9}")
    for lab, x, y in (("A -> B  크레인만", "A", "B"), ("A -> C  순서만", "A", "C"),
                      ("A -> D  전부", "A", "D"), ("C -> D  크레인 추가분", "C", "D"),
                      ("B -> D  순서 추가분", "B", "D")):
        d = [(r[x] - r[y]) / r[x] * 100.0 for r in rows]
        m = st.mean(d); sd = st.stdev(d) if n > 1 else 0.0
        t = m / (sd / n ** 0.5) if sd > 0 else float("nan")
        print(f"{'':<15}{lab:<24}{m:>9.2f}%{t:>8.2f}{sum(1 for v in d if v>1e-9):>6}/{n}")


# ── 탐색 반복수 민감도 ─────────────────────────────────────────────────────
def scale_run(limit=6):
    """B·D 의 탐색공간이 커져 반복수가 모자라지 않는지 확인한다.

    목적함수 값(계획 기준)이 반복수를 늘려도 더 안 내려가면 충분한 것이다.
    평가지표가 아니라 **목적함수**를 본다 — 평가로 고르면 커닝이다.
    """
    cfg = ra.load_cfg()
    muls = [0.5, 1.0, 2.0, 4.0]
    print(f"{'인스턴스':<34}{'방법':>5}" + "".join(f"{f'x{m:g}':>11}" for m in muls) + f"{'x4 대비 x1':>12}")
    gaps = {"B": [], "D": []}
    for p in paths(limit):
        inst, _ = load(p, cfg)
        scen, seed, iters, restarts = scenarios_for(inst, cfg)
        sA = fcfs_plan(inst, cfg)
        for key, moves in (("B", {"crane"}), ("D", {"berth", "swap", "crane"})):
            vals = []
            for m in muls:
                _, v = search(inst, scen, int(iters * m), seed, restarts, sA, moves)
                vals.append(v)
            gap = (vals[1] - vals[-1]) / vals[-1] * 100.0
            gaps[key].append(gap)
            print(f"{inst['id']:<34}{key:>5}" + "".join(f"{v:>11.1f}" for v in vals)
                  + f"{gap:>11.2f}%")
    print()
    for k in "BD":
        print(f"  {k}: x1 이 x4 보다 평균 {st.mean(gaps[k]):.2f}% 높음 "
              f"(최대 {max(gaps[k]):.2f}%)  — 0 에 가까울수록 반복수 충분")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true")
    ap.add_argument("--scale", action="store_true")
    a = ap.parse_args()
    if a.scale:
        scale_run()
    else:
        main_run(limit=1 if a.one else None)
