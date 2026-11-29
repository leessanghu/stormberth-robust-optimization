"""kappa 민감도 — recovery.kappa 를 바꿔가며 결론이 유지되는지 본다.

인스턴스/실현/시드는 전부 그대로 두고 kappa 만 바꾼다.
완전정보(PER_REAL)는 뺀다 — 천장일 뿐이고 실현마다 재계획이라 60배 비싸다.
"""
import sys, json, glob, pathlib, importlib, statistics as st

HERE = pathlib.Path(sys.argv[1]).resolve() / "3-model"
sys.path.insert(0, str(HERE))
from core.schema import load_instance, validate_stage1
from core.recourse import recourse
from core.evaluate import evaluate
from run_all import load_cfg

KAPPAS = [0.6, 0.75, 0.9]
METHODS = ["fcfs", "nominal", "saa", "robust"]
METRIC = "total_port_h"

cfg = load_cfg()
mods = {m: importlib.import_module(f"tasks.{m}.plan") for m in METHODS}
insts = [p for p in sorted(glob.glob(str(HERE / "instances" / "*.json")))
         if not p.endswith(".real.json") and "/ep_" in p]

out = {}
for kap in KAPPAS:
    detail = {}
    for ip in insts:
        inst = load_instance(ip)
        inst["recovery"]["kappa"] = kap          # ← 여기만 바꾼다
        reals = json.loads(pathlib.Path(ip.replace(".json", ".real.json")).read_text())
        reals = reals[: cfg["run"]["n_realization"]]
        d = {}
        for m in METHODS:
            s1 = mods[m].plan(inst, cfg)
            validate_stage1(inst, s1)
            vals = []
            for r in reals:
                mm = evaluate(inst, recourse(inst, s1, r))
                if mm["feasible"]: vals.append(mm[METRIC])
            if vals: d[m] = vals
        detail[inst["id"]] = d
    row = {}
    for m in ("nominal", "saa", "robust"):
        pcts = []
        for inst, d in detail.items():
            if m not in d or "fcfs" not in d or len(d[m]) != len(d["fcfs"]): continue
            base, v = d["fcfs"], d[m]
            pcts.append(st.mean([b - a for a, b in zip(v, base)]) / st.mean(base) * 100)
        se = st.pstdev(pcts) / (len(pcts) - 1) ** 0.5
        row[m] = (st.mean(pcts), st.mean(pcts) / se if se > 1e-12 else 0.0,
                  sum(x > 0 for x in pcts), len(pcts))
    out[kap] = row
    out[f"detail_{kap}"] = {i: {m: st.mean(v) for m, v in d.items()} for i, d in detail.items()}
    print(f"kappa={kap} 완료", flush=True)

print("\n[kappa 민감도] FCFS 대비 절감 — 인스턴스 %d개" % len(insts))
print(f"  {'kappa':>6} {'방법':<10}{'절감률':>9}{'t':>8}{'이긴 인스턴스':>13}")
for kap in KAPPAS:
    for m in ("nominal", "saa", "robust"):
        a, t, w, n = out[kap][m]
        print(f"  {kap:>6} {m:<10}{a:>8.2f}%{t:>8.2f}{w:>9}/{n}")
json.dump({str(k): v for k, v in out.items()},
          open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
