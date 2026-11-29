"""실제 인스턴스 전체(축소 없음)에서 MILP 가 어디까지 풀리는가 + 휴리스틱 gap.

앞선 측정의 결함을 고친다.
  · 축소하지 않는다 — 실제 인스턴스 그대로. 그게 우리가 쓴 데이터다.
  · horizon_h 를 t_reopen + 240 으로 늘려 마감제약 C10 을 **비구속**으로 만든다.
    원본 72h 를 그대로 두면 0.0초 만에 infeasible 이 뜨는데, 그건 솔버의
    규모 한계가 아니라 마감제약이다. 둘을 섞으면 "19척부터 못 푼다" 는
    거짓 결론이 나온다.
  · kappa_recover_h = 0 — MILP 는 kappa 를 상수로 보고 recourse 는 회복시킨다.
    맞추지 않으면 두 해를 같은 자로 재는 게 아니다.
  · 비교는 언제나 recourse 평가값(실현 60개 평균)으로 한다. 모형 목적값이 아니다.
"""
import copy
import glob
import json
import pathlib
import statistics as st
import sys
import time

ROOT = pathlib.Path(sys.argv[1]).resolve() / "3-model"
sys.path.insert(0, str(ROOT))
from core.schema import load_instance, validate_instance, validate_stage1
from core.recourse import recourse
from core.evaluate import evaluate
from core import milp as MILP
from core.planutil import local_search, score
from run_all import load_cfg

HORIZON_ADD = 240.0
OUT = pathlib.Path(sys.argv[2])
TL = float(sys.argv[3]) if len(sys.argv) > 3 else 300.0


def prep(path):
    inst = load_instance(path)
    inst = copy.deepcopy(inst)
    inst["recovery"]["kappa_recover_h"] = 0.0
    inst["horizon_h"] = inst["recovery"]["t_reopen_h"] + HORIZON_ADD
    validate_instance(inst)
    reals = json.loads(pathlib.Path(str(path).replace(".json", ".real.json"))
                       .read_text(encoding="utf-8"))
    return inst, reals


def eval_mean(inst, s1, reals):
    vals = []
    for r in reals:
        m = evaluate(inst, recourse(inst, s1, r))
        if m["feasible"]:
            vals.append(m["total_port_h"])
    return (st.mean(vals) if vals else None), len(vals)


def main():
    cfg = load_cfg()
    n_real = int(cfg["run"]["n_realization"])
    cfg["run"]["time_limit_s"] = TL

    paths = [p for p in sorted(glob.glob(str(ROOT / "instances" / "ep_*.json")))
             if not p.endswith(".real.json")]
    sized = []
    for p in paths:
        o = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        sized.append((len(o["vessels"]), p))
    sized.sort()
    print(f"실제 인스턴스 {len(sized)}건, 선박 {sized[0][0]}~{sized[-1][0]}척, "
          f"time_limit {TL:.0f}s, horizon = t_reopen+{HORIZON_ADD:.0f}h (C10 비구속)\n",
          flush=True)

    rows = []
    for n, p in sized:
        name = pathlib.Path(p).stem
        inst, reals = prep(p)
        reals = reals[:n_real]
        sc = [MILP.nominal_scenario(inst)]

        model = MILP.build(inst, sc, mode="mean")
        t0 = time.time()
        proved, s1m, err = True, None, None
        try:
            import io
            import contextlib
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                s1m = MILP.solve(model, cfg)
            if "미증명" in buf.getvalue():
                proved = False
        except Exception as e:
            err = str(e)[:90]
            proved = False
        tm = time.time() - t0

        row = {"instance": name, "n": n, "milp_s": round(tm, 1),
               "proved_optimal": proved, "error": err,
               "nvar": int(model["c"].shape[0])}

        if s1m is not None:
            validate_stage1(inst, s1m)
            mv, ok1 = eval_mean(inst, s1m, reals)
            t1 = time.time()
            s1h, _hval = local_search(inst, sc, agg=st.mean,
                                      iters=int(cfg["run"]["search_iters"]),
                                      restarts=int(cfg["run"]["restarts"]),
                                      seed=int(cfg["run"]["seed"]) % 100000)
            th = time.time() - t1
            validate_stage1(inst, s1h)
            hv, ok2 = eval_mean(inst, s1h, reals)
            row.update({"milp_eval_h": round(mv, 2) if mv else None,
                        "heur_eval_h": round(hv, 2) if hv else None,
                        "heur_s": round(th, 1),
                        "gap_pct": round((hv - mv) / mv * 100, 2) if mv and hv else None,
                        "n_real_ok": min(ok1, ok2)})
            print(f"  {n:3d}척 {name:<32} MILP {tm:7.1f}s {'최적증명' if proved else '시간초과'}"
                  f"  평가 {mv:8.2f}h | 휴리스틱 {hv:8.2f}h  gap {row['gap_pct']:+6.2f}%",
                  flush=True)
        else:
            print(f"  {n:3d}척 {name:<32} MILP {tm:7.1f}s  실패: {err}", flush=True)

        rows.append(row)
        OUT.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    g = [r["gap_pct"] for r in rows if r.get("gap_pct") is not None]
    pr = [r for r in rows if r["proved_optimal"]]
    print(f"\n[요약] {len(rows)}건 중 최적증명 {len(pr)}건"
          + (f", 최대 {max(r['n'] for r in pr)}척" if pr else ""))
    if g:
        print(f"  gap {len(g)}건: 평균 {st.mean(g):+.2f}%, 중앙값 {st.median(g):+.2f}%, "
              f"최대 {max(g):+.2f}%, 최소 {min(g):+.2f}%")


if __name__ == "__main__":
    main()
