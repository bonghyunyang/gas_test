# PRD
# Gas CAD Intelligence Engine

Version: 1.0

---

# 1. Overview

## 프로젝트명

Gas CAD Intelligence Engine

## 목적

가스배관 CAD(DWG) 도면을 자동 분석하여
배관 네트워크를 생성하고,
시점부터 종점까지의 배관 정보를 구조화하여
압력손실 계산 및 설계 검토에 필요한 데이터를 자동 생성한다.

본 시스템은 단순 CAD Viewer가 아니라
DWG 도면을 이해하는 Engineering Intelligence Engine을 목표로 한다.

---

# 2. Background

현재 설계 검토 업무는 아래 과정을 사람이 직접 수행한다.

- 공급압력 확인
- 시점 확인
- 배관 경로 추적
- 구간별 재질 확인
- 구간별 구경 확인
- 구간별 길이 확인
- Tee에서 분기 확인
- 유량 감소 위치 확인
- 종점 확인
- 압력손실 계산

도면 수가 많아질수록 검토 시간이 크게 증가하며
사람마다 결과가 달라질 수 있다.

본 프로젝트는 이 과정을 자동화하는 것을 목표로 한다.

---

# 3. Goal

DWG 한 장을 입력하면

다음 정보를 자동 생성한다.

- 공급 시점
- 공급압력
- 종점
- 배관 경로
- 구간별 길이
- 구간별 재질
- 구간별 구경
- 분기 위치
- 부속품
- 유량 감소 위치
- 압력손실 계산용 Network

---

# 4. Input

지원 파일

- DWG

향후

- DXF
- PDF
- 이미지

지원 예정

---

# 5. Output

## JSON

```json
{
  "start":"Gas Meter",
  "pressure":2.3,
  "paths":[
    {
      "from":"N1",
      "to":"N2",
      "material":"SGP",
      "diameter":"50A",
      "length":12.3,
      "fittings":["ELBOW"]
    }
  ]
}
```

---

## CSV

|순번|From|To|재질|구경|길이|분기|
|---|---|---|---|---|---|---|

---

## Network

Node

↓

Edge

↓

Graph

---

# 6. Scope

## 포함

✔ DWG 읽기

✔ Layer 분석

✔ Entity 분석

✔ Text 추출

✔ Block 추출

✔ Graph 생성

✔ 배관 경로 생성

✔ 분기점 탐색

✔ 종점 탐색

✔ JSON 생성

---

## 제외

압력손실 계산

유량 계산

설계 적합성 검토

(MVP 이후)

---

# 7. Functional Requirements

## FR-01

DWG 업로드

입력

DWG

출력

Drawing 객체

---

## FR-02

Layer 분석

추출

- Layer 이름
- 색상
- Entity 수

---

## FR-03

Entity 분석

지원

- LINE
- LWPOLYLINE
- TEXT
- MTEXT
- INSERT
- ARC

---

## FR-04

Text 분석

추출

- 구경
- 재질
- 길이
- 압력

---

## FR-05

Block 분석

지원

- Tee

- Valve

- Elbow

- Reducer

- Meter

---

## FR-06

Geometry 분석

Node 생성

Edge 생성

---

## FR-07

Graph 생성

배관 Network 생성

---

## FR-08

Flow Path 생성

시점

↓

종점

---

## FR-09

분기점 탐색

Degree ≥ 3

---

## FR-10

Output 생성

JSON

CSV

Graph

---

# 8. Non Functional Requirements

## 정확도

Text 매칭

95%

이상

---

Graph 생성

99%

이상

---

DWG 1장

30초 이내 분석

---

# 9. Architecture

DWG

↓

DWG Reader

↓

Drawing Analyzer

↓

Entity Parser

↓

Text Parser

↓

Block Parser

↓

Graph Builder

↓

Flow Analyzer

↓

Result Generator

---

# 10. Future Roadmap

## Phase 1

DWG Parsing

Graph 생성

JSON 출력

---

## Phase 2

압력손실 계산

유량 계산

자동 Report

---

## Phase 3

AI 기반 도면 이해

OCR 지원

PDF 지원

이미지 지원

LLM 기반 질의응답

---

# 11. Success Criteria

DWG 업로드 후

사용자가

도면을 직접 따라가지 않아도

배관 경로 및 설계 검토에 필요한 데이터를
자동으로 생성할 수 있어야 한다.