"""저압 가스배관 압력손실 계산 (Pole 공식).

Q = K * sqrt( D^5 * H / (S * L) )
→ H = Q² * S * L / (K² * D^5)

- Q: 유량 (m³/h)
- K: 유량계수 (Pole = 0.707)
- D: 관 안지름 (cm)
- H: 압력손실 (mmH2O)
- S: 가스 비중 (공기=1, LNG≈0.62, LPG≈1.5~1.7)
- L: 배관 길이 (m)

1 mmH2O = 0.00980665 kPa
"""

from __future__ import annotations

from .sections import Section, diameter_mm

POLE_K = 0.707
MMH2O_TO_KPA = 0.00980665

# 호칭경(A/mm) → 안지름(mm). 배관용 탄소강관(SGP) 기준.
# PE관(63mm 등 외경 호칭)은 SDR11 기준 근사 안지름.
INNER_DIAMETER_MM = {
    15: 16.1,
    20: 21.9,
    25: 27.5,
    32: 36.2,
    40: 42.1,
    50: 52.9,
    63: 51.4,  # PE 63mm(외경) SDR11 → 안지름 약 51.4
    65: 67.9,
    80: 80.7,
    100: 105.3,
}


def inner_diameter_cm(diameter: str | None) -> float | None:
    """'50A'/'63mm' → 안지름(cm). 표에 없으면 호칭경을 그대로 사용."""
    nominal = diameter_mm(diameter)
    if nominal is None:
        return None
    inner = INNER_DIAMETER_MM.get(int(nominal), nominal)
    return inner / 10.0


def pole_loss_kpa(
    flow_m3h: float, diameter: str | None, length_m: float, sg: float
) -> float | None:
    """한 구간의 압력손실(kPa). 구경을 모르면 None."""
    d_cm = inner_diameter_cm(diameter)
    if d_cm is None or d_cm <= 0 or length_m <= 0:
        return None
    h_mmh2o = (flow_m3h**2) * sg * length_m / (POLE_K**2 * d_cm**5)
    return h_mmh2o * MMH2O_TO_KPA


def compute_pressure_loss(
    sections: list[Section],
    flow_m3h: float,
    sg: float = 0.62,
    unit_scale: float = 0.001,
    branch_flow_ratio: float = 0.5,
) -> dict:
    """구간 리스트에 압력손실을 채우고 합계를 반환한다.

    flow_m3h: 시점 유량. 유량 감소 포인트(분기)를 지날 때마다
    branch_flow_ratio를 곱해 감소시킨다 (기구별 유량이 주어지면 향후 대체).
    unit_scale: 도면 단위 → m 변환 계수 (mm 도면이면 0.001)
    """
    flow = flow_m3h
    total = 0.0
    computed = 0
    for sec in sections:
        sec.flow = round(flow, 3)
        loss = pole_loss_kpa(flow, sec.diameter, sec.length * unit_scale, sg)
        if loss is not None:
            sec.pressure_loss = round(loss, 6)
            total += loss
            computed += 1
        if sec.flow_reduced:
            flow *= branch_flow_ratio
    return {
        "formula": "Pole (저압)",
        "flow_m3h": flow_m3h,
        "specific_gravity": sg,
        "total_loss_kpa": round(total, 4),
        "sections_computed": computed,
        "sections_total": len(sections),
    }
