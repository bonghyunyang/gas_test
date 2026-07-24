"""FR-08/09: Flow Path 생성(시점→종점), 분기점 탐색(Degree >= 3)."""

from __future__ import annotations

import math

import networkx as nx

from .models import BlockItem, TextItem

START_TEXT_HINTS = ("METER", "미터", "계량기", "가스미터", "시점", "인입")


def find_start_node(
    g: nx.Graph, blocks: list[BlockItem], texts: list[TextItem]
) -> tuple[int | None, str]:
    """시점 Node를 찾는다.

    우선순위: METER 블록 근처 > 시점 힌트 텍스트 근처 > degree 1인 최좌측 Node
    """
    if g.number_of_nodes() == 0:
        return None, "N/A"

    def nearest_node(x: float, y: float) -> int:
        return min(
            g.nodes,
            key=lambda n: math.dist((x, y), (g.nodes[n]["x"], g.nodes[n]["y"])),
        )

    for block in blocks:
        if block.kind == "METER":
            return nearest_node(block.x, block.y), "Gas Meter"

    for item in texts:
        if any(h in item.text.upper() for h in START_TEXT_HINTS):
            return nearest_node(item.x, item.y), item.text

    leaves = [n for n in g.nodes if g.degree(n) == 1]
    candidates = leaves or list(g.nodes)
    start = min(candidates, key=lambda n: (g.nodes[n]["x"], g.nodes[n]["y"]))
    return start, "Leftmost End"


def find_endpoints(g: nx.Graph, start: int) -> list[int]:
    """종점 = 시점이 아닌 degree 1 Node."""
    return [n for n in g.nodes if g.degree(n) == 1 and n != start]


def find_branches(g: nx.Graph) -> list[int]:
    """FR-09: 분기점 = degree >= 3 Node."""
    return [n for n in g.nodes if g.degree(n) >= 3]


def build_flow_paths(g: nx.Graph, start: int, endpoints: list[int]) -> list[list[int]]:
    """시점에서 각 종점까지의 경로(Node 리스트)를 생성한다."""
    paths = []
    for end in endpoints:
        try:
            paths.append(nx.shortest_path(g, start, end, weight="length"))
        except nx.NetworkXNoPath:
            continue
    return paths
