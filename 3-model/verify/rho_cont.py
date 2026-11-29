import re, math, json, pathlib, statistics as st
import pathlib as _pl
_HERE = _pl.Path(__file__).resolve().parent
_LOG  = _HERE / "logs"
_OUT  = _HERE.parent / "output"
_OUT.mkdir(exist_ok=True)

txt=open(_LOG / "run_36instances.txt", encoding="utf-8").read()
KEY={"FCFS":"fcfs","결정론 nominal":"nominal","SAA":"saa","로버스트":"robust","완전정보":"perfect"}
rows=[]
for b in re.split(r"^=== ",txt,flags=re.M)[1:]:
    m=re.match(r"(\S+)\s+\(선박 (\d+)척",b)
    if not m: continue
    d={}
    for line in b.splitlines():
        for k,v in KEY.items():
            if line.startswith(k):
                p=line[len(k):].split(); d[v]=float(p[0])
    if len(d)==5: rows.append((m.group(1),int(m.group(2)),d))
INST=pathlib.Path("/Users/isanghu/Desktop/stormberth-robust-optimization/3-model/instances")
def rho(n):
    f=INST/f"{n}.json"
    if not f.exists(): return None
    o=json.loads(f.read_text())
    W=sum(v["workload_t"] for v in o["vessels"])
    return (W/o["cranes"]["rate_tph"])/(o["cranes"]["total"]*(o["horizon_h"]-o["recovery"]["t_reopen_h"]))
real=[(r,rho(r[0])) for r in rows if r[0].startswith("ep_")]
real=[(r,x) for r,x in real if x is not None]

def pearson(xs,ys):
    n=len(xs); mx,my=st.mean(xs),st.mean(ys)
    sx,sy=st.stdev(xs),st.stdev(ys)
    r=sum((a-mx)*(b-my) for a,b in zip(xs,ys))/((n-1)*sx*sy)
    t=r*math.sqrt((n-2)/(1-r*r))
    return r,t
def rank(v):
    s=sorted(range(len(v)),key=lambda i:v[i]); out=[0]*len(v)
    i=0
    while i<len(s):
        j=i
        while j+1<len(s) and v[s[j+1]]==v[s[i]]: j+=1
        avg=(i+j)/2+1
        for k in range(i,j+1): out[s[k]]=avg
        i=j+1
    return out
def ols(xs,ys):
    n=len(xs); mx,my=st.mean(xs),st.mean(ys)
    sxx=sum((a-mx)**2 for a in xs); sxy=sum((a-mx)*(b-my) for a,b in zip(xs,ys))
    b1=sxy/sxx; b0=my-b1*mx
    res=[b-(b0+b1*a) for a,b in zip(xs,ys)]
    se=math.sqrt(sum(e*e for e in res)/(n-2)/sxx)
    return b0,b1,b1/se

xs=[x for _,x in real]
print(f"실제 태풍 {len(real)}건,  rho 범위 {min(xs):.2f} ~ {max(xs):.2f}, 중앙값 {st.median(xs):.2f}\n")
print("[A] 임계값 없이 — 절감률을 rho 에 회귀")
print(f"  {'방법':<9}{'Pearson r':>11}{'t':>7}{'Spearman':>10}{'기울기(%/rho)':>15}{'t':>7}")
for meth in ["nominal","robust","saa"]:
    ys=[(r[2]["fcfs"]-r[2][meth])/r[2]["fcfs"]*100 for r,_ in real]
    r_,t_=pearson(xs,ys); sr,st_=pearson(rank(xs),rank(ys))
    b0,b1,tb=ols(xs,ys)
    print(f"  {meth:<9}{r_:>11.3f}{t_:>7.2f}{sr:>10.3f}{b1:>15.1f}{tb:>7.2f}")
    if meth=="saa":
        print(f"      회귀식: 절감% = {b0:.1f} + {b1:.1f}*rho   ->  0 이 되는 지점 rho = {-b0/b1:.2f}")

print("\n[B] 임계값을 바꿔가며 — 결론이 임계값에 흔들리나")
def tt(sub,meth):
    v=[(r[2]["fcfs"]-r[2][meth])/r[2]["fcfs"]*100 for r in sub]
    if len(v)<3: return None
    m=st.mean(v); t=m/(st.stdev(v)/math.sqrt(len(v)))
    return len(v),m,t
print(f"  {'cut':>5} | {'위쪽 n':>6} {'SAA%':>7} {'t':>6} | {'아래 n':>6} {'SAA%':>7} {'t':>6} | {'아래 nominal%':>14} {'t':>6}")
for cut in [0.7,0.8,0.85,0.9,0.95,1.0,1.1]:
    hi=[r for r,x in real if x>=cut]; lo=[r for r,x in real if x<cut]
    a=tt(hi,"saa"); b=tt(lo,"saa"); c=tt(lo,"nominal")
    f=lambda z: f"{z[0]:>6} {z[1]:>7.2f} {z[2]:>6.2f}" if z else f"{'-':>6} {'-':>7} {'-':>6}"
    print(f"  {cut:>5.2f} | {f(a)} | {f(b)} | {('%14.2f %6.2f'%(c[1],c[2])) if c else '':>21}")

print("\n[C] 중앙값으로 반 가르기 (사전에 정할 수 있는 유일한 규칙)")
med=st.median(xs)
hi=[r for r,x in real if x>=med]; lo=[r for r,x in real if x<med]
for lab,sub in [(f"rho>={med:.2f}",hi),(f"rho< {med:.2f}",lo)]:
    out=[]
    for meth in ["nominal","robust","saa"]:
        n,m,t=tt(sub,meth); out.append(f"{meth} {m:+5.2f}% (t={t:+5.2f})")
    print(f"  {lab}  n={len(sub):<3} " + "  ".join(out))
