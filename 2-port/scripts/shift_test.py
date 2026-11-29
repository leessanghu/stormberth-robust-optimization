"""노출일을 -1/0/+1 일 밀면 사건연구 계수가 얼마나 움직이나.
panel_build.py 의 로직을 그대로 베끼고, 노출 날짜에만 shift 를 준다."""
import sys, pathlib, pandas as pd, numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]   # 2-port/scripts/ -> 저장소 루트
sys.path.insert(0, str(ROOT / "2-port/scripts"))
import panel_build as pb, panel_did as pd_

d = pd.read_csv(pb.PW)
dk = d.columns[0]
d["date"] = pd.to_datetime(d[dk].str.split().str[0], format="%Y/%m/%d")
d = d[["date","portid","portname","country","portcalls_container",
       "portcalls","portcalls_tanker","import_container","export_container"]]
e0 = pd.read_csv(pb.EXP, parse_dates=["date"])
e0["portid"] = e0.port.map(pb.PORTID)
e0 = e0.explode("portid").dropna(subset=["portid"])

def build(shift):
    e = e0.copy()
    e["date"] = e["date"] + pd.Timedelta(days=shift)
    p = d.merge(e.drop(columns=["port"]), on=["portid","date"], how="left")
    p["exposed"] = p.h34.notna().astype(int)
    p[["h34","h50","h64"]] = p[["h34","h50","h64"]].fillna(0.0)
    p = p.sort_values(["portid","date"]).reset_index(drop=True)
    p["ev_time"] = np.nan; p["ep_id"] = pd.NA
    for pid, g in p.groupby("portid", sort=False):
        ex = g.loc[g.exposed == 1, "date"]
        if ex.empty: continue
        starts = [ex.iloc[0]]
        for a, b in zip(ex[:-1], ex[1:]):
            if (b - a).days > pb.GAP: starts.append(b)
        for k, s in enumerate(starts):
            w = g[(g.date >= s - pd.Timedelta(days=pb.PRE)) &
                  (g.date <= s + pd.Timedelta(days=pb.POST))]
            p.loc[w.index, "ev_time"] = (w.date - s).dt.days.to_numpy()
            p.loc[w.index, "ep_id"] = f"{pid}_{k}"
    p["ly"] = np.log1p(p.portcalls_container)
    med = p.groupby("portid").portcalls_container.transform("median")
    p["ratio"] = p.portcalls_container / med
    p["tanker_share"] = p.portcalls_tanker / p.portcalls.replace(0, np.nan)
    return p

print(f"{'shift':>6}{'에피소드':>9}{'D-1':>9}{'D+0':>9}{'D+1':>9}{'D+3':>9}")
for s in (-1, 0, 1):
    p = build(s)
    med = p.groupby("portname").portcalls_container.median()
    sub = p[p.portname.isin(med[med >= pd_.MIN_CONT].index)].copy()
    r = pd_.event_study(sub, f"s{s}").set_index("k").pct
    print(f"{s:>+6}{sub.ep_id.nunique():>9}"
          f"{r.get(-1):>+9.1f}{r.get(0):>+9.1f}{r.get(1):>+9.1f}{r.get(3):>+9.1f}")
