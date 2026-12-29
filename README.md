# StormBerth: Post-Typhoon Berth & Quay Crane Scheduling

태풍으로 닫혔던 항만이 다시 열릴 때, 밀린 선박에 선석과 안벽크레인을 어떻게 배정할지 정하는 최적화 프로젝트다.
실제 태풍 경로와 항만 기항 데이터로 51개 사례를 만들어 FCFS와 비교했다. (팀 프로젝트, 2026)

> **EN** — Joint berth assignment and time-varying quay crane allocation for clearing vessel backlogs after typhoon closures. Across 51 port–typhoon cases (1,995 vessels) built from public data, it cuts total port time by 19.5% on average versus FCFS while keeping the original service order.

## 결과 요약

| 항목 | 결과 |
|---|---|
| 태풍 당일 컨테이너선 기항 | **−83.7%**, 사흘 뒤 +16.3%로 몰림 |
| 재개 시각에 대기 중인 선박 | 1,995척 중 **414척 (20.8%)** |
| FCFS 대비 총 재항시간 | **−19.5%** (t = 29.7), 51건 모두 개선 |
| FCFS 대비 선박당 대기시간 | **−36.6%** |
| FCFS 대비 선박 시간비용 | **−25.4%** |

절감률은 사례별 절감률의 평균이다.

## 문제 정의

| 항목 | 내용 |
|---|---|
| 결정 | 선박별 선석, 작업 중 시간별 크레인 수 (1~4기) |
| 고정 | 선석 안 처리 순서는 기존 스케줄 순서 |
| 목적 | 총 재항시간 Σ(대기 + 작업) 최소화 |
| 제약 | 선석 4개(400/400/350/300 m), 크레인 12기(기당 390 t/h), 선석 길이 ≥ 선박 길이 |
| 생산성 | 재개 직후 75%에서 시작해 12시간에 걸쳐 회복 |
| 평가 | 작업량 예측오차(CV 0.20)를 넣은 실현 30개 평균, 재개 후 96시간 |

## 방법

```
1-typhoon   태풍 경로에서 항만별 강풍(34kt) 노출시간 계산
2-port      19개 컨테이너 항만의 이벤트 스터디로 기항 감소와 반등 측정
4-backlog   접안 기록에서 백로그 복원 → 사례 51건 생성 → 배정 최적화와 비교
```

PortWatch는 도착이 아니라 접안을 센다. 폐쇄 중 도착해 기다린 배는 다음과 같이 복원했다.

```
결손   = Σ 폐쇄일   max(0, 평년 − 관측)
서지   = Σ 재개 후  max(0, 관측 − 평년)
백로그 = min(결손, 서지)
```

비교한 방법은 네 가지다.

| 방법 | 선석 | 크레인 |
|---|---|---|
| ① FCFS | 먼저 비는 곳 | 선석당 3기 고정 |
| ② FCFS + 재분배 | 먼저 비는 곳 | 접안 중인 배에 12기를 균등 재분배 |
| **③ 최적화** | **지역탐색** | **시간별 배분까지 탐색** |
| ⓪ 완전정보 | ③과 같음 | 실제 작업량을 미리 안다고 가정한 기준선 |

## 결과

### 배정 비교 (51건, 1,995척)

| 방법 | 총 재항시간 | ① 대비 평균 절감 | t | 개선된 사례 |
|---|---|---|---|---|
| ① FCFS | 40,494 h | – | – | – |
| ② FCFS + 재분배 | 37,933 h | 8.96% | 10.3 | 51/51 |
| **③ 최적화** | **32,388 h** | **19.49%** | **29.7** | **51/51** |
| ⓪ 완전정보 | 31,175 h | 22.13% | 30.6 | 51/51 |

- 한산할 때는 크레인을 옮기는 것만으로 효과가 크고, 혼잡할 때는 최적화의 효과가 크다. ② 대비 ③의 절감은 혼잡한 사례에서 15.0%, 한산한 사례에서 7.1%다.
- 최적화의 효과는 태풍 세기보다 백로그 크기와 관련이 크다 (Spearman r = 0.65).
- 작업량을 미리 다 알아도 ③보다 3.3%만 더 줄어든다.

### 대기시간과 비용

| 방법 | 선박당 대기 | 최대 대기 | 사례당 비용 |
|---|---|---|---|
| ① FCFS | 5.99 h | 18.7 h | $1,571,532 |
| ② FCFS + 재분배 | 5.71 h | 17.8 h | $1,441,440 |
| **③ 최적화** | **3.80 h** | 27.7 h | **$1,153,019** |

비용은 선박 크기별 용선료(HARPEX, 2026-12-04)에 재개 이후 체류시간을 곱한 값이다.
합계를 줄이는 목적함수라 최대 대기는 ③이 더 길다.

### 해의 품질

- 크레인 총량 제약을 뺀 MILP로 51건의 하한을 구했다. 하한 대비 ③은 +29.2%, ①은 +61.5%다. 혼잡할수록 하한이 느슨하다.
- 6척으로 줄인 문제는 Gurobi로 최적해를 증명했고, ③과의 차이는 약 1%다.
- 32~51척 규모의 최적해는 증명하지 못했다.

## 실행

저장소 루트에서 실행한다.

```bash
pip install -r requirements.txt

# 최적화 비교 (필요한 데이터가 저장소에 있다)
python 4-backlog/backlog.py --csv
python 4-backlog/make_instances.py
python 4-backlog/compare.py               # 약 12분, --noperfect 로 완전정보를 빼면 1~2분
python 4-backlog/bound.py                 # MILP 하한
python 4-backlog/selfcheck.py             # 제약 위반 검사
python 4-backlog/cost/cost_wait.py        # 대기시간과 비용
python 4-backlog/cost/crane_count.py      # 크레인 대수 민감도

# 태풍 노출과 이벤트 스터디부터 다시 계산할 때
bash 1-typhoon/scripts/download_ibtracs.sh    # 약 110MB
python 1-typhoon/scripts/exposure_daily.py
python 2-port/scripts/panel_build.py
python 2-port/scripts/panel_did.py
```

`4-backlog/exact.py`는 Gurobi가 필요하다.

## 폴더

| 폴더 | 내용 |
|---|---|
| [`1-typhoon/`](1-typhoon) | 항만별 강풍 노출시간 |
| [`2-port/`](2-port) | 항만 패널과 이벤트 스터디 |
| [`3-model/`](3-model) | 도착시간 불확실성을 다룬 초기 모형 (SAA, 로버스트). 최종 결과에는 쓰지 않는다 |
| [`4-backlog/`](4-backlog) | 최종 모형: 백로그 복원, 최적화, 하한, 비용 분석 |
| [`docs/`](docs) | 태풍과 기항 데이터의 날짜 매칭 방법 |

## 데이터

| 데이터 | 출처 | 저장소 포함 |
|---|---|---|
| 태풍 경로 | [NOAA IBTrACS v04r01](https://www.ncei.noaa.gov/products/international-best-track-archive) | 스크립트로 내려받기 |
| 일별 항만 기항 | [IMF PortWatch](https://portwatch.imf.org) | `2-port/data/` |
| 용선료 | [HARPEX](https://www.harperpetersen.com/container) | 코드에 포함 |

## 한계

- 모든 항만에 같은 가상 터미널(선석 4개, 크레인 12기)을 적용했다. 특정 터미널의 재현이 아니다.
- 선박별 예약 스케줄이 없어 평년 도착률로 만들었다.
- 도선·예선·수로 용량은 고려하지 않았다.
- 크레인 간섭은 기본 모형에 없고 [민감도 분석](4-backlog/README.md#크레인-간섭-민감도)으로만 다뤘다.
