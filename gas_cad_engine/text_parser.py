"""FR-04: 텍스트에서 구경/재질/길이/압력을 추출한다."""

from __future__ import annotations

import re

from .models import PipeAttributes

# 구경: 50A, DN50, Ø50, 25mm
RE_DIAMETER = re.compile(r"(?:DN\s*(\d+)|(\d+)\s*A\b|[ØΦφ]\s*(\d+)|(\d+)\s*mm)", re.I)

# 재질 사전 (KS 표준번호 포함: KS D 3631 = 연료가스 배관용 탄소강관,
# KS M 3514 = 가스용 폴리에틸렌관)
MATERIALS = {
    "SGP": ["SGP", "백관", "흑관", "강관", "탄소강", "KS D 3631", "KSD3631"],
    "PE": ["PE", "PE관", "폴리에틸렌", "KS M 3514", "KSM3514"],
    "SUS": ["SUS", "스테인리스", "스텐"],
    "PLP": ["PLP", "피복강관"],
    "동관": ["동관", "COPPER", "CU"],
}

# 텍스트로 표기되는 부속품 (블록이 아닌 문자 주기)
FITTING_TEXTS = [
    (re.compile(r"\bB/?V\b|볼\s*밸브|\bVALVE\b", re.I), "VALVE"),
    (re.compile(r"\bRED\b|레듀샤|레듀서|REDUCER", re.I), "REDUCER"),
    (re.compile(r"\bTEE\b|\b티\b", re.I), "TEE"),
    (re.compile(r"\bT/?F\b", re.I), "TF"),  # Transition Fitting (PE↔강관)
    (re.compile(r"\bELBOW\b|엘보", re.I), "ELBOW"),
    (re.compile(r"계량기|가스미터|\bMETER\b", re.I), "METER"),
]


def parse_fitting(text: str) -> str | None:
    """텍스트 주기에서 부속품 종류를 인식한다."""
    for pattern, kind in FITTING_TEXTS:
        if pattern.search(text):
            return kind
    return None

# 길이: L=12.3, L:12.3 (명시적 표기만 — "1.0m" 같은 주기 오매칭 방지)
RE_LENGTH = re.compile(r"L\s*[=:]\s*([\d.]+)", re.I)

# 배관 조각별 길이 주기: '0.3', '1.3m' 처럼 숫자만 적힌 텍스트 (단위: m).
# 계통도는 축척대로 그려지지 않으므로 이 주기가 실연장의 근거가 된다.
RE_PIECE_LENGTH = re.compile(r"^\s*([\d.]+)\s*m?\s*$", re.I)
PIECE_LENGTH_MIN_M = 0.05  # 이 범위를 벗어나면 길이 주기가 아닌 것으로 간주
PIECE_LENGTH_MAX_M = 99.0  # (동호수 '101', 도면번호 '01' 등 오인 방지)


def parse_piece_length(text: str) -> float | None:
    """숫자만 적힌 배관 조각 길이 주기(m)를 인식한다."""
    m = RE_PIECE_LENGTH.match(text)
    if not m:
        return None
    try:
        value = float(m.group(1))
    except ValueError:
        return None
    if not (PIECE_LENGTH_MIN_M <= value <= PIECE_LENGTH_MAX_M):
        return None
    return value

# 압력: 2.3kPa, P=2.3, 공급압력 2.3
RE_PRESSURE = re.compile(
    r"(?:P\s*[=:]\s*([\d.]+)|([\d.]+)\s*(?:kPa|MPa|mmH2O)|(?:공급)?압력\s*[=:]?\s*([\d.]+))",
    re.I,
)


def parse_diameter(text: str) -> str | None:
    m = RE_DIAMETER.search(text)
    if not m:
        return None
    value = next(g for g in m.groups() if g)
    return f"{value}A"


def parse_material(text: str) -> str | None:
    upper = text.upper()
    for canonical, aliases in MATERIALS.items():
        for alias in aliases:
            if alias.upper() in upper:
                return canonical
    return None


def parse_length(text: str) -> float | None:
    m = RE_LENGTH.search(text)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_pressure(text: str) -> float | None:
    m = RE_PRESSURE.search(text)
    if not m:
        return None
    value = next(g for g in m.groups() if g)
    try:
        return float(value)
    except ValueError:
        return None


def parse_text(text: str) -> PipeAttributes:
    """한 텍스트에서 배관 속성을 모두 추출한다."""
    return PipeAttributes(
        material=parse_material(text),
        diameter=parse_diameter(text),
        length=parse_length(text),
        pressure=parse_pressure(text),
    )
