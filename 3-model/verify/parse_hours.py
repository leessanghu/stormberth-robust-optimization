import re, sys, statistics as st
import pathlib as _pl
_HERE = _pl.Path(__file__).resolve().parent
_LOG  = _HERE / "logs"
_OUT  = _HERE.parent / "output"
_OUT.mkdir(exist_ok=True)

txt = open(_LOG / "run_36instances.txt", encoding="utf-8").read()
blocks = re.split(r"^=== ", txt, flags=re.M)[1:]
KEY = {"FCFS":"fcfs","결정론 nominal":"nominal","SAA":"saa","로버스트":"robust","완전정보":"perfect"}
rows=[]
for b in blocks:
    m = re.match(r"(\S+)\s+\(선박 (\d+)척", b)
    if not m: continue
    name, n = m.group(1), int(m.group(2))
    d={}
    for line in b.splitlines():
        for k,v in KEY.items():
            if line.startswith(k):
                parts=line[len(k):].split()
                d[v]=(float(parts[0]), float(parts[1]))
    if len(d)==5: rows.append((name,n,d))
print(f"인스턴스 {len(rows)}개, 선박 {sum(r[1] for r in rows)}척\n")
order=["fcfs","nominal","robust","saa","perfect"]
LAB={"fcfs":"FCFS","nominal":"nominal","robust":"robust","saa":"SAA","perfect":"완전정보"}
tot={k:sum(r[2][k][0] for r in rows) for k in order}
wst={k:sum(r[2][k][1] for r in rows) for k in order}
nv=sum(r[1] for r in rows)
base=tot["fcfs"]; bw=wst["fcfs"]
print(f"{'방법':<10}{'총 대기(h)':>12}{'절감(h)':>10}{'척당(h)':>9}{'척당절감':>9}{'인스턴스당':>11}{'최악총(h)':>11}{'최악절감':>9}")
for k in order:
    print(f"{LAB[k]:<10}{tot[k]:>12.1f}{base-tot[k]:>10.1f}{tot[k]/nv:>9.2f}{(base-tot[k])/nv:>9.2f}{(base-tot[k])/len(rows):>11.2f}{wst[k]:>11.1f}{bw-wst[k]:>9.1f}")
print("\n[실제 태풍 33건만]")
real=[r for r in rows if r[0].startswith("ep_")]
tr={k:sum(r[2][k][0] for r in real) for k in order}
nvr=sum(r[1] for r in real)
for k in order:
    print(f"  {LAB[k]:<10} 총 {tr[k]:>8.1f}h  절감 {tr['fcfs']-tr[k]:>7.1f}h  척당 {tr[k]/nvr:>5.2f}h  척당절감 {(tr['fcfs']-tr[k])/nvr:>5.2f}h")
print(f"  (실제 {len(real)}건, 선박 {nvr}척)")

print("\n[실제 33건 최악(worst) 합]")
wr={k:sum(r[2][k][1] for r in real) for k in order}
for k in order:
    print(f"  {LAB[k]:<10} 최악합 {wr[k]:>8.1f}h  절감 {wr['fcfs']-wr[k]:>7.1f}h  척당 {wr[k]/nvr:>5.2f}h")
print("\n[척당 절감 상위 5 - SAA]")
sa=sorted(real, key=lambda r:-(r[2]['fcfs'][0]-r[2]['saa'][0])/r[1])
for r in sa[:5]:
    print(f"  {r[0]:<34} {r[1]:>3}척  FCFS {r[2]['fcfs'][0]/r[1]:5.2f}h -> SAA {r[2]['saa'][0]/r[1]:5.2f}h  (척당 -{(r[2]['fcfs'][0]-r[2]['saa'][0])/r[1]:.2f}h, 총 -{r[2]['fcfs'][0]-r[2]['saa'][0]:.1f}h)")
print("\n[척당 악화 하위 3 - SAA]")
for r in sa[-3:]:
    print(f"  {r[0]:<34} {r[1]:>3}척  FCFS {r[2]['fcfs'][0]/r[1]:5.2f}h -> SAA {r[2]['saa'][0]/r[1]:5.2f}h  (척당 {(r[2]['saa'][0]-r[2]['fcfs'][0])/r[1]:+.2f}h)")
