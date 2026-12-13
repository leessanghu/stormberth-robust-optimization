"""백로그 해소 비교 — 크레인을 작업 도중에 옮길 수 있을 때 무엇이 달라지나.

네 가지를 같은 인스턴스·같은 시뮬레이터로 돌린다. 순서는 ①②③ 모두 **기존 스케줄
순서(sched_h)** 로 고정한다 (교수님 코멘트 5). ④만 그 제약을 풀어 대가를 잰다.

  ① FCFS  정적      스케줄 순서, 먼저 비는 선석, 크레인 3기 고정 (12기 / 4선석)
  ② FCFS  동적 규칙  같은 배정, 크레인은 접안 중인 배에 균등 분배
  ③ 최적화 동적      선석 배정 + 배별 크레인 가중치를 탐색
  ④ 순서까지 자유    ③ 에 선석 안 순서 교환을 더한 것 (참고선)

② - ① = 크레인을 옮길 수 있다는 것만으로 버는 값 (장비·운영 능력)
③ - ② = 그 위에서 최적화해 더 버는 값 (우리 기여)
④ - ③ = 계약 순서를 지키느라 포기하는 값

크레인 배분
-----------
① 은 선석마다 3기(= 12기 / 4선석)를 배정해 두고 움직이지 않는다. 네 선석이 모두
   돌지만, 한 선석이 비어도 그 3기는 옆 배로 못 간다.
② ③ 은 매 사건마다 접안 중인 배에 12기를 다시 나눈다 (배당 최대 4기).

실행:  python 4-backlog/compare.py [--one] [--iters N] [--beta 0.9 --noperfect]
"""
from __future__ import annotations
import argparse, csv, glob, json, math, pathlib, random, statistics as st, time

HERE = pathlib.Path(__file__).resolve().parent
INST = HERE / "instances"
OUT  = HERE / "output"
EPS  = 1e-9
# 크레인 간섭. 한 배에 q 기를 붙이면 처리율은 q * rate * BETA**(q-1).
# 1.0 이면 간섭 없음(기본, 지금까지의 모든 결과). 민감도 분석에서만 바꾼다.
BETA = 1.0


def qeff(q: int) -> float:
    return q * BETA ** (q - 1)


# ── 크레인 배분 ────────────────────────────────────────────────────────────
def alloc(active: list[str], w: dict, qmax: dict, Q: int) -> dict:
    """접안 중인 배들에 크레인 Q 기를 가중치 w 에 비례해 정수로 나눈다.

    모든 배가 최소 1기를 받고 자기 상한을 넘지 않는다. w 가 모두 같으면 균등 분배다.
    """
    k = len(active)
    if k == 0:
        return {}
    if k == 1:
        return {active[0]: min(qmax[active[0]], Q)}
    sw = sum(w[i] for i in active)
    q = {i: max(1, min(qmax[i], int(Q * w[i] / sw))) for i in active}
    tot = sum(q.values())
    hi = sorted(active, key=lambda i: (-w[i], i))
    lo = sorted(active, key=lambda i: (w[i], i))
    while tot > Q:
        for i in lo:
            if q[i] > 1:
                q[i] -= 1; tot -= 1; break
        else:
            break
    while tot < Q:
        for i in hi:
            if q[i] < qmax[i]:
                q[i] += 1; tot += 1; break
        else:
            break
    return q


# ── 2단계: 공용 복구 규칙 ──────────────────────────────────────────────────
def simulate(inst: dict, plan: dict, work: dict, dynamic: bool, detail: bool = False,
             ships: bool = False):
    """1단계 결정 + 실현 작업량 -> 총 재항시간 Sum(출항 - 도착).

    사건 구동. 구간마다 크레인 수가 일정하고, 생산성 kappa 는 구간 시작 시각으로 잡는다.
    ships=True 면 선박별 (접안 시각, 출항 시각) 두 dict 를 돌려준다 (cost/cost_wait.py).
    """
    V = {v["id"]: v for v in inst["vessels"]}
    B = {b["id"]: b for b in inst["berths"]}
    rec, Q, rate = inst["recovery"], inst["cranes"]["total"], inst["cranes"]["rate_tph"]
    t0, kap, kh = rec["t_reopen_h"], rec["kappa"], rec.get("kappa_recover_h", 0.0)
    seq, w = plan["sequence"], plan["weight"]
    qmax = {i: min(V[i]["q_max"], B[b]["q_max"]) for b, s in seq.items() for i in s}
    qfix = {i: min(qmax[i], static_q(inst)) for i in qmax}     # ① 의 고정 크레인 수

    def eff(t):
        return kap + (1.0 - kap) * min(max((t - t0) / kh, 0.0), 1.0) if kh > 0 else kap

    ptr = {b: 0 for b in seq}
    busy = {b: None for b in seq}                 # 선석에 붙어 있는 배
    rem = {}                                      # 남은 작업량
    out, started = {}, {}
    t = min(t0, min(V[i]["arrival_h"] for i in V))
    t = max(t, t0)
    guard = 0
    while len(out) < len(V):
        guard += 1
        if guard > 20000:
            if ships:
                raise RuntimeError(f"{inst['id']}: 시뮬레이션이 끝나지 않음")
            return (float("inf"),) * 3 if detail else float("inf")
        # 시작할 수 있는 배를 붙인다
        changed = True
        while changed:
            changed = False
            for b, s in seq.items():
                if busy[b] is not None or ptr[b] >= len(s):
                    continue
                i = s[ptr[b]]
                if t + EPS < max(V[i]["arrival_h"], t0):
                    continue
                if not dynamic:
                    used = sum(qfix[j] for j in busy.values() if j is not None)
                    if used + qfix[i] > Q:
                        continue
                busy[b] = i; rem[i] = work[i]; started[i] = t
                ptr[b] += 1; changed = True
        active = [i for i in busy.values() if i is not None]
        if not active:
            nxt = [max(V[s[ptr[b]]]["arrival_h"], t0) for b, s in seq.items() if ptr[b] < len(s)]
            if not nxt:
                break
            t = max(nxt and min(nxt), t + 1e-6)
            continue
        q = {i: qfix[i] for i in active} if not dynamic else alloc(active, w, qmax, Q)
        e = eff(t)
        # 다음 사건: 가장 먼저 끝나는 배, 또는 다음 도착
        dts = [rem[i] / (qeff(q[i]) * rate * e) for i in active]
        dt = min(dts)
        # 아직 **도착하지 않아서** 못 붙는 배만 다음 사건 후보다.
        # 정적일 때 크레인이 없어 막힌 배는 여기 넣으면 안 된다 — dt 가 0 으로 수렴해
        # 시간이 안 흐른다. 그 배는 앞의 배가 끝나야 풀린다.
        waiting = [w_ for b, s in seq.items() if ptr[b] < len(s) and busy[b] is None
                   for w_ in (max(V[s[ptr[b]]]["arrival_h"], t0),) if w_ > t + EPS]
        if waiting:
            dt = min(dt, min(waiting) - t)
        for i in active:
            rem[i] -= qeff(q[i]) * rate * e * dt
        t += dt
        for b, i in list(busy.items()):
            if i is not None and rem[i] <= EPS:
                out[i] = t; busy[b] = None
    if ships:
        return started, out
    tot = sum(out[i] - V[i]["arrival_h"] for i in V)
    if not detail:
        return tot
    # 재항 = 대기(도착~접안) + 작업(접안~출항). 대기가 우리가 줄이는 몫이다.
    wait = sum(started[i] - V[i]["arrival_h"] for i in V)
    return tot, wait, max(out.values())


def static_q(inst: dict) -> int:
    """① 정적 FCFS 의 선석당 고정 크레인 수 = 총 크레인 / 선석 수 (12 / 4 = 3)."""
    return inst["cranes"]["total"] // len(inst["berths"])


# ── 1단계: 계획 ────────────────────────────────────────────────────────────
def fits(inst):
    B = {b["id"]: b for b in inst["berths"]}
    return {v["id"]: [b for b in B if v["loa_m"] <= B[b]["length_m"]] for v in inst["vessels"]}


def fcfs(inst: dict, dynamic: bool) -> dict:
    """스케줄 순서대로, 가장 먼저 비는 선석에. 크레인은 상한(정적) 또는 균등(동적)."""
    V = {v["id"]: v for v in inst["vessels"]}
    B = {b["id"]: b for b in inst["berths"]}
    F, rate = fits(inst), inst["cranes"]["rate_tph"]
    free = {b: inst["recovery"]["t_reopen_h"] for b in B}
    seq = {b: [] for b in B}
    for i in sorted(V, key=lambda x: (V[x]["sched_h"], x)):
        b = min(F[i], key=lambda b: (free[b], b))
        qm = min(V[i]["q_max"], B[b]["q_max"])
        if not dynamic:
            qm = min(qm, static_q(inst))
        free[b] = max(free[b], V[i]["arrival_h"]) + V[i]["workload_t"] / (qm * rate)
        seq[b].append(i)
    return {"sequence": seq, "weight": {i: 1 for i in V}}


def resort(inst, seq):
    V = {v["id"]: v for v in inst["vessels"]}
    return {b: sorted(s, key=lambda x: (V[x]["sched_h"], x)) for b, s in seq.items()}


def search(inst, start, nominal, iters, seed, restarts, free_order):
    """선석 이동 + 크레인 가중치 변경 (+ free_order 면 순서 교환) 국소 탐색."""
    V = [v["id"] for v in inst["vessels"]]
    F = fits(inst)
    best_p, best_v = None, float("inf")
    for r in range(restarts):
        rnd = random.Random(seed + 1009 * r)
        cur = {"sequence": {b: list(s) for b, s in start["sequence"].items()},
               "weight": dict(start["weight"])}
        val = simulate(inst, cur, nominal, True)
        for _ in range(iters):
            cand = {"sequence": {b: list(s) for b, s in cur["sequence"].items()},
                    "weight": dict(cur["weight"])}
            i = rnd.choice(V)
            src = next(b for b, s in cand["sequence"].items() if i in s)
            u = rnd.random()
            if u < 0.45:                                   # 다른 선석으로
                tgt = rnd.choice(F[i])
                if tgt == src:
                    continue
                cand["sequence"][src].remove(i)
                cand["sequence"][tgt].append(i)
                cand["sequence"] = resort(inst, cand["sequence"]) if not free_order else cand["sequence"]
            elif u < 0.9 or not free_order:                # 크레인 가중치 +-1
                cand["weight"][i] = max(1, min(4, cand["weight"][i] + rnd.choice((-1, 1))))
            else:                                          # 선석 안 순서 교환 (참고선만)
                s = cand["sequence"][src]
                if len(s) < 2:
                    continue
                p, qq = rnd.sample(range(len(s)), 2)
                s[p], s[qq] = s[qq], s[p]
            v = simulate(inst, cand, nominal, True)
            if v < val - 1e-9:
                cur, val = cand, v
        if val < best_v:
            best_p, best_v = cur, val
    return best_p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--one", action="store_true")
    ap.add_argument("--iters", type=int, default=700)
    ap.add_argument("--restarts", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--noperfect", action="store_true")
    ap.add_argument("--beta", type=float, default=1.0, help="크레인 간섭 (민감도 분석용)")
    a = ap.parse_args()
    global BETA
    BETA = a.beta

    paths = sorted(p for p in glob.glob(str(INST / "bk_*.json")) if not p.endswith(".real.json"))
    if a.one:
        paths = paths[:1]
    rows, t0 = [], time.perf_counter()
    print(f"{'인스턴스':<26}{'척':>4}{'백로그':>6}{'rho':>6}"
          f"{'(1)FCFS':>10}{'(2)동적':>9}{'(3)최적':>9}{'(0)완전정보':>12}")
    for p in paths:
        inst = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        reals = json.loads(pathlib.Path(p.replace(".json", ".real.json")).read_text())
        nominal = {v["id"]: v["workload_t"] for v in inst["vessels"]}

        p1 = fcfs(inst, False)
        p2 = fcfs(inst, True)
        p3 = search(inst, p2, nominal, a.iters, a.seed, a.restarts, False)
        # (4) 는 (3) 의 해에서 출발한다. 같은 예산으로 더 넓은 공간을 뒤지면 덜 학습돼
        # (3) 보다 나쁜 해가 나오고, 그러면 '순서 제약의 대가'를 잰 것이 아니게 된다.
        # (3) 에서 출발하면 (4) 는 (3) 이상만 나올 수 있어 비교가 성립한다.
        p4 = search(inst, p3, nominal, a.iters, a.seed, a.restarts, True)

        def ev(plan, dyn):
            d = [simulate(inst, plan, r["workload_t"], dyn, True) for r in reals]
            return st.mean(x[0] for x in d), st.mean(x[1] for x in d), st.mean(x[2] for x in d)
        (v1, w1, k1), (v2, w2, k2) = ev(p1, False), ev(p2, True)
        (v3, w3, k3), (v4, w4, k4) = ev(p3, True), ev(p4, True)

        # 완전정보: 실현값을 **미리 알고** 그 실현에 맞춰 계획한다.
        # 최적해가 아니라 '같은 탐색에 선견지명만 준 것'이므로 최적성 갭이 아니다.
        if not a.noperfect:
            dp = []
            for r in reals:
                # ③ 의 해에서 출발한다. ② 에서 출발하면 같은 예산으로 덜 탐색되어
                # 닝보 MUIFA 에서 실현 30개 중 21개가 ③ 보다 나빴다 ('미리 알면 더 나빠짐').
                # ③ 에서 출발하면 ⓪ 는 그 실현에서 ③ 이상만 나올 수 있다.
                pp = search(inst, p3, r["workload_t"], a.iters, a.seed, a.restarts, False)
                dp.append(simulate(inst, pp, r["workload_t"], True, True))
            v0, w0, k0 = (st.mean(x[0] for x in dp), st.mean(x[1] for x in dp),
                          st.mean(x[2] for x in dp))
        else:
            v0, w0, k0 = float("nan"), float("nan"), float("nan")
        m = inst["meta"]
        rows.append({"id": inst["id"], "port": m["port"], "storm": m["storm"],
                     "n": len(inst["vessels"]), "backlog": m["n_backlog"], "rho": m["rho"],
                     "h34": m["h34"], "m1": v1, "m2": v2, "m3": v3, "m4": v4, "m0": v0,
                     "w1": w1, "w2": w2, "w3": w3, "w0": w0,
                     "k1": k1, "k2": k2, "k3": k3, "k0": k0})
        print(f"  {inst['id']:<24}{len(inst['vessels']):>4}{m['n_backlog']:>6}{m['rho']:>6.2f}"
              f"{v1:>10.1f}{v2:>9.1f}{v3:>9.1f}{v0:>10.1f}", flush=True)

    print(f"\n{'='*100}\n인스턴스 {len(rows)}건 · 선박 {sum(r['n'] for r in rows)}척 "
          f"({time.perf_counter()-t0:.0f}초)\n")

    def agg(k):
        """총합, 인스턴스별 평균 절감률, t, 이긴 건수 — (1) 기준."""
        tot = sum(r[k] for r in rows)
        d = [(r["m1"] - r[k]) / r["m1"] * 100.0 for r in rows]
        mu = st.mean(d); sd = st.stdev(d) if len(d) > 1 else 0.0
        t = mu / (sd / len(d) ** 0.5) if sd > 0 else float("nan")
        return tot, mu, t, sum(1 for x in d if x > 1e-6)

    lbl = {"m1": "(1) FCFS 크레인 3기 고정", "m2": "(2) FCFS 크레인 동적 균등",
           "m3": "(3) 최적화 (순서 고정)", "m4": "(4) 순서까지 자유 [참고]",
           "m0": "(0) 완전정보 [하한]"}
    print("■ 총 재항시간 = 대기 + 작업")
    print(f"{'방법':<30}{'총 재항':>11}{'vs(1)':>9}{'평균절감%':>11}{'t':>7}{'이김':>9}")
    for k in ("m1", "m2", "m3", "m4", "m0"):
        if any(r[k] != r[k] for r in rows):
            continue
        tot, mu, t, w = agg(k)
        print(f"{lbl[k]:<30}{tot:>10.1f}h{sum(r['m1'] for r in rows)-tot:>8.1f}h"
              f"{mu:>10.2f}%{t:>7.2f}{w:>6}/{len(rows)}")

    print("\n■ 기여 분해")
    for a_, b_, name in (("m1", "m2", "(2)-(1) 크레인을 옮길 수 있다는 것만으로"),
                         ("m2", "m3", "(3)-(2) 그 위에서 최적화해서"),
                         ("m3", "m0", "(3)-(0) 완전정보를 더 줬다면 [선견지명의 값]")):
        if any(r[b_] != r[b_] for r in rows):
            continue
        d = [(r[a_] - r[b_]) / r[a_] * 100.0 for r in rows]
        mu = st.mean(d); sd = st.stdev(d) if len(d) > 1 else 0.0
        t = mu / (sd / len(d) ** 0.5) if sd > 0 else float("nan")
        print(f"  {name:<44}{mu:>7.2f}%  t={t:>5.2f}  {sum(1 for v in d if v > 1e-6)}/{len(rows)}")

    OUT.mkdir(exist_ok=True)
    f = OUT / ("compare.csv" if BETA == 1.0 else f"compare_beta{BETA:.2f}.csv")
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        wtr = csv.DictWriter(fh, fieldnames=list(rows[0])); wtr.writeheader(); wtr.writerows(rows)
    print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
