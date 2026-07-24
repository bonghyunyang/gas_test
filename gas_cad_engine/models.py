"""공용 데이터 모델."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LayerInfo:
    """FR-02: Layer 분석 결과."""

    name: str
    color: int
    entity_count: int = 0


@dataclass
class TextItem:
    """도면에서 추출한 텍스트 한 건."""

    text: str
    x: float
    y: float
    layer: str


@dataclass
class BlockItem:
    """FR-05: 부속품 블록(INSERT) 한 건."""

    name: str
    kind: str  # TEE / VALVE / ELBOW / REDUCER / METER / UNKNOWN
    x: float
    y: float
    layer: str


@dataclass
class Segment:
    """배관 선분 하나 (LINE 또는 폴리라인/호의 분해 결과)."""

    x1: float
    y1: float
    x2: float
    y2: float
    layer: str
    length: float


@dataclass
class PipeAttributes:
    """텍스트에서 매칭된 배관 속성."""

    material: str | None = None
    diameter: str | None = None
    length: float | None = None
    pressure: float | None = None


@dataclass
class AnalysisResult:
    """엔진 전체 분석 결과."""

    source: str
    start: str
    pressure: float | None
    layers: list[LayerInfo] = field(default_factory=list)
    paths: list[dict] = field(default_factory=list)
    sections: list[dict] = field(default_factory=list)
    pressure_loss: dict | None = None
    endpoints: list[str] = field(default_factory=list)
    branches: list[str] = field(default_factory=list)
    nodes: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
