"""FR-02/03: Layer 분석 및 Entity 추출.

지원 Entity: LINE, LWPOLYLINE, TEXT, MTEXT, INSERT, ARC
"""

from __future__ import annotations

import math
import re
from collections import Counter

from ezdxf.document import Drawing

from .models import BlockItem, LayerInfo, Segment, TextItem

SUPPORTED_TYPES = {"LINE", "LWPOLYLINE", "TEXT", "MTEXT", "INSERT", "ARC"}

# 블록 이름 → 부속품 종류 매핑 (FR-05)
BLOCK_KIND_PATTERNS = [
    (re.compile(r"tee|티", re.I), "TEE"),
    (re.compile(r"valve|밸브|볼밸브", re.I), "VALVE"),
    (re.compile(r"elbow|엘보", re.I), "ELBOW"),
    (re.compile(r"reducer|레듀샤|레듀서|레듀셔", re.I), "REDUCER"),
    (re.compile(r"meter|미터|계량기", re.I), "METER"),
]

ARC_SEGMENTS = 8  # ARC를 근사할 선분 수


def classify_block(name: str) -> str:
    for pattern, kind in BLOCK_KIND_PATTERNS:
        if pattern.search(name):
            return kind
    return "UNKNOWN"


def analyze_layers(doc: Drawing) -> list[LayerInfo]:
    """FR-02: Layer 이름/색상/Entity 수를 추출한다."""
    counts: Counter[str] = Counter(e.dxf.layer for e in doc.modelspace())
    layers = []
    for layer in doc.layers:
        layers.append(
            LayerInfo(
                name=layer.dxf.name,
                color=layer.dxf.color,
                entity_count=counts.get(layer.dxf.name, 0),
            )
        )
    return layers


def _mtext_plain(entity) -> str:
    try:
        return entity.plain_text()
    except Exception:
        return entity.text


def _arc_to_segments(entity) -> list[Segment]:
    cx, cy = entity.dxf.center.x, entity.dxf.center.y
    r = entity.dxf.radius
    a1 = math.radians(entity.dxf.start_angle)
    a2 = math.radians(entity.dxf.end_angle)
    if a2 <= a1:
        a2 += 2 * math.pi
    segs = []
    prev = (cx + r * math.cos(a1), cy + r * math.sin(a1))
    for i in range(1, ARC_SEGMENTS + 1):
        a = a1 + (a2 - a1) * i / ARC_SEGMENTS
        cur = (cx + r * math.cos(a), cy + r * math.sin(a))
        segs.append(
            Segment(
                prev[0], prev[1], cur[0], cur[1],
                layer=entity.dxf.layer,
                length=math.dist(prev, cur),
            )
        )
        prev = cur
    return segs


def extract_entities(
    doc: Drawing,
) -> tuple[list[Segment], list[TextItem], list[BlockItem]]:
    """FR-03/04/05: 모델스페이스에서 선분/텍스트/블록을 추출한다."""
    segments: list[Segment] = []
    texts: list[TextItem] = []
    blocks: list[BlockItem] = []

    for e in doc.modelspace():
        etype = e.dxftype()
        if etype == "LINE":
            p1, p2 = e.dxf.start, e.dxf.end
            segments.append(
                Segment(
                    p1.x, p1.y, p2.x, p2.y,
                    layer=e.dxf.layer,
                    length=math.dist((p1.x, p1.y), (p2.x, p2.y)),
                )
            )
        elif etype == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points()]
            if e.closed and len(pts) > 2:
                pts.append(pts[0])
            for a, b in zip(pts, pts[1:]):
                segments.append(
                    Segment(
                        a[0], a[1], b[0], b[1],
                        layer=e.dxf.layer,
                        length=math.dist(a, b),
                    )
                )
        elif etype == "ARC":
            segments.extend(_arc_to_segments(e))
        elif etype == "TEXT":
            texts.append(
                TextItem(
                    text=e.dxf.text.strip(),
                    x=e.dxf.insert.x,
                    y=e.dxf.insert.y,
                    layer=e.dxf.layer,
                )
            )
        elif etype == "MTEXT":
            texts.append(
                TextItem(
                    text=_mtext_plain(e).strip(),
                    x=e.dxf.insert.x,
                    y=e.dxf.insert.y,
                    layer=e.dxf.layer,
                )
            )
        elif etype == "INSERT":
            name = e.dxf.name
            blocks.append(
                BlockItem(
                    name=name,
                    kind=classify_block(name),
                    x=e.dxf.insert.x,
                    y=e.dxf.insert.y,
                    layer=e.dxf.layer,
                )
            )
    return segments, texts, blocks
