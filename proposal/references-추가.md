# 참고문헌 — 중간발표 추가분

제안서(2026-11-19) References 5건에 **아래 5건을 추가**한다.
제안서 제출 후 모형이 바뀌었는데(로버스트 단독 → SAA 중심) 인용이 따라가지 않았다.

---

## 반드시 넣어야 하는 것

### 1. SAA — 메인 결과의 근거인데 제안서에 없다

> Kleywegt, A. J., Shapiro, A., & Homem-de-Mello, T. (2002).
> The sample average approximation method for stochastic discrete optimization.
> *SIAM Journal on Optimization*, 12(2), 479–502.

**쓰는 곳.** 우리 메인 결과가 SAA다. 시나리오 K개를 뽑아 표본평균을 최소화하는
방법의 수렴성과 표본 크기 선택을 다룬 원전. `config.yaml` 의 `n_scenario_saa: 15`,
`3-model/tasks/saa/plan.py` 전체가 여기에 근거한다.

> "SAA 근거가 뭐냐"는 질문에 지금은 답할 출처가 없다. **최우선.**

### 2. Birge & Louveaux — WS / RP / EEV 용어와 부등식

> Birge, J. R., & Louveaux, F. (2011).
> *Introduction to Stochastic Programming* (2nd ed.). Springer.

**쓰는 곳.** `run_all.py` 의 `check_order()` 가 점검하는 완전정보(WS) ≤ SAA(RP)
관계, 그리고 nominal 을 EEV 자리에 놓는 비교 구조 전체.

> ⚠️ **주의 — 발표에서 틀리기 쉬운 지점.**
> 이 책의 `RP ≤ EEV` 는 (a) 각 문제를 **정확히** 풀고 (b) 계획에 쓴 **그 분포로**
> 평가할 때의 정리다. 우리는 국소탐색 휴리스틱으로 풀고, 계획에 안 쓴 실현 60개로
> 평가한다. 둘 다 아니므로 **우리 설정에서 `SAA ≤ nominal` 은 정리가 아니다.**
> 실제로 36건 중 4건 역전한다(전부 1% 미만). 버그가 아니다.
> 진짜 하한은 **완전정보 ≤ SAA** 이고 이건 36/36 성립한다.

---

## 넣으면 좋은 것

### 3. BAP/QCAP 서베이 — 문제 정의의 표준 출처

> Bierwirth, C., & Meisel, F. (2010).
> A survey of berth allocation and quay crane scheduling problems in container terminals.
> *European Journal of Operational Research*, 202(3), 615–627.

**쓰는 곳.** 선석 배치의 **이산 / 연속 / 혼합** 3분류. 우리는 1,200m 연속 안벽을
400m 구획 3개로 이산화했는데, 그게 임의 선택이 아니라 **문헌의 다수 방식**임을
보이는 근거.

### 4. 최신 리뷰 — 선석 배정 연구 현황

> Li, B., Elmi, Z., Manske, A., Jacobs, E., Lau, Y.-y., Chen, Q., & Dulebenets, M. A. (2023).
> Berth allocation and scheduling at marine container terminals: A state-of-the-art review
> of solution approaches and relevant scheduling attributes.
> *Journal of Computational Design and Engineering*, 10(4), 1707–1735.
> https://doi.org/10.1093/jcde/qwad075

**쓰는 곳.** 3분류(DBASP/CBASP/HBASP)의 최신 정리.

> ⚠️ 이건 **리뷰 논문이고 자체 수치 실험이 없다.** "혼합 배치가 가장 좋았다" 같은
> 성능 비교를 이 논문에 돌리면 안 된다. 분류 체계와 연구 현황까지만 인용할 것.

### 5. 로버스트 메타휴리스틱 리뷰 — 우리 평가 절차의 근거

> Robust Metaheuristics under Uncertainty for Berth Allocation and Quay Crane
> Assignment: A Review (2026). arXiv:2608.19214.

**쓰는 곳.** 이 리뷰가 권고하는 평가 절차가 우리가 한 것과 거의 같다 —
고정 시드, **알고리즘 간 실현 공유**, 통계 검정, 명목 인스턴스 + 섭동으로
벤치마크 생성. 방법론 절에서 "2026년 리뷰 권고 절차를 따랐다"로 쓸 수 있다.
`3-model/tasks/robust/README.md` 에 이미 링크돼 있으나 제안서 References 에는 없다.

> ⚠️ 섹션 III~VI 은 전문을 직접 확인하지 않았다. **문장을 따오려면 먼저 읽을 것.**
> 또한 이 리뷰의 인스턴스는 선박 50/100/200척이고 우리는 16~31척이다.
> 규모를 물으면 "exact 계열(Rodrigues & Agra 2021) 규모"로 포지셔닝한다.

---

## 제안서와 실제 구현이 어긋난 곳 — 발표에서 먼저 말할 것

제안서 제출 이후 바뀐 부분이다. 숨기면 질문받고, 먼저 말하면 점수가 된다.

| 항목 | 제안서 | 실제 |
|---|---|---|
| 본체 | 로버스트 단독 | **SAA 가 메인**, 로버스트는 비교군 |
| 해법 | MIP + HiGHS 솔버 | 국소탐색 휴리스틱 (`core/planutil.py`) |
| 규모 | 선박 12척, 크레인 10, 48h | 선박 16~31척, 크레인 12, 72h |
| 인스턴스 | 부산항 중심 | 아시아 12개 항만 33건 (울산 5건 제외) |
| 목적함수 | ΣD−A + λ·ΣW | `total_port_h` (λ 미도입) |

**로버스트 → SAA 전환은 변명거리가 아니다.** 제안서 §6 기대 결과에 이미
*"평균 지표에서는 결정론 모형이 robust 모형보다 나을 수도 있다. 이는 robust
optimization 의 정상적인 성질이다"* 라고 적혀 있다. **예측이 맞았고**, 거기서
한 발 더 나가 분포를 아는 경우(SAA)를 추가로 잰 것이다. 그 순서로 말할 것.

## κ 에 대한 정정 — 제안서가 과장했다

제안서 p.3 은 *"임계 초과 시간을 집계하면 폐쇄구간과 κ를 관측 기반으로 추정할 수 있다"*
고 적었다. 그러나 `2-port/README.md:209` 에는 이렇게 돼 있다.

```
크레인 저하 κ        문헌값 + 민감도    실측 불가 → 민감도 분석 대상
```

**실측된 것은 T_reopen 이고, κ 는 아니다.** 태풍 전·중·후 크레인 생산성을 실측한
동료심사 논문도 찾지 못했다. 따라서 κ 는 **가정으로 명시하고 민감도로 다룬다.**
제안서 §4 의 등급표(Weak 0.90 / Moderate 0.75 / Severe 0.60)가 곧 민감도 범위이며,
`config.yaml` 의 `kappa_range: [0.6, 0.9]` 와 일치한다.

## 아직 못 한 것 — "남은 일" 슬라이드용

- **K 수렴 곡선** (`saa/README.md` 가 핵심 분석으로 지정한 것). K=5/10/20/40 미실행.
- **λ 민감도** — 목적함수에 λ 항 자체가 아직 없다.
- **터미널 제원 PNIT 실값화** — 순서: `make_episodes.py` 의 `hash()` 버그 수정
  → 선석 3×400m 교체 → 인스턴스 재생성 → 4방법 + 시드 5개 재검증.
