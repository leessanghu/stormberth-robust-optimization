"""태풍 에피소드별 백로그 산출 — 접안 기록에서 '도착했으나 못 들어온 배'를 복원한다.

핵심 전제
---------
PortWatch 가 세는 것은 **접안(berthing)** 이지 **도착(arrival)** 이 아니다.
태풍 D+3 에 58척이 기록됐다면 그날 58척이 온 게 아니라, 그날 58척이 선석을
받은 것이다. 그중 상당수는 폐쇄 기간에 도착해 바다에서 기다리던 배다.
즉 관측된 접안일은 FCFS 의 **출력**이지 입력이 아니다.

그래서 3-model/make_episodes.py 처럼 접안 수를 그대로 도착 수로 쓰면
폐쇄일 0척 = 도착 0척이 되어 백로그가 사라진다 (538척 중 9척, 1.7%).

복원 규칙
---------
    결손 = SUM over 폐쇄일  max(0, 평년 - 관측)      못 들어온 접안
    서지 = SUM over 재개후  max(0, 관측 - 평년)      평년을 넘겨 들어온 접안
    백로그 = min(결손, 서지)                          실제로 돌아온 양

min 을 쓰는 이유: 결손 전부가 돌아오지는 않는다. 선사도 태풍 예보를 보고
감속·기항취소(blank sailing)를 한다. 실측 회수율은 h34 등급별로
1.00 / 0.78 / 0.50 이다. 서지로 상한을 두면 이 손실이 자동 반영된다.
평년율 x 폐쇄일수로 깔면 강한 태풍에서 백로그가 2배로 부풀려진다.

폐쇄 기간
---------
태풍 노출(h34>0)과 기항 급감(관측 <= CLOSED_R x 평년)을 **둘 다** 본다.
노출만 보면 바람이 불어도 안 멈춘 항만을 폐쇄로 치고, 급감만 보면
태풍과 무관한 공휴일·결항을 폐쇄로 친다.

실행:  python 4-backlog/backlog.py [--port 부산] [--csv]
"""
from __future__ import annotations
import argparse, pathlib, sys, warnings
import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)
import pandas as pd

HERE  = pathlib.Path(__file__).resolve().parent
ROOT  = HERE.parent
PANEL = ROOT / "2-port" / "output" / "panel.parquet"
OUT   = HERE / "output"

CALLS     = "portcalls_container"   # 컨테이너 터미널 모형이므로 컨테이너 기항만
CLOSED_R  = 0.15                    # 평년 대비 이 비율 이하 = 폐쇄
POST_WIN  = 10                      # 재개 후 관찰일 수
PRE_WIN   = 3                       # 선제 폐쇄를 거슬러 보는 최대 일수
MIN_BASE  = 8.0                     # 평년 컨테이너 기항 (척/일) 하한
BASE_WIN  = 43                      # 평년 추정 창 (중심 롤링, 일)


def load_panel() -> pd.DataFrame:
    df = pd.read_parquet(PANEL)
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values(["portname", "date"]).reset_index(drop=True)


def rolling_base(df: pd.DataFrame) -> pd.DataFrame:
    """항만별 평년 = 전후 BASE_WIN//2 일 중앙값. 태풍 영향일은 빼고 계산한다."""
    out = []
    for pn, g in df.groupby("portname", sort=False):
        g = g.set_index("date").sort_index()
        calm = g[CALLS].where(g["ev_time"].isna())        # 에피소드 창 밖만
        b = calm.rolling(f"{BASE_WIN}D", center=True, min_periods=15).median()
        g = g.assign(base=b.values)
        out.append(g.reset_index())
    return pd.concat(out, ignore_index=True)


def episodes(df: pd.DataFrame) -> list[dict]:
    rows = []
    for eid, g in df[df.ep_id.notna()].groupby("ep_id", sort=False):
        g = g.sort_values("ev_time")
        pn = g.portname.iloc[0]
        storm = g.storm.dropna().iloc[0] if g.storm.notna().any() else "?"
        v = g.set_index(g.ev_time.astype(int))
        if 0 not in v.index:
            continue
        base = float(np.nanmedian(v["base"].reindex(range(-7, 1)).dropna()))
        if not np.isfinite(base) or base < MIN_BASE:
            continue

        # ── 폐쇄 기간 ──
        # D+0(첫 34kt 노출일)에서 시작해 **앞뒤 양쪽으로** 확장한다.
        # 항만은 피항 명령으로 태풍이 닿기 전에 미리 닫는다. ev_time=0 은
        # 첫 노출일이라 그보다 늦으므로, 뒤로만 보면 결손을 과소추정한다.
        # (부산 KHANUN: D-1 에 이미 4척/평년 36 = 11% 인데 D+0 부터 세면 결손 36,
        #  D-1 을 포함하면 68 — 2배 차이)
        def shut(k):
            return k in v.index and float(v.loc[k, CALLS]) <= CLOSED_R * base
        if not shut(0):
            continue                                    # D+0 에 안 멈췄으면 에피소드 아님
        closed = [0]
        k = -1
        while shut(k) and k >= -PRE_WIN:                # 선제 폐쇄
            closed.insert(0, k); k -= 1
        k = 1
        while shut(k):                                  # 재개까지
            closed.append(k); k += 1
        ncl = len(closed)

        last = closed[-1]
        post = [k for k in range(last + 1, last + 1 + POST_WIN) if k in v.index]
        if len(post) < 5:
            continue

        deficit = sum(max(0.0, base - float(v.loc[k, CALLS])) for k in closed)
        surge   = sum(max(0.0, float(v.loc[k, CALLS]) - base) for k in post)
        backlog = min(deficit, surge)
        if backlog <= 0:
            # 폐쇄는 있는데 서지가 전혀 없다 = 결손이 영구 손실이다.
            # 풀어야 할 백로그가 없으므로 인스턴스 대상이 아니다.
            continue
        peak_k  = max(post, key=lambda k: float(v.loc[k, CALLS]))
        rows.append(dict(
            ep=eid, port=pn, storm=storm, date=str(g.date.iloc[0].date()),
            base=round(base, 1), ncl=ncl,
            calls=[int(v.loc[k, CALLS]) for k in closed + post],
            deficit=round(deficit, 1), surge=round(surge, 1),
            backlog=round(backlog, 1),
            recov=round(surge / deficit, 2) if deficit > 0 else np.nan,
            peak_day=peak_k - last, h34=round(float(g.h34.sum()), 1),
            dist=round(float(g.dist_min.min()), 0)))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port"); ap.add_argument("--csv", action="store_true")
    ap.add_argument("--one", action="store_true")
    a = ap.parse_args()

    df = rolling_base(load_panel())
    eps = episodes(df)
    if a.port:
        eps = [e for e in eps if a.port in e["port"] or e["port"] in a.port]
    if a.one:
        eps = eps[:1]
    if not eps:
        print("해당 에피소드 없음"); return

    print(f"{'에피소드':<34}{'평년':>6}{'폐쇄':>5}{'결손':>7}{'서지':>7}"
          f"{'백로그':>7}{'회수율':>7}{'정점':>5}")
    for e in sorted(eps, key=lambda x: -x["backlog"]):
        print(f"  {e['port'][:14]:<15}{e['storm'][:10]:<11}{e['date'][:7]:<8}"
              f"{e['base']:>6.1f}{e['ncl']:>5}{e['deficit']:>7.1f}{e['surge']:>7.1f}"
              f"{e['backlog']:>7.1f}{e['recov']:>7.2f}{'D+'+str(e['peak_day']):>5}")

    B = pd.DataFrame(eps)
    print(f"\n{'='*78}")
    print(f"에피소드 {len(B)}건 · 항만 {B.port.nunique()}개 · 태풍 {B.storm.nunique()}개")
    print(f"폐쇄일수   중앙 {B.ncl.median():.0f}일  평균 {B.ncl.mean():.2f}  "
          f"분포 {dict(B.ncl.value_counts().sort_index())}")
    print(f"백로그     중앙 {B.backlog.median():.1f}건  평균 {B.backlog.mean():.1f}  "
          f"최대 {B.backlog.max():.0f} ({B.loc[B.backlog.idxmax(),'port']})")
    print(f"회수율     중앙 {B.recov.median():.2f}  "
          f"100% 이상 {(B.recov>=1).sum()}/{B.recov.notna().sum()}건")
    print(f"반등 정점  중앙 D+{B.peak_day.median():.0f}  "
          f"분포 {dict(B.peak_day.value_counts().sort_index())}")
    q = B.h34.quantile([1/3, 2/3]).values
    B["등급"] = np.where(B.h34 <= q[0], "약", np.where(B.h34 <= q[1], "중", "강"))
    print("\n  등급   n   폐쇄일   결손    백로그   회수율")
    for k in ("약", "중", "강"):
        s = B[B["등급"] == k]
        if len(s):
            print(f"  {k}   {len(s):4d}{s.ncl.median():>7.0f}{s.deficit.median():>8.1f}"
                  f"{s.backlog.median():>9.1f}{s.recov.median():>9.2f}")
    if a.csv:
        OUT.mkdir(parents=True, exist_ok=True)
        f = OUT / "backlog.csv"
        B.to_csv(f, index=False, encoding="utf-8-sig")
        print(f"\n저장: {f}")


if __name__ == "__main__":
    main()
