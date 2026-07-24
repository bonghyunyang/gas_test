# Gas CAD Intelligence Engine

가스배관 CAD(DWG/DXF) 도면을 자동 분석하여 배관 네트워크를 생성하고,
시점→종점 배관 정보를 JSON/CSV로 구조화하는 엔진. ([PRD.md](PRD.md) 참고)

## 설치

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 사용법

실제 도면은 레이어명이 제각각이므로, 먼저 `--inspect`로 구조를 확인하고
배관 레이어를 `-l`로 지정하는 2단계 사용을 권장한다.

```bash
# 1단계: 도면 구조 확인 (레이어별 선분 수, 인식된 텍스트, 블록)
.venv/bin/python -m gas_cad_engine 도면.dwg --inspect

# 2단계: 배관 레이어를 지정하여 분석
.venv/bin/python -m gas_cad_engine 도면.dwg -l MECH,SY -b 600 -o output
```

옵션:

- `-l, --pipe-layers` : 배관 레이어명(쉼표 구분). 미지정 시 자동 감지
- `-b, --bridge` : 심볼/밸브 자리에서 끊긴 배관을 이어줄 최대 거리 (기본 300)
- `-o, --outdir` : 결과 출력 디렉토리
- 결과: `<파일명>_result.json`, `<파일명>_result.csv`

DWG 변환기 (둘 중 하나 필요, DXF는 변환기 없이 바로 분석):

- `brew install libredwg` (오픈소스, 자동 사용됨)
- [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter)

### 샘플 실행

```bash
.venv/bin/python tests/make_sample.py          # 샘플 도면 생성
.venv/bin/python -m gas_cad_engine tests/sample_gas.dxf -o output
```

## 파이프라인 구조 (PRD §9)

| 단계 | 모듈 | 기능 |
|---|---|---|
| DWG Reader | `reader.py` | FR-01: DWG/DXF → Drawing 객체 |
| Drawing Analyzer | `entities.py` | FR-02: Layer 이름/색상/Entity 수 |
| Entity Parser | `entities.py` | FR-03: LINE, LWPOLYLINE, TEXT, MTEXT, INSERT, ARC |
| Text Parser | `text_parser.py` | FR-04: 구경(50A/DN50/Ø50), 재질(SGP/PE/SUS/PLP), 길이(L=), 압력(kPa) |
| Block Parser | `entities.py` | FR-05: Tee, Valve, Elbow, Reducer, Meter |
| Graph Builder | `graph_builder.py` | FR-06/07: 좌표 스냅 → Node/Edge → networkx Graph |
| Flow Analyzer | `flow.py` | FR-08/09: 시점(Meter) 탐지, 종점(degree 1), 분기점(degree ≥ 3), 경로 생성 |
| Result Generator | `output.py` | FR-10: JSON / CSV 출력 |

## 동작 원리 요약

1. 배관 레이어 추정: 이름에 `PIPE/배관/GAS/가스` 힌트가 있는 레이어 우선, 없으면 전체 선분 사용
2. 선분 끝점을 허용 오차(1 도면단위) 내에서 같은 Node로 스냅하여 Graph 생성
3. 텍스트는 가장 가까운 Edge에, 부속품 블록은 가장 가까운 Node에 매칭
4. 시점 = METER 블록 > 시점 힌트 텍스트 > 최좌측 끝점 순으로 결정
5. 텍스트 길이(`L=12.3`)가 있으면 기하 길이보다 우선 적용

## 테스트

```bash
.venv/bin/python -m pytest tests/ -q
```

## 범위 (MVP)

압력손실 계산, 유량 계산, 설계 적합성 검토는 Phase 2 이후 (PRD §6).
