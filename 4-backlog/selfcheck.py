"""4-backlog 자체 점검 — 결과를 믿기 전에 불변식부터 검사한다.

인스턴스와 세 방법의 해를 실제로 돌려 다음을 확인한다.
  C1 모든 배가 정확히 한 선석에 한 번
  C2 선박 길이 <= 선석 길이
  C3 배당 크레인 수가 1..min(배 상한, 선석 상한)
  C4 매 순간 크레인 합 <= 12
  C5 선석당 동시 1척
  C6 시작 >= max(도착, 재개)
  C7 작업 보존: 적분(q * rate * kappa) == 작업량
  C8 선석 안 순서가 sched_h 순 (교수님 코멘트 5)
  C9 정적 모드는 배마다 크레인 3기 고정 (12기 / 4선석), 동시 4척 이하
  C10 재항시간 = 대기 + 작업

인스턴스 자체도 본다.
  I1 백로그 선박은 sched_h < 재개 시각
  I2 선박 수 = 백로그 + 재개후, 도착 = 예정
  I3 rho 가 meta 와 일치

실행:  python 4-backlog/selfcheck.py [--n 8]
"""
from __future__ import annotations
import argparse, glob, json, pathlib, sys, statistics as st

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from compare import alloc, fcfs, search, simulate, static_q, EPS  # noqa: E402
from trace import trace                                       # noqa: E402

EPSW = 1e-4
bad: list[str] = []


def ck(cond, msg):
    if not cond:
        bad.append(msg)


def check_instance(inst):
    I = inst["id"]; m = inst["meta"]; t0 = inst["recovery"]["t_reopen_h"]
    V = inst["vessels"]; R = inst["cranes"]["rate_tph"]; Q = inst["cranes"]["total"]
    nb = sum(1 for v in V if v["sched_h"] < t0)
    ck(nb == m["n_backlog"], f"{I} I1 백로그 수 {nb} != meta {m['n_backlog']}")
    ck(len(V) == m["n_backlog"] + m["n_post"], f"{I} I2a 선박 수 불일치")
    ck(all(abs(v["arrival_h"] - v["sched_h"]) < 1e-9 for v in V), f"{I} I2b 도착 != 예정")
    rho = (sum(v["workload_t"] for v in V) / R) / (Q * (inst["horizon_h"] - t0))
    ck(abs(rho - m["rho"]) < 5e-3, f"{I} I3 rho {rho:.3f} != meta {m['rho']}")
    ck(all(v["sched_h"] <= V[k + 1]["sched_h"] + 1e-9 for k, v in enumerate(V[:-1])),
       f"{I} I4 선박이 sched_h 순으로 정렬돼 있지 않다")


def check_plan(inst, res, dynamic, tag):
    I = inst["id"] + "/" + tag
    V = {v["id"]: v for v in inst["vessels"]}
    B = {b["id"]: b for b in inst["berths"]}
    t0 = inst["recovery"]["t_reopen_h"]; R = inst["cranes"]["rate_tph"]
    Q = inst["cranes"]["total"]; kap = inst["recovery"]["kappa"]
    kh = inst["recovery"].get("kappa_recover_h", 0.0)
    eff = lambda t: kap + (1 - kap) * min(max((t - t0) / kh, 0.0), 1.0) if kh > 0 else kap

    S = res["ships"]
    ck(len(S) == len(V), f"{I} C1 완료 {len(S)} != 선박 {len(V)}")
    ck(len({s['id'] for s in S}) == len(S), f"{I} C1 중복 선박")

    ev = []                                        # (시각, +-, 선박, 크레인)
    for s in S:
        v = V[s["id"]]
        ck(v["loa_m"] <= B[s["b"]]["length_m"], f"{I} C2 {s['id']} 길이 초과")
        ck(s["start"] >= max(v["arrival_h"], t0) - 1e-6, f"{I} C6 {s['id']} 조기 접안")
        ck(s["end"] >= s["start"] - 1e-9, f"{I} C10 {s['id']} 출항<접안")
        qmax = min(v["q_max"], B[s["b"]]["q_max"])
        done = 0.0
        for a_, b_, q in s["segs"]:
            ck(1 <= q <= qmax, f"{I} C3 {s['id']} 크레인 {q} 범위 밖")
            done += q * R * eff(a_) * (b_ - a_)
            ev.append((a_, +q)); ev.append((b_, -q))
        ck(abs(done - v["workload_t"]) / v["workload_t"] < 2e-3,
           f"{I} C7 {s['id']} 작업 {done:.0f} != {v['workload_t']:.0f}")
        ck(abs(s["segs"][0][0] - s["start"]) < 1e-6 and abs(s["segs"][-1][1] - s["end"]) < 1e-6,
           f"{I} C7b {s['id']} 구간이 접안~출항을 안 덮는다")

    ev.sort()                                      # C4 매 순간 크레인 합
    cur, peak = 0, 0
    for _, dq in ev:
        cur += dq; peak = max(peak, cur)
    ck(peak <= Q, f"{I} C4 크레인 동시 {peak} > {Q}")
    if not dynamic:
        ck(peak <= Q, f"{I} C9 정적 동시 크레인 {peak}")
        mx = max(sum(1 for s in S if s["start"] <= t < s["end"] - 1e-9)
                 for t in sorted({s["start"] for s in S}))
        ck(mx <= len(B), f"{I} C9 정적인데 동시 {mx}척")
        qs = static_q(inst)
        for s in S:
            ck(all(q == qs for _, _, q in s["segs"]), f"{I} C9 정적인데 {s['id']} 크레인이 {qs}기가 아님")

    for b in B:                                    # C5 선석당 동시 1척, C8 순서
        q = sorted((s for s in S if s["b"] == b), key=lambda s: s["start"])
        for k in range(len(q) - 1):
            ck(q[k]["end"] <= q[k + 1]["start"] + 1e-6,
               f"{I} C5 {b} 겹침 {q[k]['id']}/{q[k+1]['id']}")
            ck(q[k]["sched"] <= q[k + 1]["sched"] + 1e-9,
               f"{I} C8 {b} 순서 역전 {q[k]['id']}->{q[k+1]['id']}")

    tot = sum(s["end"] - V[s["id"]]["arrival_h"] for s in S)
    wait = sum(s["start"] - V[s["id"]]["arrival_h"] for s in S)
    work = sum(s["end"] - s["start"] for s in S)
    ck(abs(tot - wait - work) < 1e-6, f"{I} C10 재항 != 대기+작업")
    return tot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--iters", type=int, default=300)
    a = ap.parse_args()
    ps = sorted(p for p in glob.glob(str(HERE / "instances" / "bk_*.json"))
                if not p.endswith(".real.json"))
    step = max(1, len(ps) // a.n)
    ps = ps[::step][:a.n]
    print(f"인스턴스 {len(ps)}건 점검\n")
    for p in ps:
        inst = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        check_instance(inst)
        nom = {v["id"]: v["workload_t"] for v in inst["vessels"]}
        p1, p2 = fcfs(inst, False), fcfs(inst, True)
        p3 = search(inst, p2, nom, a.iters, 20261202, 2, False)
        vals = []
        for pl, dyn, tag in ((p1, False, "m1"), (p2, True, "m2"), (p3, True, "m3")):
            r = trace(inst, pl, nom, dyn, raw=True)
            v = check_plan(inst, r, dyn, tag)
            # trace 와 simulate 가 같은 값을 내는가 (두 구현의 교차검증)
            s = simulate(inst, pl, nom, dyn)
            ck(abs(v - s) / s < 2e-3, f"{inst['id']}/{tag} trace {v:.1f} != simulate {s:.1f}")
            ck(abs(r["total"] - v) < 1e-4, f"{inst['id']}/{tag} total 불일치")
            vals.append(v)
        print(f"  {inst['id']:<24} m1 {vals[0]:8.1f}  m2 {vals[1]:8.1f}  m3 {vals[2]:8.1f}"
              f"   {'OK' if not bad else '!!'}")
    print()
    if bad:
        import collections, re
        def kind(b):
            m = re.search(r"\b(C\d+b?|I\d+[ab]?)\b", b)
            return m.group(1) if m else "교차검증"
        kinds = collections.Counter(kind(b) for b in bad)
        print(f"★ 위반 {len(bad)}건  종류별 {dict(sorted(kinds.items()))}")
        seen = set()
        for b in bad:
            k = kind(b)
            if k in seen:
                continue
            seen.add(k); print("   -", b)
    else:
        print("모든 불변식 통과 (C1~C10, I1~I4)")


if __name__ == "__main__":
    main()
