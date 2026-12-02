"""MILP 하한 — 순서가 고정이라는 구조를 써서 최적해까지 푼다.

왜 전체 문제는 못 푸나
---------------------
3-model/core/milp.py 는 일반 BACAP 이라 "어느 배가 먼저냐"를 전부 이접제약으로
놓는다. 6척에서도 240초 안에 최적성을 증명하지 못한다.

여기서는 하나를 쓴다: **선석 안 순서가 sched_h 로 고정**이다 (교수님 코멘트 5).
그러면 순서를 고르는 이진변수가 통째로 사라지고, 남는 결정은 배정뿐이다.

완화하는 것은 하나
------------------
크레인 풀(동시에 12기)만 뺀다. 그 대신 모든 배가 상한 4기를 쓰고 생산성은 1.0 이다.
선석 4개, 길이 제약, 순서, 재개 시각은 전부 그대로 둔다.
실제 해는 모두 이 완화의 가능해이므로, 최적값은 **참 최적해의 하한**이다.

모형
    x[i][b] in {0,1}   배 i 를 선석 b 에
    s_i, c_i           접안·출항 시각
    sum_b x[i][b] = 1
    c_i - s_i = w_i / (4 * rate)
    s_i >= max(도착, 재개)
    s_i >= c_j - M(2 - x[i][b] - x[j][b])     모든 j<i, 모든 b   (순서는 이미 고정)
    x[i][b] = 0                                loa_i > 선석 b 길이
    min sum_i (c_i - 도착_i)

실행:  python 4-backlog/bound.py [--one] [--limit 120]
"""
from __future__ import annotations
import argparse, glob, json, pathlib, time
import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import lil_matrix

HERE = pathlib.Path(__file__).resolve().parent


def bound(inst: dict, limit: float):
    V = sorted(inst["vessels"], key=lambda v: (v["sched_h"], v["id"]))   # 고정 순서
    B = inst["berths"]
    n, nb = len(V), len(B)
    R = inst["cranes"]["rate_tph"]
    t0 = inst["recovery"]["t_reopen_h"]
    a = [max(v["arrival_h"], t0) for v in V]
    arr = [v["arrival_h"] for v in V]
    d = [v["workload_t"] / (4.0 * R) for v in V]          # 4기 전부, kappa=1.0
    M = t0 + sum(d) + max(a) + 10.0

    NX, NS, NC = 0, n * nb, n * nb + n                     # 변수 구간 시작점
    nv = n * nb + 2 * n
    rows, lo, hi = [], [], []

    def row():
        return np.zeros(nv)

    for i in range(n):                                     # 배정 1개
        r = row()
        for b in range(nb):
            r[NX + i * nb + b] = 1
        rows.append(r); lo.append(1); hi.append(1)
    for i in range(n):                                     # 처리시간
        r = row(); r[NC + i] = 1; r[NS + i] = -1
        rows.append(r); lo.append(d[i]); hi.append(d[i])
    for i in range(n):                                     # 도착·재개 이후
        r = row(); r[NS + i] = 1
        rows.append(r); lo.append(a[i]); hi.append(np.inf)
    for b in range(nb):                                    # 같은 선석이면 겹치지 않는다
        for i in range(n):
            for j in range(i):
                r = row()
                r[NS + i] = 1; r[NC + j] = -1
                r[NX + i * nb + b] = -M; r[NX + j * nb + b] = -M
                rows.append(r); lo.append(-2 * M); hi.append(np.inf)

    A = lil_matrix((len(rows), nv))
    for k, r in enumerate(rows):
        nz = np.nonzero(r)[0]
        A[k, nz] = r[nz]
    c = np.zeros(nv)
    for i in range(n):
        c[NC + i] = 1.0

    ub = np.full(nv, np.inf); lb = np.zeros(nv)
    for i in range(n):
        for b in range(nb):
            if V[i]["loa_m"] > B[b]["length_m"]:
                ub[NX + i * nb + b] = 0.0                  # 길이가 안 맞는 선석
            else:
                ub[NX + i * nb + b] = 1.0
    ub[NS:] = M

    integ = np.zeros(nv); integ[NX:NX + n * nb] = 1
    t = time.perf_counter()
    res = milp(c=c, constraints=LinearConstraint(A.tocsr(), lo, hi),
               integrality=integ, bounds=Bounds(lb, ub),
               options={"time_limit": limit, "mip_rel_gap": 0.0, "presolve": True})
    el = time.perf_counter() - t
    # ★ 하한으로 쓸 값은 res.fun 이 아니라 res.mip_dual_bound 다.
    #   res.fun 은 솔버가 찾은 **가능해**이고, 시간 제한에 걸리면 최적이 아니다.
    #   mip_dual_bound 는 분기한정이 증명한 값이라 언제 멈춰도 유효한 하한이다.
    #   최적성이 증명되면 둘이 같아진다.
    db = res.mip_dual_bound
    if db is None or db != db:
        return None, None, el, res.status, len(rows), nv
    lbv = float(db) - sum(arr)
    best = float(res.fun) - sum(arr) if res.x is not None else float("nan")
    return lbv, best, el, res.status, len(rows), nv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true")
    ap.add_argument("--limit", type=float, default=120.0)
    a = ap.parse_args()
    ps = sorted(p for p in glob.glob(str(HERE / "instances" / "bk_*.json"))
                if not p.endswith(".real.json"))
    if a.one:
        ps = ps[:1]
    tot, out = 0.0, []
    print(f"{'인스턴스':<26}{'척':>4}{'행':>7}{'열':>6}{'하한':>10}{'완화최선':>10}{'상태':>5}{'초':>7}")
    for p in ps:
        inst = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        v, best, el, stat, nr, nv = bound(inst, a.limit)
        print(f"  {inst['id']:<24}{len(inst['vessels']):>4}{nr:>7}{nv:>6}"
              f"{(v if v is not None else float('nan')):>10.1f}"
              f"{(best if best == best else float('nan')):>10.1f}{stat:>5}{el:>7.1f}", flush=True)
        if v is not None:
            tot += v; out.append((inst["id"], v, best, stat, el))
    pr = sum(1 for _, _, _, s_, _ in out if s_ == 0)
    print(f"\n하한 확보 {len(out)}/{len(ps)}건 (그중 최적성 증명 {pr}건)  하한 합계 {tot:,.1f}h")
    if out:
        f = HERE / "output" / "bound.csv"
        f.write_text("id,lb,relax_best,status,sec\n" + "\n".join(
            f"{i},{v:.2f},{b:.2f},{s},{e:.1f}" for i, v, b, s, e in out), encoding="utf-8")
        print(f"저장: {f}")


if __name__ == "__main__":
    main()
