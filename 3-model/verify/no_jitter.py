"""교수님 코멘트 4번 진단 — 도착 불확실성을 빼면 결과가 무너지나.

코멘트 원문: "스케쥴보다 일찍 도착한다 해서 미리 처리를 받을 수는 없습니다.
... 선박의 도착 불확실성이 뭘 의미하는지 명확하지 않습니다."

교수님 말씀이 맞다면 도착 시각의 랜덤성은 모형에서 빠져야 한다.
그러면 남는 불확실성은 **작업량(처리시간) 예측오차**뿐이다.
이 실험은 묻는다: **그것만으로 SAA 가 FCFS 를 이기나?**

  이긴다  -> 코멘트 4 는 '틀을 다시 쓰라'는 요구지 '결과를 버리라'는 요구가 아니다.
            도착 분포를 백로그 구조로 바꿔도 결론은 산다.
  진다    -> SAA 의 이득이 전부 도착 지터에서 나온 것이고,
            교수님 지적대로 모형 전제가 무너진다. 이건 치명적이다.

세 가지 세계를 같은 인스턴스·같은 시드로 비교한다.
  [기준]   도착 지터 ±4h, 작업량 cv 0.20   <- 지금 발표한 설정
  [지터0]  도착 지터 0,   작업량 cv 0.20   <- 교수님 전제
  [작업0]  도착 지터 ±4h, 작업량 cv 0      <- 반대쪽 대조군 (어느 쪽이 떠받치나)

★ 평가용 실현도 같이 바꾼다. SAA 의 시나리오만 바꾸면 '틀린 분포를 가정한 SAA'를
  재는 꼴이 되어 질문에 답하지 못한다.

실행:  python 3-model/verify/no_jitter.py          # 33건
       python 3-model/verify/no_jitter.py --one    # 1건 (스모크)
"""
from __future__ import annotations
import sys, json, glob, time, csv, random, argparse, pathlib, importlib, statistics as st

HERE  = pathlib.Path(__file__).resolve().parent
MODEL = HERE.parent
OUT   = MODEL / "output"
sys.path.insert(0, str(MODEL))

from core.schema import load_instance, validate_stage1
from core.recourse import recourse
from core.evaluate import evaluate
import run_all as ra
import tasks.saa.plan as saa_mod

METRIC = "total_port_h"

# make_episodes.py:206-211 과 같은 분포. 시드만 이 실험 전용으로 띄운다.
_REAL_SEED_BASE = 7_000_000

WORLDS = [("기준",  4.0, 0.20),
          ("지터0", 0.0, 0.20),
          ("작업0", 4.0, 0.00),
          ("확정",  0.0, 0.00)]      # 둘 다 0 -> SAA 의 시나리오 15개가 전부 같아진다

# ★ nominal 을 같이 재는 이유.
#   SAA 가 FCFS 를 이기는 건 두 가지가 섞인 결과다.
#     (a) 'FCFS 대신 최적화를 한다'  <- nominal 도 하는 일
#     (b) '불확실성을 모형에 넣는다'  <- SAA 만 하는 일
#   nominal - SAA 가 (b) 의 몫이고, 이게 VSS(Value of Stochastic Solution) 다.
#   (b) 가 0 이면 코멘트 4 는 치명적이다 — 불확실성 모델링이 아무 일도 안 한 것이므로.
PLANNERS = ("fcfs", "nominal", "saa")


def make_reals(inst: dict, n: int, seed: int, jitter_h: float, cv: float) -> list[dict]:
    """평가용 실현. make_episodes.py 의 생성식과 같되 지터/cv 를 인자로 받는다."""
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        out.append({
            "arrival_h": {v["id"]: max(0.0, v["arrival_h"] + rnd.uniform(-jitter_h, jitter_h))
                          for v in inst["vessels"]},
            "workload_t": {v["id"]: v["workload_t"] * saa_mod._lognorm_unit(rnd, cv)
                           for v in inst["vessels"]},
        })
    return out


def mean_port(inst, s1, reals):
    vals = []
    for r in reals:
        m = evaluate(inst, recourse(inst, s1, r))
        if not m["feasible"]:
            return None
        vals.append(m[METRIC])
    return st.mean(vals)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true")
    a = ap.parse_args()

    cfg = ra.load_cfg()
    n_real = int(cfg["run"]["n_realization"])
    plans = {m: importlib.import_module(f"tasks.{m}.plan").plan for m in PLANNERS}

    paths = sorted(glob.glob(str(MODEL / "instances" / "ep_*.json")))
    paths = [p for p in paths if not p.endswith(".real.json")]
    if a.one:
        paths = paths[:1]

    rows, t0 = [], time.perf_counter()
    for idx, p in enumerate(paths):
        inst = load_instance(p)
        row = {"id": inst["id"], "n": len(inst["vessels"])}
        for wname, jit, cv in WORLDS:
            # 이 세계의 cfg — SAA 가 보는 분포와 평가 실현을 **같이** 바꾼다
            c = json.loads(json.dumps(cfg))
            c["uncertainty"]["arrival_jitter_h"]  = jit
            c["uncertainty"]["workload_cv_error"] = cv
            reals = make_reals(inst, n_real, _REAL_SEED_BASE + idx * 1000, jit, cv)
            for m in PLANNERS:
                s1 = plans[m](inst, c); validate_stage1(inst, s1)
                v = mean_port(inst, s1, reals)
                if v is None:
                    print(f"! {inst['id']} {wname}/{m} 실행 불가"); return
                row[f"{m}_{wname}"] = v
        rows.append(row)
        cells = "  ".join(f"{w}: {row['fcfs_'+w]:6.1f}/{row['nominal_'+w]:6.1f}/{row['saa_'+w]:6.1f}"
                          for w, _, _ in WORLDS)
        print(f"  {row['id']:<30}{row['n']:>3}척  {cells}", flush=True)

    print(f"\n{'='*86}\n실측 {len(rows)}건, 선박 {sum(r['n'] for r in rows)}척, "
          f"실현 {n_real}개  ({time.perf_counter()-t0:.0f}초)\n")
    def cmp(w, x, y):
        d = [(r[f"{x}_{w}"] - r[f"{y}_{w}"]) / r[f"{x}_{w}"] * 100.0 for r in rows]
        m = st.mean(d)
        t = m / (st.stdev(d) / len(d) ** 0.5) if len(d) > 1 and st.stdev(d) > 0 else float("nan")
        return m, t, sum(1 for v in d if v > 1e-6)

    print(f"{'세계':<8}{'지터':>6}{'cv':>6}{'FCFS':>10}{'nominal':>10}{'SAA':>10}"
          f" | {'FCFS→SAA':>12}{'t':>6} | {'FCFS→nom':>11}{'t':>6} | {'nom→SAA (VSS)':>15}{'t':>6}{'이김':>7}")
    for w, jit, cv in WORLDS:
        tot = {m: sum(r[f"{m}_{w}"] for r in rows) for m in PLANNERS}
        a = cmp(w, "fcfs", "saa"); b = cmp(w, "fcfs", "nominal"); c = cmp(w, "nominal", "saa")
        print(f"{w:<8}{jit:>5.0f}h{cv:>6.2f}{tot['fcfs']:>9.1f}h{tot['nominal']:>9.1f}h{tot['saa']:>9.1f}h"
              f" | {a[0]:>11.2f}%{a[1]:>6.2f} | {b[0]:>10.2f}%{b[1]:>6.2f}"
              f" | {c[0]:>14.2f}%{c[1]:>6.2f}{c[2]:>4}/{len(rows)}")

    OUT.mkdir(exist_ok=True)
    f = OUT / "no_jitter.csv"
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
