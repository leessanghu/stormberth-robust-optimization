"""한 인스턴스에서 ①②③ 의 실제 궤적을 뽑는다 — 영상용.

simulate() 와 같은 규칙으로 돌리되, 배마다 (선석, 접안, 출항)과
**구간별 크레인 수**를 기록한다. 영상은 이 기록만 보고 그린다.

실행:  python 4-backlog/trace.py [--inst bk_NingboMuifa] [--out trace.json]
"""
from __future__ import annotations
import argparse, json, pathlib, statistics as st, sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import alloc, fcfs, search, fits, static_q, qeff, EPS   # noqa: E402


def trace(inst, plan, work, dynamic, raw=False):
    V = {v["id"]: v for v in inst["vessels"]}
    B = {b["id"]: b for b in inst["berths"]}
    rec, Q, rate = inst["recovery"], inst["cranes"]["total"], inst["cranes"]["rate_tph"]
    t0, kap, kh = rec["t_reopen_h"], rec["kappa"], rec.get("kappa_recover_h", 0.0)
    seq, w = plan["sequence"], plan["weight"]
    qmax = {i: min(V[i]["q_max"], B[b]["q_max"]) for b, s in seq.items() for i in s}
    qfix = {i: min(qmax[i], static_q(inst)) for i in qmax}
    eff = lambda t: kap + (1 - kap) * min(max((t - t0) / kh, 0.0), 1.0) if kh > 0 else kap

    ptr = {b: 0 for b in seq}; busy = {b: None for b in seq}
    rem, out, start, segs = {}, {}, {}, {i: [] for i in V}
    berth_of = {}
    t = t0
    guard = 0
    while len(out) < len(V) and guard < 50000:
        guard += 1
        ch = True
        while ch:
            ch = False
            for b, s in seq.items():
                if busy[b] is not None or ptr[b] >= len(s):
                    continue
                i = s[ptr[b]]
                if t + EPS < max(V[i]["arrival_h"], t0):
                    continue
                if not dynamic and sum(qfix[j] for j in busy.values() if j) + qfix[i] > Q:
                    continue
                busy[b] = i; rem[i] = work[i]; start[i] = t; berth_of[i] = b
                ptr[b] += 1; ch = True
        active = [i for i in busy.values() if i is not None]
        if not active:
            nxt = [max(V[s[ptr[b]]]["arrival_h"], t0) for b, s in seq.items() if ptr[b] < len(s)]
            if not nxt:
                break
            t = max(min(nxt), t + 1e-6); continue
        q = {i: qfix[i] for i in active} if not dynamic else alloc(active, w, qmax, Q)
        e = eff(t)
        dt = min(rem[i] / (qeff(q[i]) * rate * e) for i in active)
        wait = [v_ for b, s in seq.items() if ptr[b] < len(s) and busy[b] is None
                for v_ in (max(V[s[ptr[b]]]["arrival_h"], t0),) if v_ > t + EPS]
        if wait:
            dt = min(dt, min(wait) - t)
        for i in active:
            segs[i].append([t, t + dt, q[i]])     # 반올림은 영상용 출력에서만 한다
            rem[i] -= qeff(q[i]) * rate * e * dt
        t += dt
        for b, i in list(busy.items()):
            if i is not None and rem[i] <= EPS:
                out[i] = t; busy[b] = None
    ships = []
    for i in sorted(V, key=lambda x: V[x]["sched_h"]):
        if i not in out:
            continue
        if raw:
            # 점검용: 합치지도 반올림하지도 않는다. 합치면 kappa 가 다른 구간이
            # 하나로 뭉쳐 적분값이 달라지고, 반올림은 0.01h 씩 오차가 쌓인다.
            ships.append({"id": i, "b": berth_of[i], "arr": V[i]["arrival_h"],
                          "sched": V[i]["sched_h"], "w": V[i]["workload_t"],
                          "loa": V[i]["loa_m"], "start": start[i], "end": out[i],
                          "segs": [list(x) for x in segs[i]]})
            continue
        s = []                                     # 영상용: 같은 크레인 수가 이어지면 합친다
        for a, b_, qq in segs[i]:
            if s and s[-1][2] == qq and abs(s[-1][1] - a) < 1e-6:
                s[-1][1] = b_
            else:
                s.append([a, b_, qq])
        ships.append({"id": i, "b": berth_of[i], "arr": V[i]["arrival_h"],
                      "sched": V[i]["sched_h"], "w": round(V[i]["workload_t"]),
                      "loa": V[i]["loa_m"], "start": round(start[i], 2),
                      "end": round(out[i], 2), "segs": [[round(x, 2), round(y, 2), z] for x, y, z in s]})
    total = sum(out[i] - V[i]["arrival_h"] for i in V)
    if raw:
        return {"total": total, "makespan": max(out.values()), "ships": ships}
    return {"total": round(total, 1), "makespan": round(max(out.values()), 2), "ships": ships}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inst", default="bk_NingboMuifa")
    ap.add_argument("--iters", type=int, default=700)
    ap.add_argument("--restarts", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261202)
    a = ap.parse_args()

    p = HERE / "instances" / f"{a.inst}.json"
    inst = json.loads(p.read_text(encoding="utf-8"))
    nom = {v["id"]: v["workload_t"] for v in inst["vessels"]}
    p1, p2 = fcfs(inst, False), fcfs(inst, True)
    p3 = search(inst, p2, nom, a.iters, a.seed, a.restarts, False)
    res = {"m1": trace(inst, p1, nom, False), "m2": trace(inst, p2, nom, True),
           "m3": trace(inst, p3, nom, True)}
    m = inst["meta"]
    doc = {"id": inst["id"], "port": m["port"], "storm": m["storm"], "date": m["date"],
           "t_reopen": inst["recovery"]["t_reopen_h"], "horizon": inst["horizon_h"],
           "n": len(inst["vessels"]), "n_backlog": m["n_backlog"], "rho": m["rho"],
           "berths": [b["id"] for b in inst["berths"]], "Q": inst["cranes"]["total"],
           "methods": res}
    f = HERE / "output" / f"trace_{a.inst}.json"
    f.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    print(f"{inst['id']}  {m['port']} {m['storm']}  {len(inst['vessels'])}척 "
          f"백로그 {m['n_backlog']}  rho {m['rho']}  재개 {doc['t_reopen']:.0f}h")
    for k, nm in (("m1", "(1) 3기 고정"), ("m2", "(2) 동적 균등"), ("m3", "(3) 최적화")):
        r = res[k]
        cc = [s["segs"][0][2] for s in r["ships"]]
        print(f"  {nm:<14} 총재항 {r['total']:>8.1f}h  해소 {r['makespan']:>6.1f}h  "
              f"첫 크레인 수 분포 {dict(sorted({c: cc.count(c) for c in set(cc)}.items()))}")
    print(f"저장: {f}  ({f.stat().st_size//1024} KB)")


if __name__ == "__main__":
    main()
