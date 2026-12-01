"""교수님 질문 2 — 근거2 의 '당일 기항'이 모든 항만에서 같은 날인가.

질문:
    4페이지 근거2에서, 모든 항구에 대해 당일 기항 비율이 같은 날을 기준으로 하나요?

답:
    아니다. '당일'은 달력 날짜가 아니라 그 항만이 처음 34kt 바람에 든 날이다.
    타파 2019 는 14개 항만을 때렸고 첫 노출일이 09-19 / 09-20 / 09-21 / 09-22 로
    4개로 갈린다. 근거2 표에 실린 5곳 안에서도 광양·상하이·양산은 09-21,
    고베·오사카는 09-22 다. 태풍은 북상하며 항만을 차례로 지나가므로
    달력 날짜를 맞추면 오히려 서로 다른 국면을 비교하게 된다.

기항 변화율:
    (그날 컨테이너 기항수 / 그 항만 전체기간의 일별 중앙값 - 1) x 100
    항만 규모 차이는 중앙값으로 나눠 없앤다.

실행:
    .venv/bin/python docs/Q2/tapah_d0.py
"""
import sys
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2-port" / "scripts"))

import pandas as pd
from panel_did import PANEL, MIN_CONT

STORM = "TAPAH"
# 근거2 슬라이드에 실린 항만: 패널 표기 -> 슬라이드 표기 / 슬라이드에 적힌 (당일, 이튿날)
ON_SLIDE = {
    "Gwangyang (Kwangyang)": ("광양", -83, -83),
    "Shanghai":              ("상하이", -91, -71),
    "Kobe":                  ("고베", -36, -55),
    "Osaka":                 ("오사카", -44, -44),
    "Shanghai (Yangshan)":   ("양산", -100, -17),
}


def load():
    p = pd.read_parquet(PANEL)
    med = p.groupby("portid").portcalls_container.median()
    ex = p[(p.storm == STORM) & (p.exposed == 1)]
    rows = []
    for (pid, name), g in ex.groupby(["portid", "portname"]):
        base = med[pid]
        ser = p[p.portid == pid].set_index("date").portcalls_container

        def pct(d):
            return (ser[d] / base - 1) * 100 if d in ser.index and base > 0 else float("nan")

        d_first = g.date.min()                              # 패널 정의: 첫 노출일
        d_peak = g.loc[g.h34.idxmax(), "date"]              # 비교용: 34kt 노출이 가장 긴 날
        ko, s0, s1 = ON_SLIDE.get(name, ("", None, None))
        rows.append({
            "name": name, "ko": ko, "slide0": s0, "slide1": s1,
            "base": base, "n_exp": len(g), "h34": g.h34.sum(),
            "d_first": d_first, "d_peak": d_peak,
            "p0": pct(d_first), "p1": pct(d_first + pd.Timedelta(days=1)),
            "q0": pct(d_peak),  "q1": pct(d_peak + pd.Timedelta(days=1)),
            "calls0": ser.get(d_first, float("nan")),
        })
    t = pd.DataFrame(rows).sort_values(["d_first", "name"]).reset_index(drop=True)
    t["ds"] = t.d_first.dt.strftime("%m-%d")
    return t


def f(v, w=8):
    return f"{v:>+{w}.0f}" if pd.notna(v) else f"{'-':>{w}}"


def main() -> None:
    t = load()

    print("=" * 84)
    print(f"[1] {STORM} 2019 — 항만별 '당일(D+0)'은 서로 다른 날이다")
    print("=" * 84)
    print(f"{'항만':<24}{'D+0':>7}{'평소':>6}{'당일':>6}{'당일%':>8}{'이튿날%':>9}"
          f"{'노출일':>7}{'근거2':>6}")
    for _, r in t.iterrows():
        small = "" if r.base >= MIN_CONT else "  (표본외)"
        print(f"{r['name']:<24}{r.ds:>7}{r.base:>6.0f}{r.calls0:>6.0f}"
              f"{f(r.p0)}{f(r.p1, 9)}{r.n_exp:>7}{('O' if r.ko else ''):>6}{small}")
    print(f"  평소 = 그 항만 전체기간의 일별 컨테이너 기항 중앙값")
    print(f"  % = (그날 기항수 / 평소 - 1) x 100")
    print(f"  (표본외) = 중앙값 {MIN_CONT}척 미만이라 DiD 분석 표본에서 제외되는 항만")

    print()
    print("=" * 84)
    print("[2] 첫 노출일이 몇 개로 갈리나")
    print("=" * 84)
    for d, g in t.groupby("ds"):
        print(f"  2019-{d}  항만 {len(g):>2}곳 : {', '.join(g['name'])}")
    print(f"\n  -> 항만 {len(t)}곳, 서로 다른 '당일' {t.ds.nunique()}개.")

    sl = t[t.ko != ""]
    print()
    print("=" * 84)
    print("[3] 근거2 표에 실린 5곳 — 슬라이드 수치와 대조")
    print("=" * 84)
    print(f"{'항만':<7}{'원표기':<24}{'D+0':>7}"
          f"{'당일%':>8}{'슬라이드':>9}{'이튿날%':>9}{'슬라이드':>9}")
    for _, r in sl.iterrows():
        m0 = "" if abs(r.p0 - r.slide0) < 1 else "   <- 불일치"
        print(f"{r.ko:<7}{r['name']:<24}{r.ds:>7}"
              f"{f(r.p0)}{r.slide0:>+9.0f}{f(r.p1, 9)}{r.slide1:>+9.0f}{m0}")
    print(f"\n  -> 이 5곳만 봐도 '당일'이 {sl.ds.nunique()}개로 갈린다 "
          f"(09-21 광양·상하이·양산, 09-22 고베·오사카).")

    print()
    print("=" * 84)
    print("[4] 노출일이 이틀 이상인 항만 — '첫 노출일'과 '최대 노출일'이 다르다")
    print("=" * 84)
    m = t[t.n_exp >= 2]
    print(f"{'항만':<24}{'첫 노출일':>9}{'당일%':>8}{'이튿날%':>9}"
          f"{'최대 노출일':>13}{'당일%':>8}{'이튿날%':>9}")
    for _, r in m.iterrows():
        print(f"{r['name']:<24}{r.d_first.strftime('%m-%d'):>9}"
              f"{f(r.p0)}{f(r.p1, 9)}{r.d_peak.strftime('%m-%d'):>13}"
              f"{f(r.q0)}{f(r.q1, 9)}")
    print("\n  패널은 '첫 노출일'을 D+0 으로 쓴다 (panel_build.py 의 ev_time 정의).")
    print("  광양은 09-21 에 6h, 09-22 에 18h 노출됐다. 슬라이드의 -83% / -83% 는")
    print("  첫 노출일(09-21, -100%)이 아니라 최대 노출일(09-22)을 쓴 값과 일치한다.")
    print("  나머지 4곳은 노출일이 하루뿐이라 두 정의가 같은 값을 준다.")


if __name__ == "__main__":
    main()
