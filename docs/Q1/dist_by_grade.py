"""교수님 질문 1 — IKE 등급별로 '실제 항만이 겪은 조건'을 잰다.

질문:
    4페이지 근거1에서, 이튿날 기항 비율이 왜 '중'일 때가 '강'일 때보다 낮나요?

답의 뼈대:
    IKE 는 태풍 1개당 스칼라 1개다. 같은 태풍에 맞은 항만은 전부 같은 IKE 를 받는다.
    따라서 IKE 등급은 '태풍이 얼마나 컸나'를 재지 '이 항만이 얼마나 맞았나'를 재지 않는다.
    실제로 등급이 올라갈수록 항만은 태풍에서 더 멀어지고(109 -> 244km),
    항만이 실제로 맞은 바람은 변하지 않는다(20.3 -> 20.7 m/s).
    태풍이 세진 만큼 항만이 멀어져 상쇄되는 것이다.

집계 단위:
    에피소드 1개 = 항만 1곳 x 태풍 1개.
    한 항만이 여러 태풍에 반복 등장하므로 에피소드 수 != 항만 수.
    거리는 에피소드 안에서 노출일들의 dist_min 최솟값(= 그 태풍의 최근접 거리)을 잡고,
    등급 안에서 에피소드들의 평균을 낸다.

실행:
    .venv/bin/python docs/Q1/dist_by_grade.py
"""
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2-port" / "scripts"))

import pandas as pd
from scipy import stats
from panel_did import event_study, PANEL, MIN_CONT


def episodes() -> pd.DataFrame:
    """항만 x 태풍 에피소드 표. 노출일만 모아 항만이 실제로 겪은 값을 집계한다."""
    p = pd.read_parquet(PANEL)
    med = p.groupby("portname").portcalls_container.median()
    s = p[p.portname.isin(med[med >= MIN_CONT].index)].copy()
    ep = (s[s.exposed == 1].groupby("ep_id")
            .agg(IKE=("IKE", "max"),        # 태풍당 스칼라 -> max 든 first 든 같다
                 vmax=("vmax", "max"),      # 태풍 자체의 최대풍속
                 umax=("u_max", "max"),     # 이 항만에서 실측된 최대풍속
                 dist=("dist_min", "min"),  # 이 태풍이 이 항만에 가장 가까웠던 거리
                 h34=("h34", "sum"),        # 34kt 이상 바람에 노출된 총 시간
                 port=("portname", "first"),
                 storm=("storm", "first"))
            .dropna(subset=["IKE"]))
    # 겹침 없는 3분할. panel_did [4] 는 cut[i] <= v <= cut[i+1] 이라 경계가 두 등급에
    # 모두 들어가 건수 합이 전체보다 커진다. 여기서는 qcut 으로 서로 겹치지 않게 나눈다.
    ep["grade"] = pd.qcut(ep.IKE, [0, 1 / 3, 2 / 3, 1.0], labels=["약", "중", "강"])
    return ep, s


def main() -> None:
    ep, s = episodes()
    GRADES = ["약", "중", "강"]

    print("=" * 84)
    print("[0] 집계 단위")
    print("=" * 84)
    print(f"  에피소드(항만 x 태풍) : {len(ep)}개")
    print(f"  서로 다른 항만        : {ep.port.nunique()}개")
    print(f"  서로 다른 태풍        : {ep.storm.nunique()}개")
    print(f"  항만당 평균 태풍 수   : {len(ep) / ep.port.nunique():.1f}회")
    print("  -> 한 항만이 여러 태풍에 반복 등장한다. 아래 수치는 '항만 평균'이 아니라")
    print("     에피소드들의 평균이다.")

    print()
    print("=" * 84)
    print("[1] IKE 등급별 — 그 등급에 속한 항만들이 실제로 겪은 조건 (에피소드 평균)")
    print("=" * 84)
    print(f"{'등급':<5}{'에피소드':>8}{'항만':>6}{'IKE':>8}{'태풍최대풍속':>12}"
          f"{'최근접거리':>11}{'항만실측풍속':>13}{'34kt시간':>10}{'D+0':>8}{'D+1':>8}")
    for g in GRADES:
        d = ep[ep.grade == g]
        r = event_study(s[s.ep_id.isin(d.index) | s.ev_time.isna()], g).set_index("k").pct
        print(f"{g:<5}{len(d):>8}{d.port.nunique():>6}{d.IKE.mean():>8.0f}"
              f"{d.vmax.mean():>12.0f}{d.dist.mean():>11.0f}{d.umax.mean():>13.1f}"
              f"{d.h34.mean():>10.1f}{r.get(0):>+8.1f}{r.get(1):>+8.1f}")
    print("  단위: 풍속 kt(태풍) / m-s(항만), 거리 km, 시간 h, D+0·D+1 은 %")

    print()
    print("=" * 84)
    print("[2] 등급 간 검정 (Mann-Whitney U, 양측)")
    print("=" * 84)
    print(f"{'비교':<10}{'거리(km)':>26}{'항만실측풍속(m/s)':>26}{'34kt시간(h)':>26}")
    for a, b in [("약", "중"), ("중", "강"), ("약", "강")]:
        x, y = ep[ep.grade == a], ep[ep.grade == b]
        cells = []
        for col in ("dist", "umax", "h34"):
            pv = stats.mannwhitneyu(x[col].dropna(), y[col].dropna())[1]
            cells.append(f"{x[col].mean():.1f} vs {y[col].mean():.1f} (p={pv:.3f})")
        print(f"{a+' vs '+b:<10}{cells[0]:>26}{cells[1]:>26}{cells[2]:>26}")

    print()
    print("=" * 84)
    print("[3] 항만 중복을 없애면 — 항만별 평균 거리로 축약 후 다시 집계")
    print("=" * 84)
    pp = ep.groupby(["grade", "port"], observed=True).dist.mean().reset_index()
    print(f"{'등급':<5}{'항만':>6}{'평균거리':>10}{'중앙거리':>10}")
    for g in GRADES:
        d = pp[pp.grade == g].dist
        print(f"{g:<5}{len(d):>6}{d.mean():>10.0f}{d.median():>10.0f}")
    print("  -> 단조 증가는 유지되지만 중·강 간격이 좁아진다.")
    print("     '약 vs 강' 으로 말할 것. '중 vs 강' 만 떼면 근거가 약하다.")

    print()
    print("=" * 84)
    print("[4] 같은 태풍이면 IKE 가 같다 — 그래서 항만을 구분하지 못한다")
    print("=" * 84)
    multi = ep.groupby("storm").filter(lambda d: len(d) >= 5)
    print(f"항만 5곳 이상을 때린 태풍 {multi.storm.nunique()}개")
    print(f"{'태풍':<14}{'항만수':>7}{'IKE':>8}{'34kt시간 범위':>18}{'거리 범위(km)':>18}")
    for st, d in multi.groupby("storm"):
        ik = d.IKE.unique()
        iks = f"{ik[0]:.0f}" if len(ik) == 1 else f"{ik.min():.0f}~{ik.max():.0f}"
        print(f"{st:<14}{len(d):>7}{iks:>8}"
              f"{f'{d.h34.min():.0f} ~ {d.h34.max():.0f}h':>18}"
              f"{f'{d.dist.min():.0f} ~ {d.dist.max():.0f}':>18}")


if __name__ == "__main__":
    main()
