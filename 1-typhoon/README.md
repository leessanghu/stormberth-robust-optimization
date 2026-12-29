# 1-typhoon: 태풍 노출시간

IBTrACS 태풍 경로에서 각 항만이 34kt 이상 강풍에 노출된 시간(`h34`)을 계산한다.
이 값은 이벤트 스터디의 처치 변수이자 사례를 고르는 기준이다.

## 계산 방법

입력은 NOAA IBTrACS v04r01의 서태평양 파일이다. 00/06/12/18 UTC 관측만 쓴다.

1. 태풍 중심에서 항만까지의 거리와 방위각을 구한다 (하버사인).
2. 방위각으로 분면(NE/SE/SW/NW)을 정한다.
3. 거리가 그 분면의 34kt 반경(`USA_R34_*`) 이내면 노출로 본다.
4. 관측 하나가 앞뒤 간격의 절반씩, 보통 6시간을 대표한다고 보고 더한다.

같은 날 태풍 두 개가 겹치면 시간은 더하고 강도는 최댓값을 쓴다.

## 왜 IKE가 아니라 노출시간인가

IKE(통합운동에너지)는 태풍마다 값이 하나라 항만별 차이를 담지 못한다.
2019년 타파의 IKE는 모든 항만에서 398.9 TJ지만, 노출시간은 나하 54시간, 부산 24시간, 오사카 6시간이다.

사례를 세 등분해 기항 감소를 비교하면 차이가 분명하다.

| 기준 | 시점 | 하위 | 중위 | 상위 |
|---|---|---|---|---|
| **노출시간** | 당일 | −75.8% | −85.3% | **−89.7%** |
| **노출시간** | 이튿날 | +0.6% | −27.4% | **−74.5%** |
| IKE | 당일 | −83.6% | −84.2% | −83.5% |
| IKE | 이튿날 | −21.1% | −51.9% | −48.7% |

노출시간이 길수록 기항이 더 줄고 회복도 늦다. IKE로는 당일 차이가 거의 없다.
IKE는 풍속 반경으로 근사해 계산하되 참고용으로만 남긴다.

```
IKE = Σ ½ ρ U² × 고리 면적 × 1 m      (4분면 × 34–50 / 50–64 / 64–Vmax kt)
```

## 실행

```bash
bash 1-typhoon/scripts/download_ibtracs.sh      # 약 110MB
python 1-typhoon/scripts/ike_exposure.py \
       1-typhoon/data/ibtracs.WP.list.v04r01.csv \
       1-typhoon/output/storms.csv 1-typhoon/output/port_exposure.csv
python 1-typhoon/scripts/asia_ports.py
python 1-typhoon/scripts/exposure_daily.py
```

## 출력

| 파일 | 내용 |
|---|---|
| `exposure_daily.csv` | 항만 × 날짜 노출시간. `2-port`의 입력 |
| `asia_port_exposure.csv` | 태풍 × 아시아 항만 노출시간. `3-model`의 입력 |
| `port_exposure.csv` | 태풍 × 한국 항만 노출시간 |
| `storms.csv` | 태풍별 IKE, 최대풍속, 부산 최근접거리 |
| `event_study_design.csv` | 처치·대조 구분 |
| `busan_collection_windows.csv` | 부산 사례별 관측 기간 |

## 한계

- 34kt 기준은 엄격하다. 2021년 오마이스와 찬투는 부산항을 멈췄지만 이 기준에 들지 않는다.
- 풍속 반경은 미국(USA) 자료만 쓴다.
