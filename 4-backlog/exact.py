"""소규모 인스턴스의 **진짜 최적해** — 크레인 제약까지 전부 넣은 시간분할 MILP.

bound.py 는 크레인 풀을 빼서 하한만 준다. 여기서는 빼지 않는다.
대신 시간을 토막내므로 변수가 폭발해서, 실제 규모(32~51척)는 못 푼다.
작은 인스턴스에서 최적해를 구해 **휴리스틱이 최적에서 얼마나 떨어지는지**를 잰다.

모형 (버킷 폭 DT, 버킷 수 T)
    u[i][b]    배 i 를 선석 b 에                     이진
    y[i][b][t] 버킷 t 에 배 i 가 선석 b 를 점유       이진
    st[i][t]   배 i 의 작업이 버킷 t 에 시작          이진  (연속 점유 강제)
    q[i][t]    버킷 t 에 배 i 가 쓰는 크레인 수        정수 0..4
    s_i, c_i   접안·출항 시각                        연속

    sum_b u[i][b] = 1                      배정 1개
    y[i][b][t] <= u[i][b]                  배정된 선석에서만
    sum_i y[i][b][t] <= 1                  선석당 동시 1척
    z[i][t] = sum_b y[i][b][t]
    z[i][t] - z[i][t-1] <= st[i][t],  sum_t st[i][t] <= 1     연속 점유 (선점 금지)
    z[i][t] <= st[i][t] (t=0)
    q[i][t] <= 4 z[i][t],  q[i][t] >= z[i][t]
    sum_i q[i][t] <= Q                     ★ 크레인 풀 — bound.py 가 뺀 바로 그 제약
    sum_t q[i][t] * rate * kappa_t * DT >= w_i          작업 완료
    z[i][t] = 0  (t*DT < max(도착, 재개))
    c_i >= (t+1)*DT - M(1 - z[i][t]);  s_i <= t*DT + M(1 - z[i][t])
    s_i >= c_j - M(2 - u[i][b] - u[j][b])  for j<i      순서 고정
    min sum_i (c_i - 도착_i)

실행:  python 4-backlog/exact.py --inst bk_BusanHinnamn --n 6 --dt 2
"""
from __future__ import annotations
import argparse, json, pathlib, sys, time
import gurobipy as gp
from gurobipy import GRB

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import fcfs, search, simulate    # noqa: E402


def reduce_inst(inst: dict, n: int, pad: float, kconst: bool = False) -> dict:
    """앞에서 n 척만 남기고 계획기간을 줄인다. 백로그가 먼저 오므로 앞쪽이 핵심이다.

    kconst: 생산성 kappa 를 상수로 둔다. 시뮬레이터는 kappa 를 사건 구간 시작값으로
    고정하고 MILP 는 버킷 중간값을 써서, 회복 구간(재개 후 12h)에서 두 평가가
    어긋난다. 상수로 두면 두 모형이 kappa 에 대해 정확히 같아진다."""
    d = json.loads(json.dumps(inst))
    if kconst:
        d["recovery"]["kappa_recover_h"] = 0.0
    V = sorted(d["vessels"], key=lambda v: (v["sched_h"], v["id"]))[:n]
    d["vessels"] = V
    t0 = d["recovery"]["t_reopen_h"]
    need = sum(v["workload_t"] for v in V) / (d["cranes"]["rate_tph"] * d["cranes"]["total"])
    d["horizon_h"] = t0 + need * pad
    d["id"] = f"{inst['id']}_n{n}"
    return d


def solve(inst: dict, dt: float, limit: float, log: bool):
    V = sorted(inst["vessels"], key=lambda v: (v["sched_h"], v["id"]))
    B = inst["berths"]; n, nb = len(V), len(B)
    R = inst["cranes"]["rate_tph"]; Q = inst["cranes"]["total"]
    rec = inst["recovery"]; t0 = rec["t_reopen_h"]; kap = rec["kappa"]
    kh = rec.get("kappa_recover_h", 0.0)
    H = inst["horizon_h"]
    T = int(round((H - t0) / dt))
    tt = [t0 + k * dt for k in range(T)]
    eff = [kap + (1 - kap) * min(max((x + dt / 2 - t0) / kh, 0.0), 1.0) if kh > 0 else kap
           for x in tt]
    a = [max(v["arrival_h"], t0) for v in V]
    M = H + 10.0

    m = gp.Model("exact")
    m.setParam("OutputFlag", 1 if log else 0)
    m.setParam("TimeLimit", limit)
    m.setParam("MIPGap", 0.0)

    u = m.addVars(n, nb, vtype=GRB.BINARY, name="u")
    y = m.addVars(n, nb, T, vtype=GRB.BINARY, name="y")
    stv = m.addVars(n, T, vtype=GRB.BINARY, name="st")
    q = m.addVars(n, T, vtype=GRB.INTEGER, lb=0, ub=4, name="q")
    s = m.addVars(n, lb=0, ub=M, name="s")
    c = m.addVars(n, lb=0, ub=M, name="c")

    for i in range(n):
        m.addConstr(gp.quicksum(u[i, b] for b in range(nb)) == 1)
        for b in range(nb):
            if V[i]["loa_m"] > B[b]["length_m"]:
                m.addConstr(u[i, b] == 0)
    z = {(i, k): gp.quicksum(y[i, b, k] for b in range(nb)) for i in range(n) for k in range(T)}
    for i in range(n):
        for k in range(T):
            for b in range(nb):
                m.addConstr(y[i, b, k] <= u[i, b])
            if tt[k] + 1e-9 < a[i]:
                m.addConstr(z[i, k] == 0)
            m.addConstr(q[i, k] <= 4 * z[i, k])
            m.addConstr(q[i, k] >= z[i, k])
            m.addConstr(z[i, k] - (z[i, k - 1] if k else 0) <= stv[i, k])
            m.addConstr(c[i] >= tt[k] + dt - M * (1 - z[i, k]))
            m.addConstr(s[i] <= tt[k] + M * (1 - z[i, k]))
        m.addConstr(gp.quicksum(stv[i, k] for k in range(T)) <= 1)
        m.addConstr(gp.quicksum(q[i, k] * R * eff[k] * dt for k in range(T)) >= V[i]["workload_t"])
        m.addConstr(s[i] >= a[i])
        m.addConstr(c[i] >= s[i])
    for k in range(T):
        m.addConstr(gp.quicksum(q[i, k] for i in range(n)) <= Q)
        for b in range(nb):
            m.addConstr(gp.quicksum(y[i, b, k] for i in range(n)) <= 1)
    for b in range(nb):
        for i in range(n):
            for j in range(i):
                m.addConstr(s[i] >= c[j] - M * (2 - u[i, b] - u[j, b]))

    m.setObjective(gp.quicksum(c[i] for i in range(n)), GRB.MINIMIZE)
    t = time.perf_counter()
    m.optimize()
    el = time.perf_counter() - t
    off = sum(v["arrival_h"] for v in V)
    if m.SolCount == 0:
        return None, None, el, m.Status, m.NumVars, m.NumConstrs
    return m.ObjVal - off, m.ObjBound - off, el, m.Status, m.NumVars, m.NumConstrs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inst", default="bk_BusanHinnamn")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--dt", type=float, default=2.0)
    ap.add_argument("--pad", type=float, default=2.2)
    ap.add_argument("--limit", type=float, default=300.0)
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--kconst", action="store_true")
    a = ap.parse_args()

    full = json.loads((HERE / "instances" / f"{a.inst}.json").read_text(encoding="utf-8"))
    inst = reduce_inst(full, a.n, a.pad, a.kconst)
    nom = {v["id"]: v["workload_t"] for v in inst["vessels"]}
    p1, p2 = fcfs(inst, False), fcfs(inst, True)
    p3 = search(inst, p2, nom, 700, 20261202, 4, False)
    h1 = simulate(inst, p1, nom, False)
    h3 = simulate(inst, p3, nom, True)

    opt, bnd, el, stat, nv, nc = solve(inst, a.dt, a.limit, a.log)
    print(f"\n{inst['id']}  {a.n}척  버킷 {a.dt}h × {int(round((inst['horizon_h']-inst['recovery']['t_reopen_h'])/a.dt))}"
          f"   변수 {nv:,} 제약 {nc:,}")
    if opt is None:
        print(f"  해 없음 (상태 {stat}, {el:.1f}초)"); return
    tag = "최적 증명" if stat == GRB.OPTIMAL else f"시간초과 (하한 {bnd:.1f})"
    print(f"  FCFS        {h1:8.2f}h")
    print(f"  휴리스틱     {h3:8.2f}h")
    print(f"  MILP 최적해  {opt:8.2f}h   {tag}   {el:.1f}초")
    ref = "최적해" if stat == GRB.OPTIMAL else "Gurobi 최선해(최적 아님)"
    print(f"  → {ref} 대비  휴리스틱 {(h3-opt)/opt*100:+.2f}%   FCFS {(h1-opt)/opt*100:+.2f}%")
    if stat != GRB.OPTIMAL:
        print(f"  → 증명된 하한 대비 휴리스틱 갭 최대 {(h3-bnd)/bnd*100:.1f}% "
              f"(시간분할 모형의 하한이라 근사)")


if __name__ == "__main__":
    main()
