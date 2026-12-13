"""태풍 이후 배정의 평균 대기시간과 선박 시간비용 — ① FCFS · ② 동적 균등 · ③ 최적화.

정의 (팀 합의)
  · 시계는 **배정이 가능해진 시각**부터 잰다.
        r_i = max(도착 a_i, 재개 t_reopen)
    폐쇄 중 기다린 시간 (r_i − a_i) 은 어떤 배정을 써도 같으므로 비교에서 뺀다.
  · 대기       W_i = 접안 S_i − r_i
  · 체류       T_i = 출항 D_i − r_i          (= 대기 + 작업)
  · 비용       C_i × T_i                    (선박이 묶여 있는 시간 전체)
  · 대기비용   C_i × W_i                    (참고: 그중 대기 몫)
  · 집계: 인스턴스마다 실현 30개 평균 → 51건의 **인스턴스별 값 평균**.
          절감률도 인스턴스마다 구해 평균한다 (compare.py 와 같은 방식).

시간비용 C (USD/h) — 용선료만 쓴다
  HARPEX (Harper Petersen) 2026-12-04 클래스별 용선료 ÷ 24.
  https://www.harperpetersen.com/container
  연료·탄소는 C 의 1할 안팎이고 크기별 비율도 비슷해 절감률을 거의 바꾸지 않는다.
  `--with-fuel` 로 넣어서 차이를 직접 확인할 수 있다.

계획(①②③)과 시뮬레이터는 compare.py 의 것을 그대로 쓴다
(① 은 선석마다 크레인 3기 고정). 선박별 시각은 compare.simulate(ships=True) 로 받고,
매 실행마다 총 재항시간이 compare.simulate 와 같은지 검사한다 (다르면 중단).

실행 (저장소 루트에서):
  python 4-backlog/cost/cost_wait.py               # 약 1~2분
  python 4-backlog/cost/cost_wait.py --with-fuel   # 연료·탄소 포함 비교
"""
from __future__ import annotations
import argparse, csv, glob, json, pathlib, statistics as st, sys, time

HERE = pathlib.Path(__file__).resolve().parent
BK   = HERE.parent
sys.path.insert(0, str(BK))
import compare as CMP                                  # noqa: E402

OUT = HERE / "output"
EPS = CMP.EPS

# ── 시간비용 C ────────────────────────────────────────────────────────────
# LOA -> HARPEX 클래스 (TEU). 대략적 대응: 294 m 는 구 파나막스 최대 길이.
LOA_TEU = {200: 2500, 250: 3500, 294: 4250, 330: 8500}
# HARPEX 2026-12-04, USD/일 (Harper Petersen 웹페이지 캡처)
CHARTER_USD_DAY = {2500: 47_000, 3500: 52_000, 4250: 61_000, 8500: 83_000}

# --with-fuel 전용 (출처 미확정 값, 비교용). 연료 t/일은 2,500·8,500 TEU 값 사이를 TEU 로 선형 보간.
FUEL_T_DAY = {2500: 5.0, 8500: 12.0}
FUEL_USD_T = 600.0        # VLSFO
CO2_PER_T  = 3.114        # HFO 계수
CARBON_USD = 80.0


def fuel_t_day(teu: int) -> float:
    lo, hi = 2500, 8500
    return FUEL_T_DAY[lo] + (FUEL_T_DAY[hi] - FUEL_T_DAY[lo]) * (teu - lo) / (hi - lo)


def hourly_cost(loa: int, with_fuel: bool) -> float:
    teu = LOA_TEU[loa]
    c = CHARTER_USD_DAY[teu] / 24.0
    if with_fuel:
        f = fuel_t_day(teu)
        c += f * FUEL_USD_T / 24.0 + f * CO2_PER_T * CARBON_USD / 24.0
    return c


def metrics(inst, plan, work, dynamic, C):
    """실현 하나에서 선박별 값을 모아 인스턴스 지표로."""
    started, out = CMP.simulate(inst, plan, work, dynamic, ships=True)
    # 검산: compare.simulate 의 총 재항시간과 같아야 한다
    ref = CMP.simulate(inst, plan, work, dynamic)
    mine = sum(out[v["id"]] - v["arrival_h"] for v in inst["vessels"])
    if abs(ref - mine) > 1e-6:
        raise AssertionError(f"{inst['id']}: compare.simulate {ref} vs {mine}")
    t0 = inst["recovery"]["t_reopen_h"]
    W, T, cost, wcost, loa = [], [], 0.0, 0.0, {}
    for v in inst["vessels"]:
        i = v["id"]
        r = max(v["arrival_h"], t0)
        W.append(started[i] - r)
        T.append(out[i] - r)
        cost  += C[i] * (out[i] - r)
        wcost += C[i] * (started[i] - r)
        loa.setdefault(v["loa_m"], []).append(out[i] - r)
    return {"_loa": loa, "avg_wait_h": st.mean(W), "max_wait_h": max(W), "tot_wait_h": sum(W),
            "avg_stay_h": st.mean(T), "tot_stay_h": sum(T),
            "cost_usd": cost, "wait_cost_usd": wcost,
            "closure_h": sum(max(0.0, t0 - v["arrival_h"]) for v in inst["vessels"]),
            "ref_stay_h": ref}


def tstat(d):
    mu = st.mean(d); sd = st.stdev(d) if len(d) > 1 else 0.0
    return mu, (mu / (sd / len(d) ** 0.5) if sd > 0 else float("nan"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iters", type=int, default=700)
    ap.add_argument("--restarts", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--with-fuel", action="store_true", help="연료·탄소를 C 에 더한다 (비교용)")
    ap.add_argument("--one", action="store_true")
    a = ap.parse_args()

    paths = sorted(p for p in glob.glob(str(BK / "instances" / "bk_*.json"))
                   if not p.endswith(".real.json"))
    if a.one:
        paths = paths[:1]
    keys = ("avg_wait_h", "max_wait_h", "tot_wait_h", "avg_stay_h", "tot_stay_h",
            "cost_usd", "wait_cost_usd", "closure_h", "ref_stay_h")
    rows, t_start = [], time.perf_counter()
    LOA_ACC = {}
    for p in paths:
        inst = json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
        reals = json.loads(pathlib.Path(p.replace(".json", ".real.json")).read_text())
        nominal = {v["id"]: v["workload_t"] for v in inst["vessels"]}
        C = {v["id"]: hourly_cost(v["loa_m"], a.with_fuel) for v in inst["vessels"]}

        p1 = CMP.fcfs(inst, False)
        p2 = CMP.fcfs(inst, True)
        p3 = CMP.search(inst, p2, nominal, a.iters, a.seed, a.restarts, False)
        for name, plan, dyn in (("1_fcfs", p1, False), ("2_dynamic", p2, True), ("3_opt", p3, True)):
            ms = [metrics(inst, plan, r["workload_t"], dyn, C) for r in reals]
            for m_ in ms:                               # 선박 크기별 체류 (CSV 에는 안 넣음)
                for L, xs in m_["_loa"].items():
                    acc = LOA_ACC.setdefault((name, L), [0.0, 0])
                    acc[0] += sum(xs) / len(reals); acc[1] += len(xs) / len(reals)
            row = {"id": inst["id"], "port": inst["meta"]["port"], "storm": inst["meta"]["storm"],
                   "n": len(inst["vessels"]), "backlog": inst["meta"]["n_backlog"],
                   "rho": inst["meta"]["rho"], "method": name}
            row.update({k: st.mean(m[k] for m in ms) for k in keys})
            rows.append(row)
        print(f"  {inst['id']:<24} 완료", flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / ("cost_wait_fuel.csv" if a.with_fuel else "cost_wait.csv")
    with open(f, "w", newline="", encoding="utf-8-sig") as fh:
        wtr = csv.DictWriter(fh, fieldnames=list(rows[0])); wtr.writeheader(); wtr.writerows(rows)

    by = {}
    for r in rows:
        by.setdefault(r["id"], {})[r["method"]] = r
    ids = list(by)
    n = len(ids)
    lbl = {"1_fcfs": "① FCFS 3기 고정", "2_dynamic": "② FCFS 동적 균등", "3_opt": "③ 최적화"}

    print(f"\n{'=' * 92}\n인스턴스 {n}건 · 선박 {sum(by[i]['1_fcfs']['n'] for i in ids)}척"
          f" · C = {'용선료+연료+탄소' if a.with_fuel else '용선료만'} · {time.perf_counter() - t_start:.0f}초")
    print("값은 모두 '인스턴스별 값(실현 30개 평균)'의 51건 평균. 절감률은 인스턴스마다 ① 대비로 구해 평균.\n")
    print(f"{'방법':<16}{'선박당 대기':>10}{'최대 대기':>10}{'인스턴스 대기합':>14}"
          f"{'인스턴스 비용':>15}{'그중 대기비용':>15}")
    for m in ("1_fcfs", "2_dynamic", "3_opt"):
        g = lambda k: st.mean(by[i][m][k] for i in ids)
        print(f"{lbl[m]:<16}{g('avg_wait_h'):>9.2f}h{g('max_wait_h'):>9.1f}h{g('tot_wait_h'):>13.1f}h"
              f"{g('cost_usd'):>14,.0f}${g('wait_cost_usd'):>14,.0f}$")

    print(f"\n{'① 대비 절감 (인스턴스별 평균)':<26}{'대기':>16}{'체류(대기+작업)':>20}{'비용':>16}")
    for m in ("2_dynamic", "3_opt"):
        parts = []
        for k in ("tot_wait_h", "tot_stay_h", "cost_usd"):
            d = [(by[i]["1_fcfs"][k] - by[i][m][k]) / by[i]["1_fcfs"][k] * 100.0 for i in ids]
            mu, t = tstat(d)
            parts.append(f"{mu:>7.2f}% (t={t:5.2f})")
        wins = sum(by[i][m]["cost_usd"] < by[i]["1_fcfs"]["cost_usd"] - 1e-6 for i in ids)
        print(f"{lbl[m]:<26}" + "".join(f"{p:>18}" for p in parts) + f"   비용 이김 {wins}/{n}")
    parts = []
    for k in ("tot_wait_h", "tot_stay_h", "cost_usd"):
        d = [(by[i]["2_dynamic"][k] - by[i]["3_opt"][k]) / by[i]["2_dynamic"][k] * 100.0 for i in ids]
        mu, t = tstat(d)
        parts.append(f"{mu:>7.2f}% (t={t:5.2f})")
    wins = sum(by[i]["3_opt"]["cost_usd"] < by[i]["2_dynamic"]["cost_usd"] - 1e-6 for i in ids)
    print(f"{'③ vs ② (② 대비)':<26}" + "".join(f"{p:>18}" for p in parts) + f"   비용 이김 {wins}/{n}")

    # 대기 1시간을 체류보다 비싸게 볼 때 (화물 지연·체선 등). 계획은 그대로, 평가만 바꾼다.
    print("\n대기비용 가중 민감도  비용 = Σ C·T + x · Σ C·W   (계획은 그대로, 평가만)")
    print(f"{'x':>6}{'② vs ①':>12}{'③ vs ①':>12}{'③ vs ②':>12}{'③ 이김(vs ①)':>14}")
    for x in (0.0, 0.25, 0.5, 1.0):
        c = {i: {m: by[i][m]["cost_usd"] + x * by[i][m]["wait_cost_usd"] for m in by[i]} for i in ids}
        f21 = st.mean((c[i]["1_fcfs"] - c[i]["2_dynamic"]) / c[i]["1_fcfs"] * 100 for i in ids)
        f31 = st.mean((c[i]["1_fcfs"] - c[i]["3_opt"]) / c[i]["1_fcfs"] * 100 for i in ids)
        f32 = st.mean((c[i]["2_dynamic"] - c[i]["3_opt"]) / c[i]["2_dynamic"] * 100 for i in ids)
        w31 = sum(c[i]["3_opt"] < c[i]["1_fcfs"] - 1e-6 for i in ids)
        print(f"{x:>6.2f}{f21:>11.2f}%{f31:>11.2f}%{f32:>11.2f}%{w31:>10}/{n}")

    print("\n선박 크기별 선박당 체류 (h, 실현 평균)")
    for L in sorted({L for _, L in LOA_ACC}):
        v = {m: LOA_ACC[(m, L)][0] / LOA_ACC[(m, L)][1] for m in ("1_fcfs", "2_dynamic", "3_opt")}
        print(f"  {L:>4} m  {LOA_ACC[('1_fcfs', L)][1]:>5.0f}척   ① {v['1_fcfs']:6.2f}  ② {v['2_dynamic']:6.2f}"
              f"  ③ {v['3_opt']:6.2f}   ③ vs ① {(v['3_opt'] / v['1_fcfs'] - 1) * 100:+6.1f}%")

    clo = st.mean(by[i]["1_fcfs"]["closure_h"] for i in ids)
    print(f"\n참고: 폐쇄 중 대기(비교에서 제외, 세 방법 동일) 인스턴스 평균 {clo:.1f}h")
    print(f"저장: {f}")


if __name__ == "__main__":
    main()
