"""백로그 인스턴스 생성 — backlog.csv 의 실측 백로그를 선박 단위로 바꾼다.

3-model/make_episodes.py 와 다른 점
-----------------------------------
저쪽은 관측 **접안** 수를 그대로 도착 수로 썼다. 그래서 폐쇄일 0척 = 도착 0척이
되어 재개 시각 대기 선박이 538척 중 9척(1.7%)뿐이었다.

여기서는 접안과 도착을 나눈다.
  · 폐쇄 기간에 도착해 기다린 배   = 백로그 (backlog.csv 의 min(결손, 서지))
  · 재개 후 평년 도착률로 오는 배  = 평상 도착

두 시각을 모두 적는다.
  sched_h   태풍이 없었다면 접안하기로 되어 있던 시각 (평년 도착률)
  arrival_h 실제 도착 시각. 지터 없음 — 도착 불확실성은 쓰지 않는다

백로그 선박은 전부 t_reopen 에 동시에 접안 가능해지므로 **도착 순서가 무의미**하다.
순서를 정하는 것은 sched_h, 곧 기존 스케줄 순서다. (교수님 코멘트 5)

터미널 제원·작업량 상수는 3-model/make_episodes.py 와 같게 두어 비교가 되게 한다.

실행:  python 4-backlog/make_instances.py
"""
from __future__ import annotations
import csv, hashlib, json, math, pathlib, random

HERE = pathlib.Path(__file__).resolve().parent
OUT  = HERE / "instances"
SRC  = HERE / "output" / "backlog.csv"

# ── 3-model 과 동일한 가정 ───────────────────────────────────────────────
W_MED    = 10297.0          # 기항당 작업량 중앙값 (t)
RATE     = 390.0            # t/h, 크레인 1기
Q_TOTAL  = 12
KAPPA    = 0.75
RHO_BASE = 0.70             # 평년 가동률
BERTHS   = [{"id": f"B{i+1}", "length_m": L, "q_max": 4}
            for i, L in enumerate([400, 400, 350, 300])]
LOA      = [200, 250, 294, 330]
CV_HET   = 1.00             # 선박 크기 이질성 — 터미널이 미리 안다
CV_ERR   = 0.20             # 작업량 예측오차 — 평가에만 쓴다
N_REAL   = 30

POST_DAYS = 4               # 재개 후 계획기간 (일)
MIN_SHIP  = 8               # 이보다 적으면 배정할 게 없다
MAX_RHO   = 1.25            # 이보다 크면 순서가 아니라 용량 문제다

ROMAN = {"Busan": "Busan", "Gwangyang (Kwangyang)": "Gwangyang", "Hong Kong": "HongKong",
         "Kaohsiung": "Kaohsiung", "Keelung": "Keelung", "Kobe": "Kobe", "Ningbo": "Ningbo",
         "Osaka": "Osaka", "Qingdao Port": "Qingdao", "Shanghai": "Shanghai",
         "Shanghai (Yangshan)": "Yangshan", "Shekou (Shenzhen)": "Shekou", "Taichung": "Taichung",
         "Tokyo": "Tokyo", "Xiamen": "Xiamen", "Yokohama": "Yokohama", "Incheon": "Incheon",
         "Hakata": "Hakata", "Kagoshima": "Kagoshima", "Kitakyushu (Wakamatsu)": "Kitakyushu",
         "Nagoya": "Nagoya", "Naha": "Naha", "Ulsan": "Ulsan"}


def key(name: str) -> int:
    """내장 hash() 는 프로세스마다 난수화된다. sha256 이라야 재현된다."""
    return int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:8], 16)


def lognorm(rnd: random.Random, cv: float) -> float:
    s = math.sqrt(math.log(1.0 + cv * cv))
    return rnd.lognormvariate(0.0, s) * math.exp(-s * s / 2.0)


def build(ep: dict, seed: int) -> dict | None:
    rnd  = random.Random(seed * 7001 + key(ep["ep"]) % 9973)
    base = float(ep["base"])
    per_ship = W_MED / RATE                               # 선박 1척당 크레인·시간
    n_day = RHO_BASE * Q_TOTAL * 24.0 / per_ship          # 평년 하루 입항 척수
    share = n_day / base                                  # 접안 1건 -> 선박 몇 척
    t0 = 24.0 * int(ep["ncl"])
    H  = t0 + 24.0 * POST_DAYS

    n_back = int(round(float(ep["backlog"]) * share))      # 폐쇄 중 도착해 기다린 배
    n_post = int(round(n_day * POST_DAYS))                 # 재개 후 평년 도착률

    sched = []
    for k in range(n_back):                                # 폐쇄 기간에 고르게
        sched.append((k + 0.5) / max(1, n_back) * t0)
    for k in range(n_post):                                # 재개 후 고르게
        sched.append(t0 + (k + 0.5) / max(1, n_post) * (H - t0))
    sched.sort()

    vessels = []
    for s in sched:
        vessels.append({"sched_h": round(s, 2), "arrival_h": round(s, 2),
                        "loa_m": rnd.choice(LOA),
                        "workload_t": round(W_MED * lognorm(rnd, CV_HET), 1),
                        "q_min": 1, "q_max": 4})
    vessels.sort(key=lambda v: v["sched_h"])
    for i, v in enumerate(vessels, 1):
        v["id"] = f"V{i:02d}"

    if len(vessels) < MIN_SHIP:
        return None
    rho = (sum(v["workload_t"] for v in vessels) / RATE) / (Q_TOTAL * (H - t0))
    if rho > MAX_RHO:
        return None

    iid = "bk_%s%s" % (ROMAN.get(ep["port"], ep["port"].replace(" ", "")),
                       ep["storm"].replace("-", "").title()[:7])
    return {
        "id": iid,
        "meta": {"port": ep["port"], "storm": ep["storm"], "date": ep["date"],
                 "base_calls": base, "n_closed": int(ep["ncl"]),
                 "deficit_calls": float(ep["deficit"]), "surge_calls": float(ep["surge"]),
                 "backlog_calls": float(ep["backlog"]), "recov": ep["recov"],
                 "peak_day": int(ep["peak_day"]), "h34": float(ep["h34"]),
                 "dist_km": float(ep["dist"]), "share": round(share, 4),
                 "n_backlog": n_back, "n_post": n_post, "rho": round(rho, 3),
                 "source": "4-backlog/backlog.py (PortWatch + 1-typhoon 노출)"},
        "berths": BERTHS,
        "cranes": {"total": Q_TOTAL, "rate_tph": RATE},
        "vessels": vessels,
        "recovery": {"t_reopen_h": t0, "kappa": KAPPA, "kappa_recover_h": 12.0},
        "horizon_h": H,
    }


def realizations(inst: dict, n: int, seed: int) -> list[dict]:
    """평가용 실현. 도착은 흔들지 않는다 — 작업량 예측오차만."""
    out = []
    for k in range(n):
        rnd = random.Random(seed * 1000 + k)
        out.append({"id": f"{inst['id']}_r{k:02d}",
                    "workload_t": {v["id"]: round(v["workload_t"] * lognorm(rnd, CV_ERR), 1)
                                   for v in inst["vessels"]}})
    return out


def main():
    eps = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    eps = [e for e in eps if float(e["backlog"]) > 0]
    OUT.mkdir(parents=True, exist_ok=True)
    made, skipped = [], []
    print(f"{'인스턴스':<26}{'척':>4}{'백로그':>7}{'재개h':>7}{'rho':>7}{'폐쇄일':>7}")
    for i, ep in enumerate(sorted(eps, key=lambda e: (e["port"], e["date"])), 1):
        inst = build(ep, 1)
        if inst is None:
            skipped.append(f"{ep['port']} {ep['storm']}")
            continue
        (OUT / f"{inst['id']}.json").write_text(
            json.dumps(inst, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / f"{inst['id']}.real.json").write_text(
            json.dumps(realizations(inst, N_REAL, i), ensure_ascii=False), encoding="utf-8")
        m = inst["meta"]
        made.append(inst)
        print(f"  {inst['id']:<24}{len(inst['vessels']):>4}{m['n_backlog']:>7}"
              f"{inst['recovery']['t_reopen_h']:>7.0f}{m['rho']:>7.2f}{m['n_closed']:>7}")
    n = sum(len(x["vessels"]) for x in made)
    b = sum(x["meta"]["n_backlog"] for x in made)
    print(f"\n인스턴스 {len(made)}건 · 선박 {n}척 · 그중 백로그 {b}척 ({b/n*100:.1f}%)")
    print(f"항만 {len({x['meta']['port'] for x in made})}개 · 태풍 {len({x['meta']['storm'] for x in made})}개")
    rs = sorted(x["meta"]["rho"] for x in made)
    print(f"rho 중앙 {rs[len(rs)//2]:.2f}  범위 {rs[0]:.2f}~{rs[-1]:.2f}")
    if skipped:
        print(f"제외 {len(skipped)}건 (선박<{MIN_SHIP} 또는 rho>{MAX_RHO}): {', '.join(skipped)}")
    print(f"저장: {OUT}")


if __name__ == "__main__":
    main()
