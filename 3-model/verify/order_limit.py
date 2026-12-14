"""교수님 코멘트 5번에 답하는 실험 — '순서를 지키면서도 이득이 남나'.

코멘트 원문: "태풍과 같은 자연재해로 인해 rescheduling을 진행하게 되면,
기존 schedule의 순서대로 재배치를 할 수 밖에 없습니다."

이걸 **제약으로 받아들인다.** 벌점(λ·역전수)이 아니라 제약(역전율 <= k%)을 쓰는
이유: λ 는 우리가 고르는 값이라 "유리하게 맞췄다"는 반론이 가능하지만,
k 는 교수님 가정 그 자체라 반론 지점이 없다. 특히 **k=0 이 교수님의 모형이다.**

  min (1/K) Σ Q(x, ξ_k)        <- SAA 목적함수는 그대로
  s.t.  역전율(x) <= k%         <- 추가된 제약

[역전율의 정의]
  기준 순서 = FCFS 계획을 **명목 시나리오**에 recourse 한 시작 시각 순서.
  (터미널이 공표한 스케줄에 해당. 실현값이 아니라 계획 기준이어야 제약으로 쓸 수 있다.)
  후보 순서 = 같은 방식으로 후보 계획을 명목에 recourse 한 시작 시각 순서.
  역전율 = (기준에서 i<j 인데 후보에서 j<i 인 쌍) / (기준이 순서를 정한 쌍)
  ★ 기준에서 동시출발인 쌍은 분모에서 뺀다. 스케줄이 순서를 안 정한 쌍이므로
    뒤집을 것도 없다. swap_test.py 는 전체 쌍을 분모로 썼으므로 숫자가 다르다.

[공정성]
  k 값에 상관없이 시드·반복수·재시작수·시나리오가 전부 같다.
  제약에 걸려 버려진 후보도 반복 1회를 소비한다 — 안 그러면 k 가 작을수록
  탐색을 더 많이 하게 되어 비교가 깨진다.
  난수 추출 순서도 planutil._one_pass 와 똑같이 맞췄다. 따라서
  **k=inf 는 기존 SAA 와 완전히 같은 계획이 나와야 한다** (자체 검증).

실행:  python 3-model/verify/order_limit.py           # 33건 전부
       python 3-model/verify/order_limit.py --one     # 1건만 (스모크)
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
from core.planutil import fits, assign_cranes, fcfs_sequence, score, nominal_scenario, _copy
import run_all as ra
import tasks.saa.plan as saa_mod

METRIC = "total_port_h"
EPS    = 1e-6

# 역전율 상한 (%). inf 는 제약 없음 = 기존 SAA.
LEVELS = [0.0, 1.0, 2.0, 5.0, 10.0, float("inf")]


def label(k: float) -> str:
    return "제약없음" if k == float("inf") else f"<={k:g}%"


# ── 순서 추출 ──────────────────────────────────────────────────────────────
def plan_order(inst: dict, s1: dict, scen: dict) -> dict | None:
    """한 시나리오에서의 시작 시각. 불가능하면 None."""
    r = recourse(inst, s1, scen)
    return r["start_h"] if r.get("feasible") else None


def ordered_pairs(start: dict) -> tuple[list, int]:
    """기준 순서가 '정한' 쌍만 추린다. 반환 (쌍 목록, 쌍 수).

    쌍은 (앞선 배, 뒤선 배) 로 저장하므로, 후보에서 뒤집혔는지만 보면 된다.
    """
    vids = sorted(start)
    pairs = []
    for a in range(len(vids)):
        for b in range(a + 1, len(vids)):
            i, j = vids[a], vids[b]
            d = start[i] - start[j]
            if d < -EPS:
                pairs.append((i, j))
            elif d > EPS:
                pairs.append((j, i))
            # 동시출발이면 순서를 안 정한 것 — 분모에서 뺀다
    return pairs, len(pairs)


def inversion_pct(pairs: list, n_pairs: int, start: dict) -> float:
    """기준 쌍 중 후보에서 뒤집힌 비율 (%). 후보에서 동시출발이면 안 뒤집힌 것으로 본다."""
    if n_pairs == 0:
        return 0.0
    inv = 0
    for i, j in pairs:                      # 기준: i 가 j 보다 먼저
        if start[i] - start[j] > EPS:       # 후보: j 가 먼저 -> 역전
            inv += 1
    return inv / n_pairs * 100.0


# ── 제약이 걸린 탐색 ───────────────────────────────────────────────────────
def constrained_pass(inst, scenarios, agg, iters, seed, kmax, pairs, n_pairs, nom, start):
    """planutil._one_pass 와 같은 수(move). 제약과 출발점만 다르다.

    ★ 출발점을 planutil.fcfs_sequence 가 아니라 **공식 FCFS 계획(tasks/fcfs)** 으로 둔다.
      둘은 33건 전부에서 다른 배치를 낸다 (선석 선택 규칙이 다름).
      역전 제약의 기준이 공식 FCFS 순서이므로, 출발점이 다르면 k=0 에서조차
      출발점 자체가 제약을 어겨 탐색이 한 발도 못 뗀다 (스모크에서 확인).

    반환 (계획, 목적값, 시도수, 제약탈락수).
    """
    rnd = random.Random(seed)
    F = fits(inst)
    cur = _copy(start)
    best = score(inst, cur, scenarios, agg)
    ids = [v["id"] for v in inst["vessels"]]
    tried = blocked = 0

    for _ in range(iters):
        cand = _copy(cur)
        i = rnd.choice(ids)
        src = next(b for b, s in cand["sequence"].items() if i in s)
        if rnd.random() < 0.5:                                   # 다른 선석으로
            tgt = rnd.choice(F[i])
            cand["sequence"][src].remove(i)
            pos = rnd.randint(0, len(cand["sequence"][tgt]))
            cand["sequence"][tgt].insert(pos, i)
        else:                                                    # 같은 선석 안 교환
            s = cand["sequence"][src]
            if len(s) < 2:
                continue
            p, q = rnd.sample(range(len(s)), 2)
            s[p], s[q] = s[q], s[p]
        cand["cranes"] = assign_cranes(inst, cand["sequence"])
        tried += 1

        if kmax != float("inf"):
            st_c = plan_order(inst, cand, nom)
            if st_c is None:
                blocked += 1
                continue
            if inversion_pct(pairs, n_pairs, st_c) > kmax + EPS:
                blocked += 1
                continue

        val = score(inst, cand, scenarios, agg)
        if val < best - 1e-9:
            cur, best = cand, val
    return cur, best, tried, blocked


def constrained_search(inst, scenarios, agg, iters, seed, restarts,
                       kmax, pairs, n_pairs, nom, start):
    """local_search 와 같은 재시작 규칙. 자기 목적함수 기준으로만 고른다."""
    bs1, bval, tt, bb = None, float("inf"), 0, 0
    for r in range(max(1, restarts)):
        s1, val, t, b = constrained_pass(inst, scenarios, agg, iters,
                                         seed + 1009 * r, kmax, pairs, n_pairs, nom, start)
        tt += t; bb += b
        if val < bval:
            bs1, bval = s1, val
    return bs1, bval, tt, bb


# ── 인스턴스 1건 ───────────────────────────────────────────────────────────
def berth_of(s1):
    return {vid: b for b, seq in s1["sequence"].items() for vid in seq}


def run_one(inst, reals, cfg, fcfs_plan):
    seed, iters, restarts = saa_mod._budget(cfg)
    sc  = (cfg or {}).get("scenario") or {}
    unc = (cfg or {}).get("uncertainty") or {}
    scenarios = saa_mod.saa_scenarios(
        inst,
        int(sc.get("n_scenario_saa", saa_mod._DEFAULT_K)),
        seed + saa_mod._SCENARIO_SEED_OFFSET,
        float(unc.get("workload_cv_error", saa_mod._DEFAULT_CV_ERROR)),
        float(unc.get("arrival_jitter_h", saa_mod._DEFAULT_JITTER_H)))

    nom = nominal_scenario(inst)

    s1F = fcfs_plan(inst, cfg)
    validate_stage1(inst, s1F)
    stF = plan_order(inst, s1F, nom)
    if stF is None:
        return None
    pairs, n_pairs = ordered_pairs(stF)
    bF = berth_of(s1F)

    def mean_port(s1):
        vals = []
        for real in reals:
            m = evaluate(inst, recourse(inst, s1, real))
            if not m["feasible"]:
                return None
            vals.append(m[METRIC])
        return st.mean(vals)

    def realized_inv(s1):
        """실현 60개에서의 역전율 평균. 제약은 계획 기준이므로 이건 '검산'용."""
        out = []
        for real in reals:
            sa = plan_order(inst, s1F, real)
            sc_ = plan_order(inst, s1, real)
            if sa is None or sc_ is None:
                continue
            p, n = ordered_pairs(sa)
            out.append(inversion_pct(p, n, sc_))
        return st.mean(out) if out else float("nan")

    base = mean_port(s1F)
    if base is None:
        return None

    row = {"id": inst["id"], "n": len(inst["vessels"]), "n_pairs": n_pairs,
           "fcfs": base}
    for k in LEVELS:
        s1, _, tried, blocked = constrained_search(
            inst, scenarios, saa_mod._mean, iters, seed, restarts,
            k, pairs, n_pairs, nom, s1F)
        validate_stage1(inst, s1)
        v = mean_port(s1)
        if v is None:
            return None
        stc = plan_order(inst, s1, nom)
        key = "inf" if k == float("inf") else f"{k:g}"
        row[f"port_{key}"]  = v
        row[f"inv_{key}"]   = inversion_pct(pairs, n_pairs, stc)
        row[f"rinv_{key}"]  = realized_inv(s1)
        row[f"berth_{key}"] = sum(1 for x in bF if bF[x] != berth_of(s1)[x]) / len(bF) * 100.0
        row[f"block_{key}"] = blocked / tried * 100.0 if tried else 0.0
    return row


# ── 보고 ───────────────────────────────────────────────────────────────────
def paired(rows, key):
    d = [(r["fcfs"] - r[f"port_{key}"]) / r["fcfs"] * 100.0 for r in rows]
    m = st.mean(d)
    t = m / (st.stdev(d) / len(d) ** 0.5) if len(d) > 1 and st.stdev(d) > 0 else float("nan")
    return m, t, sum(1 for v in d if v > EPS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true")
    ap.add_argument("--seed", type=int, default=None,
                    help="run.seed 를 덮어쓴다. 시드 민감도 검사용 "
                         "(탐색 시드와 SAA 시나리오 시드가 함께 바뀐다)")
    ap.add_argument("--levels", default=None,
                    help="쉼표로 구분한 역전율 상한. 예: 0,inf")
    ap.add_argument("--out", default="order_limit", help="output/<이름>.csv")
    a = ap.parse_args()

    global LEVELS
    if a.levels:
        LEVELS = [float(x) for x in a.levels.split(",")]

    cfg = ra.load_cfg()
    if a.seed is not None:
        cfg.setdefault("run", {})["seed"] = a.seed
        print(f"[시드 덮어씀] run.seed = {a.seed}")
    fcfs_plan = importlib.import_module("tasks.fcfs.plan").plan

    paths = sorted(glob.glob(str(MODEL / "instances" / "ep_*.json")))
    paths = [p for p in paths if not p.endswith(".real.json")]
    if a.one:
        paths = paths[:1]

    rows, t0 = [], time.perf_counter()
    for p in paths:
        inst  = load_instance(p)
        reals = json.loads(pathlib.Path(p.replace(".json", ".real.json")).read_text())
        reals = reals[: cfg["run"]["n_realization"]]
        r = run_one(inst, reals, cfg, fcfs_plan)
        if r is None:
            print(f"! {inst['id']} 실행 불가 — 건너뜀"); continue
        rows.append(r)
        cells = "  ".join(f"{r['port_' + ('inf' if k == float('inf') else f'{k:g}')]:7.1f}"
                          for k in LEVELS)
        print(f"  {r['id']:<30}{r['n']:>3}척  FCFS {r['fcfs']:7.1f} | {cells}", flush=True)

    if not rows:
        print("결과 없음"); return

    F = sum(r["fcfs"] for r in rows)
    print(f"\n{'='*92}\n실측 {len(rows)}건, 선박 {sum(r['n'] for r in rows)}척, "
          f"실현 {len(reals)}개  ({time.perf_counter()-t0:.0f}초)\n")
    print(f"{'역전율 상한':<12}{'총 재항시간':>12}{'절감':>10}{'평균 절감%':>11}{'t':>7}"
          f"{'이김':>8}{'실제역전%':>10}{'선석변경%':>10}{'탈락%':>8}")
    print(f"{'FCFS (기준)':<12}{F:>11.1f}h{'—':>10}{'—':>11}{'—':>7}{'—':>8}"
          f"{0.0:>9.1f}{0.0:>10.1f}{'—':>8}")
    for k in LEVELS:
        key = "inf" if k == float("inf") else f"{k:g}"
        tot = sum(r[f"port_{key}"] for r in rows)
        m, t, w = paired(rows, key)
        ri = st.mean(r[f"rinv_{key}"] for r in rows)
        bc = st.mean(r[f"berth_{key}"] for r in rows)
        bl = st.mean(r[f"block_{key}"] for r in rows)
        print(f"{label(k):<12}{tot:>11.1f}h{F-tot:>9.1f}h{m:>10.2f}%{t:>7.2f}"
              f"{w:>5}/{len(rows)}{ri:>9.1f}{bc:>10.1f}{bl:>7.1f}")

    OUT.mkdir(exist_ok=True)
    f = OUT / f"{a.out}.csv"
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
