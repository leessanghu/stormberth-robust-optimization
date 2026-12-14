"""SAA 의 이득이 '순서'에서 오나 '크레인 배분'에서 오나.

교수님 코멘트 5번: 태풍 뒤에도 기존 스케줄 순서를 지켜야 하는데
SAA 는 순서를 바꾸는 것 아니냐 — 에 숫자로 답하기 위한 실험.

  A  FCFS 배치·순서 + FCFS 크레인      = 지금의 FCFS
  B  FCFS 배치·순서 + SAA  크레인      <- 줄은 그대로, 크레인만 바꾼다
  C  SAA  배치·순서 + SAA  크레인      = 지금의 SAA

★ B 의 해석에 주의한다.
  B 는 'SAA 가 고른 크레인 수를 FCFS 배치 위에 이식'한 것이지,
  'FCFS 배치를 고정하고 크레인을 다시 최적화'한 것이 **아니다.**
  SAA 의 크레인 수는 SAA 자신의 배치를 전제로 고른 값이라, B 에서는
  전제가 다른 환경에서 평가받는다. 따라서 B 는
  **크레인만 손댔을 때 얻을 수 있는 개선의 하한**으로 읽어야 한다.
  B 가 C 에 가까우면 "순서를 안 바꿔도 된다"는 강한 증거가 되지만,
  B 가 낮다고 해서 "크레인만으로는 안 된다"는 뜻은 아니다.

같이 재는 두 지표:
  · 선석 변경 비율   A 와 다른 선석에 배정된 선박의 비율
  · 순서 역전 비율   A 에서 i 가 j 보다 먼저 시작했는데 C 에서는 뒤집힌 쌍의 비율
                     (각 실현의 **실제 시작 시각** 기준, 실현 평균)

실행:  python 3-model/verify/swap_test.py            # 33건 전부
       python 3-model/verify/swap_test.py --one      # 1건만 (스모크)
"""
from __future__ import annotations
import sys, json, glob, time, argparse, pathlib, importlib, statistics as st

HERE  = pathlib.Path(__file__).resolve().parent
MODEL = HERE.parent                      # 3-model/
OUT   = MODEL / "output"
sys.path.insert(0, str(MODEL))

from core.schema import load_instance, validate_stage1
from core.recourse import recourse
from core.evaluate import evaluate
import run_all as ra

METRIC = "total_port_h"
EPS = 1e-6


def berth_of(s1: dict) -> dict:
    """선박 -> 선석."""
    return {vid: b for b, seq in s1["sequence"].items() for vid in seq}


def starts(inst: dict, s1: dict, real: dict) -> dict | None:
    """한 실현에서의 실제 시작 시각. 불가능하면 None."""
    r = recourse(inst, s1, real)
    return r["start_h"] if r.get("feasible") else None


def inversion_rate(sa: dict, sc: dict) -> tuple[float, float]:
    """A 대비 C 의 순서 역전 비율과 동시출발 비율. 전체 선박쌍 기준."""
    vids = sorted(sa)
    inv = tie = tot = 0
    for i in range(len(vids)):
        for j in range(i + 1, len(vids)):
            a, b = vids[i], vids[j]
            da, dc = sa[a] - sa[b], sc[a] - sc[b]
            tot += 1
            if abs(da) <= EPS or abs(dc) <= EPS:
                tie += 1                      # 어느 한쪽이 동시출발 — 역전 판정 보류
            elif (da > 0) != (dc > 0):
                inv += 1
    if tot == 0:
        return 0.0, 0.0
    return inv / tot * 100.0, tie / tot * 100.0


def run(inst: dict, reals: list, cfg: dict, plans: dict) -> dict | None:
    s1A = plans["fcfs"](inst, cfg)
    validate_stage1(inst, s1A)
    s1C = plans["saa"](inst, cfg)
    validate_stage1(inst, s1C)
    # B: A 의 배치·순서 + C 의 크레인 수
    s1B = {"sequence": s1A["sequence"], "cranes": dict(s1C["cranes"])}
    validate_stage1(inst, s1B)               # 모든 선석 q_max 가 같으므로 통과해야 한다

    vals = {"A": [], "B": [], "C": []}
    invs, ties = [], []
    for real in reals:
        for key, s1 in (("A", s1A), ("B", s1B), ("C", s1C)):
            m = evaluate(inst, recourse(inst, s1, real))
            if not m["feasible"]:
                return None
            vals[key].append(m[METRIC])
        sA, sC = starts(inst, s1A, real), starts(inst, s1C, real)
        if sA and sC:
            iv, tv = inversion_rate(sA, sC)
            invs.append(iv); ties.append(tv)

    bA, bC = berth_of(s1A), berth_of(s1C)
    moved = sum(1 for v in bA if bA[v] != bC[v])
    return {
        "id": inst["id"], "n": len(inst["vessels"]),
        "A": st.mean(vals["A"]), "B": st.mean(vals["B"]), "C": st.mean(vals["C"]),
        "berth_moved_pct": moved / len(bA) * 100.0,
        "inversion_pct": st.mean(invs) if invs else float("nan"),
        "tie_pct": st.mean(ties) if ties else float("nan"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true", help="1건만 돌린다 (스모크)")
    a = ap.parse_args()

    cfg = ra.load_cfg()
    plans = {m: importlib.import_module(f"tasks.{m}.plan").plan for m in ("fcfs", "saa")}

    paths = sorted(glob.glob(str(MODEL / "instances" / "ep_*.json")))
    paths = [p for p in paths if not p.endswith(".real.json")]
    if a.one:
        paths = paths[:1]

    rows, t0 = [], time.perf_counter()
    for p in paths:
        inst  = load_instance(p)
        reals = json.loads(pathlib.Path(p.replace(".json", ".real.json")).read_text())
        reals = reals[: cfg["run"]["n_realization"]]
        r = run(inst, reals, cfg, plans)
        if r is None:
            print(f"! {inst['id']} 실행 불가 — 건너뜀"); continue
        r["reals"] = len(reals)
        rows.append(r)
        print(f"  {r['id']:<34}{r['n']:>3}척 "
              f"A {r['A']:7.1f}  B {r['B']:7.1f}  C {r['C']:7.1f}   "
              f"선석변경 {r['berth_moved_pct']:4.0f}%  역전 {r['inversion_pct']:4.1f}%")

    if not rows:
        print("결과 없음"); return

    A = sum(r["A"] for r in rows); B = sum(r["B"] for r in rows); C = sum(r["C"] for r in rows)
    print(f"\n{'='*70}\n실측 {len(rows)}건, 선박 {sum(r['n'] for r in rows)}척, "
          f"실현 {rows[0]['reals']}개  ({time.perf_counter()-t0:.0f}초)\n")
    print(f"{'':<28}{'총 재항시간':>12}{'FCFS 대비 절감':>15}{'C 대비':>10}")
    for lab, tot in (("A  FCFS (기준)", A), ("B  순서유지+SAA크레인", B), ("C  SAA (전체)", C)):
        save = A - tot
        frac = save / (A - C) * 100.0 if abs(A - C) > EPS else float("nan")
        print(f"{lab:<28}{tot:>11.1f}h{save:>13.1f}h{frac:>9.1f}%")

    def paired_t(x: str, y: str) -> tuple[float, float, int]:
        d = [(r[x] - r[y]) / r[x] * 100.0 for r in rows]
        m = st.mean(d)
        t = m / (st.stdev(d) / len(d) ** 0.5) if len(d) > 1 and st.stdev(d) > 0 else float("nan")
        return m, t, sum(1 for v in d if v > 0)

    print(f"\n{'비교':<22}{'평균 절감%':>11}{'t':>8}{'이긴 건수':>10}")
    for lab, x, y in (("A -> B  크레인만", "A", "B"), ("A -> C  전체", "A", "C"),
                      ("B -> C  순서 추가분", "B", "C")):
        m, t, w = paired_t(x, y)
        print(f"{lab:<22}{m:>10.2f}%{t:>8.2f}{w:>7}/{len(rows)}")

    mv = [r["berth_moved_pct"] for r in rows]
    iv = [r["inversion_pct"] for r in rows]
    print(f"\n[SAA 가 실제로 얼마나 바꾸나]")
    print(f"  선석 변경 비율  평균 {st.mean(mv):5.1f}%  중앙값 {st.median(mv):5.1f}%  "
          f"범위 {min(mv):.0f}~{max(mv):.0f}%")
    print(f"  순서 역전 비율  평균 {st.mean(iv):5.1f}%  중앙값 {st.median(iv):5.1f}%  "
          f"범위 {min(iv):.1f}~{max(iv):.1f}%")
    print(f"  (동시출발로 판정 보류한 쌍 평균 {st.mean(r['tie_pct'] for r in rows):.1f}%)")

    OUT.mkdir(exist_ok=True)
    import csv
    f = OUT / "swap_test.csv"
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
