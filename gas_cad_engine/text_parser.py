"""FR-04: 텍스트에서 구경/재질/길이/압력을 추출한다."""

from __future__ import annotations

import re

from .models import PipeAttributes

# 구경: 50A, DN50, Ø50, 25mm
RE_DIAMETER = re.compile(r"(?:DN\s*(\d+)|(\d+)\s*A\b|[ØΦφ]\s*(\d+)|(\d+)\s*mm)", re.I)

# 재질 사전
MATERIALS = {
    "SGP": ["SGP", "백관", "흑관", "강관", "탄소강"],
    "PE": ["PE", "PE관", "폴리에틸렌"],
    "SUS": ["SUS", "스테인리스", "스텐"],
    "PLP": ["PLP", "피복강관"],
    "동관": ["동관", "COPPER", "CU"],
}

# 길이: L=12.3, L:12.3, 12.3m
RE_LENGTH = re.compile(r"L\s*[=:]\s*([\d.]+)|([\d.]+)\s*m\b", re.I)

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
    value = next(g for g in m.groups() if g)
    try:
        return float(value)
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
