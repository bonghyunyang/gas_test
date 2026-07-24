"""전체 분석 파이프라인.

DWG/DXF → Reader → Layer/Entity 분석 → Text/Block 파싱
→ Graph 생성 → Flow 분석 → 결과 생성
"""

from __future__ import annotations

from pathlib import Path

import networkx as nx

from .entities import analyze_layers, extract_entities
from .flow import build_flow_paths, find_branches, find_endpoints, find_start_node
from .graph_builder import build_graph
from .models import AnalysisResult
from .pressure import compute_pressure_loss
from .reader import read_drawing
from .sections import build_sections
from .text_parser import parse_pressure


def _node_name(n: int) -> str:
    return f"N{n + 1}"


def _collect_edge_rows(g: nx.Graph, paths: list[list[int]]) -> list[dict]:
    """경로들을 중복 없는 구간(Edge) 목록으로 변환한다."""
    seen: set[frozenset] = set()
    rows: list[dict] = []
    for path in paths:
        for u, v in zip(path, path[1:]):
            key = frozenset((u, v))
            if key in seen:
                continue
            seen.add(key)
            data = g.edges[u, v]
            fittings = sorted(set(g.nodes[u]["fittings"] + g.nodes[v]["fittings"]))
            rows.append(
                {
                    "from": _node_name(u),
                    "to": _node_name(v),
                    "material": data.get("material"),
                    "diameter": data.get("diameter"),
                    "length": round(data.get("text_length") or data["length"], 2),
                    "fittings": fittings,
                }
            )
    return rows


def analyze_file(
    path: str | Path,
    pipe_layers: set[str] | None = None,
    bridge_tolerance: float | None = None,
    flow_m3h: float | None = None,
    sg: float = 0.62,
    unit_scale: float = 0.001,
) -> AnalysisResult:
    """DWG/DXF 한 장을 분석하여 AnalysisResult를 반환한다.

    pipe_layers: 배관으로 사용할 레이어명 집합 (미지정 시 자동 감지)
    bridge_tolerance: 끊긴 배관 끝점을 이어줄 최대 거리 (미지정 시 기본값)
    """
    path = Path(path)
    doc = read_drawing(path)

    layers = analyze_layers(doc)
    segments, texts, blocks = extract_entities(doc)

    warnings: list[str] = []
    kwargs = {"pipe_layers": pipe_layers}
    if bridge_tolerance is not None:
        kwargs["bridge_tolerance"] = bridge_tolerance
    g = build_graph(segments, texts, blocks, **kwargs)

    if g.number_of_nodes() == 0:
        return AnalysisResult(
            source=path.name,
            start="N/A",
            pressure=None,
            layers=layers,
            warnings=["배관으로 인식된 선분이 없습니다."],
        )

    pressure = None
    for item in texts:
        p = parse_pressure(item.text)
        if p is not None:
            pressure = p
            break
    if pressure is None:
        warnings.append("공급압력 텍스트를 찾지 못했습니다.")

    start_node, start_label = find_start_node(g, blocks, texts)

    # 시점이 속한 연결요소만 분석 대상으로 삼는다
    # (범례·주기·표제란 등 배관과 무관한 조각 제거)
    component = nx.node_connected_component(g, start_node)
    discarded = g.number_of_nodes() - len(component)
    if discarded:
        largest = max(nx.connected_components(g), key=len)
        if len(component) < len(largest):
            # 시점 후보가 자잘한 조각에 잡혔으면 최대 연결요소로 재선정
            g = g.subgraph(largest).copy()
            start_node, start_label = find_start_node(g, blocks, texts)
            warnings.append(
                "시점 후보가 작은 조각에 있어 최대 연결요소 기준으로 재선정했습니다."
            )
        else:
            g = g.subgraph(component).copy()
        warnings.append(
            f"배관과 연결되지 않은 Node {discarded}개를 제외했습니다 "
            "(범례/주기 등으로 추정)."
        )

    endpoints = find_endpoints(g, start_node)
    branches = find_branches(g)
    flow_paths = build_flow_paths(g, start_node, endpoints)

    # 흐름 기준 구간 생성 (재질/구경 변경점, 유량 감소 포인트 기준)
    sections = build_sections(g, start_node, endpoints)
    pressure_loss = None
    if flow_m3h is not None:
        pressure_loss = compute_pressure_loss(
            sections, flow_m3h, sg=sg, unit_scale=unit_scale
        )
    section_rows = [
        {
            "seq": s.seq,
            "from": s.from_node,
            "to": s.to_node,
            "material": s.material,
            "diameter": s.diameter,
            "length": round(s.length, 2),
            "fittings": s.fittings,
            "flow_reduced": s.flow_reduced,
            "flow_m3h": s.flow,
            "pressure_loss_kpa": s.pressure_loss,
        }
        for s in sections
    ]

    if not endpoints:
        warnings.append("종점(degree 1 Node)을 찾지 못했습니다.")

    for u, v, data in g.edges(data=True):
        if not data.get("diameter"):
            warnings.append(
                f"{_node_name(u)}-{_node_name(v)} 구간의 구경 텍스트를 찾지 못했습니다."
            )
            break

    return AnalysisResult(
        source=path.name,
        start=start_label,
        pressure=pressure,
        layers=layers,
        paths=_collect_edge_rows(g, flow_paths),
        sections=section_rows,
        pressure_loss=pressure_loss,
        endpoints=[_node_name(n) for n in endpoints],
        branches=[_node_name(n) for n in branches],
        nodes=[
            {
                "id": _node_name(n),
                "x": round(g.nodes[n]["x"], 2),
                "y": round(g.nodes[n]["y"], 2),
                "degree": g.degree(n),
                "fittings": g.nodes[n]["fittings"],
                "role": (
                    "start"
                    if n == start_node
                    else "end"
                    if n in endpoints
                    else "branch"
                    if n in branches
                    else "joint"
                ),
            }
            for n in g.nodes
        ],
        warnings=warnings,
    )
