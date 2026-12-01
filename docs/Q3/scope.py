"""교수님 질문 3 — 항만 1개인가, 여러 항만인가.

질문:
    결국 이 문제에서는 특정 항만 1개를 기준으로 분석을 하나요?
    아니면 여러 항만을 동시에 고려하나요?

답:
    단계마다 다르다.
    [태풍 영향 분석 / 02 Validation, 4~5페이지]
        여러 항만을 동시에. 항만 x 날짜 패널에 항만 고정효과를 넣어
        19개 항만 164개 에피소드를 한 회귀에서 추정한다.
    [스케줄링, 6~13페이지]
        항만 1개씩 독립적으로. 인스턴스 1개 = 항만 1곳 x 태풍 1개 이고,
        33개 인스턴스를 각각 따로 푼다. 항만 간 연계(환적, 선박 재배분)는 없다.
        계획 성능 평가(인스턴스별 60개 불확실성 시나리오)도 인스턴스 안에서 끝난다.

주의:
    프로젝트에 '검증'이 두 개 있다. IKE 설명력 검증(4~5페이지)과
    계획 성능 평가(11페이지)다. 섞이지 않도록 이 파일에서는 '검증'을 쓰지 않는다.

실행:
    .venv/bin/python docs/Q3/scope.py
"""
import json
import pathlib
import sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "2-port" / "scripts"))

import pandas as pd
from panel_did import PANEL, MIN_CONT

INST = ROOT / "3-model" / "instances"


def validation_scope() -> None:
    p = pd.read_parquet(PANEL)
    med = p.groupby("portname").portcalls_container.median()
    s = p[p.portname.isin(med[med >= MIN_CONT].index)]
    ep = s[s.exposed == 1].groupby("ep_id").agg(
        port=("portname", "first"), storm=("storm", "first"))
    print("=" * 70)
    print("[1] 태풍 영향 분석 / 02 Validation (4~5페이지) — 여러 항만을 동시에")
    print("=" * 70)
    print(f"  패널            : {len(s):,}행 = 항만 {s.portid.nunique()}개 x 날짜 {s.date.nunique():,}일")
    print(f"  에피소드        : {len(ep)}개 (항만 {ep.port.nunique()}개 x 태풍 {ep.storm.nunique()}개)")
    print( "  추정식          : log(1+기항수)_it = sum_k b_k*1[상대일=k] + 항만FE_i + 날짜FE_t + e_it")
    print( "  -> 항만 고정효과가 '홍콩이 부산보다 크다'를 흡수하고, 날짜 고정효과가")
    print( "     '그날 전 세계가 조용했다'를 흡수한다. 모든 항만이 한 회귀에 함께 들어간다.")
    print(f"  표준오차        : 항만 클러스터 (G={s.portid.nunique()})")


def model_scope() -> None:
    files = sorted(f for f in INST.glob("ep_*.json")
                   if not f.name.endswith(".real.json"))
    synth = sorted(f for f in INST.glob("sample_*.json")
                   if not f.name.endswith(".real.json"))
    ports, storms = Counter(), set()
    vessels, berths, cranes, horizon, reopen = 0, set(), set(), set(), set()
    for f in files:
        d = json.loads(f.read_text())
        ports[d["meta"]["port"]] += 1
        storms.add(d["meta"]["storm"])
        vessels += len(d["vessels"])
        berths.add(len(d["berths"]))
        cranes.add(d["cranes"]["total"])
        horizon.add(d["horizon_h"])
        reopen.add(d["recovery"]["t_reopen_h"])

    print()
    print("=" * 70)
    print("[2] 스케줄링 (6~13페이지) — 항만 1개씩 독립적으로")
    print("=" * 70)
    print(f"  인스턴스        : {len(files)}개 (1개 = 항만 1곳 x 태풍 1개)")
    print(f"  별도 합성 표본  : {len(synth)}개 (혼잡도 sweep 용, 실제 항만 아님)")
    print(f"  등장 항만       : {len(ports)}개   /  등장 태풍 : {len(storms)}개")
    print(f"  선박            : {vessels}척")
    print(f"  선석 / 크레인   : {sorted(berths)} / {sorted(cranes)}  (모든 인스턴스 동일)")
    print(f"  계획 구간       : {sorted(horizon)} 시간  (모든 인스턴스 동일)")
    print(f"  재개 시각       : {sorted(reopen)} 시간  (폐쇄일수에 따라 다름)")
    print()
    print(f"  {'항만':<14}{'인스턴스':>8}")
    for name, n in ports.most_common():
        print(f"  {name:<14}{n:>8}")
    print()
    print("  -> 인스턴스마다 따로 계획을 세우고, 그 인스턴스의 60개 시나리오에서 평가한다.")
    print("     한 항만의 배가 다른 항만으로 가거나, 항만끼리 선박을 나눠 갖는 제약은 없다.")
    print("     즉 '여러 항만을 동시에 최적화'하지는 않는다.")


def main() -> None:
    validation_scope()
    model_scope()
    print()
    print("=" * 70)
    print("[3] 한 줄 정리")
    print("=" * 70)
    print("  태풍 영향 분석은 여러 항만을 묶어서 (항만 19개, 한 회귀),")
    print("  스케줄링은 항만 1곳씩 따로 푼다 (인스턴스 33개, 각각 독립).")
    print("  계획 성능 평가(60개 불확실성 시나리오)도 인스턴스 안에서 끝난다.")
    print("  결과는 33개 인스턴스에 걸친 평균과 대응 t검정으로 보고한다.")


if __name__ == "__main__":
    main()
