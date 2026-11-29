# 검증 — 결과가 어디서 나왔는지

여기 있는 건 **이미 돌린 실험의 원본 출력과, 그걸 표로 만드는 스크립트**입니다.
README에 적힌 숫자가 어디서 나왔는지 따라가려면 여기를 보세요.

실험 자체를 다시 돌리는 건 오래 걸립니다(MILP 검산만 33건 × 최대 300초).
집계 스크립트는 저장된 로그를 읽으므로 **몇 초면 끝납니다.**

---

> 인스턴스의 폐쇄일을 PortWatch 날짜와 어떻게 맞췄는지는
> [`docs/date-matching.md`](../../docs/date-matching.md) 를 보세요.

## 바로 돌려보기

```bash
# 저장소 루트에서
python 3-model/verify/real33.py      # 실측 33건 주 결과  -> output/results_real33.csv
python 3-model/verify/milp_agg.py    # MILP 검산 집계     -> output/milp_verify.csv
python 3-model/verify/rho_cont.py    # 혼잡도 회귀
python 3-model/verify/parse_hours.py # 총 재항시간 합계
python 3-model/verify/rho_plot.py    # 산점도 그림   -> docs/figures/rho-saa.svg
```

---

## 파일

### `logs/` — 원본 출력 (손대지 마세요)

| 파일 | 내용 |
|---|---|
| `run_36instances.txt` | 다섯 방법 × 36건(실측 33 + 합성 3). **모든 주 결과의 원본** |
| `milp_verify.txt` | 33건 전부를 MILP(HiGHS) 300초로 직접 푼 기록 |
| `kappa_sensitivity.txt` | κ = 0.60 / 0.75 / 0.90 재실행 |
| `gamma_sensitivity.txt` | 로버스트 예산 Γ = 2 / 3 / 4, 시드 5개 |

### 집계 스크립트

| 파일 | 하는 일 |
|---|---|
| `real33.py` | 실측 33건만 뽑아 평균 절감률과 t 값 계산 |
| `milp_agg.py` | MILP 결과를 최적증명/시간초과로 나눠 집계 |
| `rho_cont.py` | 절감률을 혼잡도 ρ 에 회귀 |
| `parse_hours.py` | 방법별 총 재항시간 합계 |
| `rho_plot.py` | 혼잡도-절감률 산점도를 SVG 로 그린다 -> `docs/figures/rho-saa.svg` |

### 실험 실행 스크립트 (오래 걸림)

| 파일 | 하는 일 | 비고 |
|---|---|---|
| `milp_real.py` | 33건을 MILP로 직접 푼다 | **수 시간**. `milp_verify.txt` 를 만든 코드 |
| `kappa33.py` | κ 를 바꿔가며 재실행 | 수십 분 |

> 이 둘은 `3-model/tasks/*/plan.py` 가 전부 구현된 상태에서만 돕니다.

---

## 핵심 숫자 — 어느 파일에서 나오나

| 숫자 | 출처 |
|---|---|
| SAA +3.22%, t = 3.27 | `real33.py` |
| 총 절감 251.5h | `parse_hours.py` → `[실제 태풍 33건만]` |
| 절감% = −7.7 + 13.1ρ, r = 0.71 | `rho_cont.py` → `[A]` |
| 최적증명 14건 / 시간초과 19건 | `milp_agg.py` |
| κ 세 값에서 SAA t > 3 | `logs/kappa_sensitivity.txt` |

---

## 주의

**`run_36instances.txt` 는 36건입니다.** 실측 태풍은 33건이고 나머지 3건
(`sample_rho*`)은 합성입니다. 합성 3건은 일부러 고혼잡으로 만들어서 절감률을
끌어올립니다 — 36건 전체로는 SAA 4.82%, 실측 33건만으로는 **3.22%** 입니다.

**발표·보고서에 쓸 숫자는 실측 33건 기준입니다.** `real33.py` 가 그 필터를 겁니다.

인스턴스(`3-model/instances/`)를 다시 생성하면 여기 로그는 전부 무효가 됩니다.
[`3-model/README.md`](../README.md) 의 경고를 먼저 읽으세요.
