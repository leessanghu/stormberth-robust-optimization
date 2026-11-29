# 노출 시작일과 PortWatch 날짜를 어떻게 맞췄나

태풍 트랙(IBTrACS)과 기항 수(PortWatch)는 **출처도 단위도 다릅니다.**
둘을 날짜로 붙이는 방식이 결과를 좌우하므로, 어디서 어떻게 붙였는지 여기 적습니다.

재현할 때 **가장 먼저 확인해야 할 문서**입니다.

---

## 두 데이터의 시간 단위

| | IBTrACS | PortWatch |
|---|---|---|
| 단위 | 태풍 1개 × 관측시점 1개 | 항만 1개 × 날짜 1개 |
| 간격 | 6시간 (00·06·12·18) | 1일 |
| 시각 | **UTC** | 날짜만 (`2022/01/17`), 시각·시간대 표기 없음 |

IBTrACS 에는 3시간 보간행이 섞여 있어 **관측시각 4개만** 남깁니다
([`ike_exposure.py`](../1-typhoon/scripts/ike_exposure.py) `load()`).

---

## 경로가 둘입니다 — 서로 다릅니다

```
IBTrACS ─┬─> exposure_daily.csv ──> panel_build.py ──> panel.parquet  [경로 A: 이중차분]
         │        (항만×날짜)          exact merge
         │
         └─> asia_port_exposure.csv ─> make_episodes.py ─> instances/ [경로 B: 모형]
                  (항만×태풍, t0)         t0 ±2일 탐색
```

**같은 날짜 매칭이 아닙니다.** 둘을 섞어 쓰면 안 됩니다.

---

## 경로 A — 이중차분 패널 (`2-port`)

### A-1. 노출을 날짜로 접는다

[`exposure_daily.py`](../1-typhoon/scripts/exposure_daily.py)

각 관측시점이 대표하는 시간은 **앞뒤 간격의 절반씩**입니다.

```python
dur = (dt.shift(-1).fillna(6.0) + dt.fillna(6.0)) / 2.0
```

그 관측의 **UTC 날짜**(`ISO_TIME.dt.date`)에 `dur` 을 적립하고,
34kt 반경 안이었던 것만 남겨 `(항만, 날짜)` 로 합칩니다.

> 같은 날 두 태풍이 겹치면 **시간은 합산, 강도는 최대**로 묶습니다
> (`storm` 은 `"힌남노+난마돌"` 처럼 이름을 잇습니다).

### A-2. 기항과 붙인다

[`panel_build.py`](../2-port/scripts/panel_build.py)

```python
p = d.merge(e, on=["portid", "date"], how="left")
p["exposed"] = p.h34.notna().astype(int)
```

**정확히 같은 날짜끼리만** 붙습니다. 보정도 이동도 없습니다.
한글 항만명 → PortWatch `portid` 는 `PORTID` 표로 연결합니다.
상하이는 `port1188`(상하이) + `port2027`(양산) **두 개**에 같은 노출이 붙습니다.

### A-3. 에피소드 시작일

노출일이 **3일(`GAP`) 이내로 이어지면 한 에피소드**로 묶고, **그 중 첫 노출일**이 시작일입니다.

```python
ev_time = 날짜 − 시작일        범위 −7 ~ +21일 (PRE, POST)
```

이 `ev_time` 이 사건연구의 가로축이고, `D+0` 은 **첫 노출일**입니다.
"상륙일"이라고 부르지만 정확히는 **34kt 바람이 그 항만에 처음 닿은 UTC 날짜**입니다.

---

## 경로 B — 모형 인스턴스 (`3-model`)

[`make_episodes.py`](../3-model/make_episodes.py)

### B-1. 기준점이 다르다

`asia_port_exposure.csv` 의 `t0` 는 **최근접 시각**입니다. 첫 노출일이 아닙니다.

```python
t0 = g.loc[int(d.argmin()), "ISO_TIME"]     # asia_ports.py:35 — 거리 최소 시점
```

후보로 들어오려면 `h34 > 0` 이고 **최근접 거리가 600km(`MAX_DIST`) 미만**이어야 합니다.

### B-2. ±2일 안에서 폐쇄일을 찾는다

```python
for k in range(-2, 3):                      # t0 −2일 ~ +2일
    day = t0.date() + timedelta(days=k)
    if calls[day] / baseline(day) <= 0.15:  # CLOSED_R
        closure = day; break
```

**먼저 걸리는 날**이 폐쇄일입니다. `t0` 자체가 아니라 **기항이 실제로 끊긴 날**이
에피소드의 기준점이 됩니다.

`baseline` 은 **전후 21일(총 43일) 중앙값**이며, 값이 15일 미만이면 결측 처리합니다.

### B-3. 그 뒤

```
closure, +1, +2  3일 창에서
  n_closed  = 평년의 15% 이하인 날 수   ->  t_reopen_h = 24h × n_closed
  peak      = 3일 중 최대 반등 배수      ->  1.30 미만이면 버림 (backlog 없음)
  base      = 3일 평균 평년              ->  20척 미만이면 버림 (배정할 게 없음)
```

---

## ⚠ 알아둘 차이 세 가지

### ① 세는 기항이 다릅니다

| 경로 | 쓰는 열 | 뜻 |
|---|---|---|
| A (이중차분) | `portcalls_container` | **컨테이너선만** |
| B (모형) | `portcalls` | **전체 선종** |

의도된 차이입니다 — A 는 컨테이너 항만 효과를 보고, B 는 터미널에 실제로 걸리는
부하를 봅니다. 다만 **두 경로의 숫자를 나란히 놓고 비교하면 안 됩니다.**

### ② 시간대 보정이 없습니다

IBTrACS 는 UTC, PortWatch 는 시간대 표기가 없습니다. **아무 보정도 하지 않았습니다.**

아시아 항만은 UTC+8~+9 이므로 **UTC 18시 관측은 현지로는 이미 다음 날**입니다.
실제로 `t0` 211건 중 **61건(29%)** 이 현지시각 기준으로는 날짜가 하루 밀립니다.

| 경로 | 영향 |
|---|---|
| B (모형) | **대부분 흡수됩니다.** `t0 ±2일` 창이 하루 오차를 덮습니다 |
| A (이중차분) | **정확히 일치하는 날짜끼리 붙으므로 흡수되지 않습니다** |

A 에서 `D−1` 계수가 −62.7% 로 큰 데에는 **실제 피항 행동과 이 하루 오차가 섞여
있을 수 있습니다.** 현재 데이터로는 둘을 분리하지 못합니다.

> 고치려면 `exposure_daily.py` 에서 항만 좌표의 경도로 현지시각을 만들어
> 날짜를 접으면 됩니다. 아직 하지 않았습니다.

### ③ 노출 기준이 엄격합니다

34kt 반경 안에 들어야 노출로 봅니다. 2021년 오마이스·찬투는 이 기준을 통과하지
못했지만 실제로 부산항을 멈췄습니다. 기준을 30kt 로 낮추거나 인접일을 포함하는
식으로 넓힐 수 있습니다.

---

## 재현 순서

```bash
# 저장소 루트에서
bash 1-typhoon/scripts/download_ibtracs.sh     # 110MB
python 2-port/scripts/download_portwatch.py

python 1-typhoon/scripts/exposure_daily.py     # 경로 A 입력
python 1-typhoon/scripts/asia_ports.py         # 경로 B 입력 (t0 포함)

python 2-port/scripts/panel_build.py           # 경로 A: 날짜 exact merge
python 2-port/scripts/panel_did.py             # 이중차분

# 경로 B 는 인스턴스를 다시 만들므로 함부로 돌리지 마세요
# python 3-model/make_episodes.py              ← 3-model/README.md 경고 먼저 읽기
```

확인할 지점:

- `exposure_daily.py` 출력의 `날짜 범위` 가 `2018-…` 부터인가 (PortWatch 보다 1년 앞)
- `panel_build.py` 가 `매핑 없어 제외:` 로 흘린 항만이 있는가 (시미즈는 PortWatch 미수집)
- `panel_build.py` 의 `노출일 N건, 에피소드 M개` 가 이전 실행과 같은가
