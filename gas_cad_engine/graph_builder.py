"""FR-06/07: Geometry 분석(Node/Edge 생성) 및 배관 Network Graph 생성."""

from __future__ import annotations

import math

import networkx as nx

from .models import BlockItem, Segment, TextItem
from .text_parser import parse_fitting, parse_text

SNAP_TOLERANCE = 1.0  # 좌표 스냅 허용 오차 (도면 단위)
BRIDGE_TOLERANCE = 300.0  # 끊긴 배관 끝점을 이어줄 최대 거리 (심볼/밸브 자리)
TEXT_MATCH_RADIUS = 2500.0  # Edge에 텍스트를 매칭할 최대 거리 (지시선 감안)
FITTING_TEXT_RADIUS = 2500.0  # 부속품 텍스트 주기를 Node에 매칭할 최대 거리 (지시선 감안)
BLOCK_MATCH_RADIUS = 50.0  # Edge/Node에 블록을 매칭할 최대 거리

# 배관 레이어로 간주할 이름 패턴 (없으면 전체 레이어 사용)
PIPE_LAYER_HINTS = ("PIPE", "배관", "GAS", "가스", "MECH")


class NodeIndex:
    """허용 오차 내 좌표를 같은 Node로 스냅하는 인덱스."""

    def __init__(self, tolerance: float = SNAP_TOLERANCE):
        self.tolerance = tolerance
        self._nodes: list[tuple[float, float]] = []

    def get(self, x: float, y: float) -> int:
        for i, (nx_, ny_) in enumerate(self._nodes):
            if math.dist((x, y), (nx_, ny_)) <= self.tolerance:
                return i
        self._nodes.append((x, y))
        return len(self._nodes) - 1

    @property
    def coords(self) -> list[tuple[float, float]]:
        return self._nodes


def _is_pipe_layer(layer: str, pipe_layers: set[str]) -> bool:
    return layer in pipe_layers


def detect_pipe_layers(segments: list[Segment]) -> set[str]:
    """배관 레이어를 추정한다. 힌트 패턴에 맞는 레이어가 있으면 그것만,
    없으면 선분이 있는 모든 레이어를 배관으로 간주한다."""
    layers = {s.layer for s in segments}
    hinted = {
        l for l in layers if any(h in l.upper() for h in PIPE_LAYER_HINTS)
    }
    return hinted or layers


def build_graph(
    segments: list[Segment],
    texts: list[TextItem],
    blocks: list[BlockItem],
    pipe_layers: set[str] | None = None,
    bridge_tolerance: float = BRIDGE_TOLERANCE,
) -> nx.Graph:
    """선분을 Node/Edge로 변환하고 텍스트·블록 속성을 부여한 Graph를 만든다.

    pipe_layers를 지정하면 해당 레이어의 선분만 배관으로 사용한다.
    bridge_tolerance 이내로 떨어진 서로 다른 연결요소의 끝점은 이어준다.
    """
    if pipe_layers is None:
        pipe_layers = detect_pipe_layers(segments)
    index = NodeIndex()
    g = nx.Graph()

    for seg in segments:
        if not _is_pipe_layer(seg.layer, pipe_layers):
            continue
        if seg.length <= SNAP_TOLERANCE:
            continue
        n1 = index.get(seg.x1, seg.y1)
        n2 = index.get(seg.x2, seg.y2)
        if n1 == n2:
            continue
        if g.has_edge(n1, n2):
            continue
        g.add_edge(
            n1, n2,
            length=seg.length,
            layer=seg.layer,
            material=None,
            diameter=None,
            text_length=None,
            fittings=[],
        )

    for i, (x, y) in enumerate(index.coords):
        if i in g:
            g.nodes[i]["x"] = x
            g.nodes[i]["y"] = y
            g.nodes[i]["fittings"] = []

    _bridge_gaps(g, bridge_tolerance)
    _attach_blocks(g, blocks)
    _attach_fitting_texts(g, texts)
    _simplify(g)
    _attach_texts(g, texts)
    return g


def _attach_fitting_texts(g: nx.Graph, texts: list[TextItem]) -> None:
    """텍스트로 표기된 부속품(B/V, RED, TEE 등)을 가장 가까운 Node에 매칭한다."""
    for item in texts:
        kind = parse_fitting(item.text)
        if kind is None:
            continue
        best_node, best_dist = None, FITTING_TEXT_RADIUS
        for n in g.nodes:
            d = math.dist((item.x, item.y), (g.nodes[n]["x"], g.nodes[n]["y"]))
            if d < best_dist:
                best_node, best_dist = n, d
        if best_node is not None and kind not in g.nodes[best_node]["fittings"]:
            g.nodes[best_node]["fittings"].append(kind)


COLLINEAR_ANGLE_DEG = 30.0  # 이 각도 이내 꺾임은 직선으로 간주하여 병합
SHORT_SEGMENT = 100.0  # 이보다 짧은 선분 연쇄(점선/지그재그 표현)는 각도 무관 병합


def _simplify(g: nx.Graph) -> None:
    """일직선상의 degree-2 노드를 병합한다.

    점선으로 그려진 배관(짧은 선분 다수)을 하나의 구간으로 합친다.
    부속품이 붙은 노드와 실제 꺾임(엘보) 노드는 유지한다.
    """
    changed = True
    while changed:
        changed = False
        for n in list(g.nodes):
            if g.degree(n) != 2 or g.nodes[n]["fittings"]:
                continue
            u, v = g.neighbors(n)
            if g.has_edge(u, v):
                continue
            e1, e2 = g.edges[u, n], g.edges[n, v]
            both_short = (
                e1["length"] < SHORT_SEGMENT and e2["length"] < SHORT_SEGMENT
            )
            if not both_short:
                ax = g.nodes[u]["x"] - g.nodes[n]["x"]
                ay = g.nodes[u]["y"] - g.nodes[n]["y"]
                bx = g.nodes[v]["x"] - g.nodes[n]["x"]
                by = g.nodes[v]["y"] - g.nodes[n]["y"]
                angle = abs(
                    math.degrees(
                        math.atan2(ay, ax) - math.atan2(by, bx)
                    )
                ) % 360
                if angle > 180:
                    angle = 360 - angle
                if angle < 180 - COLLINEAR_ANGLE_DEG:
                    continue  # 실제 꺾임(엘보) → 유지
            g.add_edge(
                u, v,
                length=e1["length"] + e2["length"],
                layer=e1["layer"] if e1["layer"] != "(bridge)" else e2["layer"],
                material=e1["material"] or e2["material"],
                diameter=e1["diameter"] or e2["diameter"],
                text_length=e1["text_length"] or e2["text_length"],
                fittings=[],
            )
            g.remove_node(n)
            changed = True


def _bridge_gaps(g: nx.Graph, tolerance: float) -> None:
    """심볼/밸브 자리에서 끊긴 배관을 이어준다.

    서로 다른 연결요소에 속한 끝점(degree <= 1) 쌍 중
    tolerance 이내로 가까운 것부터 순서대로 연결한다.
    """
    if tolerance <= 0 or g.number_of_nodes() < 2:
        return
    while True:
        comp_id: dict[int, int] = {}
        for i, comp in enumerate(nx.connected_components(g)):
            for n in comp:
                comp_id[n] = i
        ends = [n for n in g.nodes if g.degree(n) <= 1]
        best = None
        best_dist = tolerance
        for i, a in enumerate(ends):
            for b in ends[i + 1:]:
                if comp_id[a] == comp_id[b]:
                    continue
                d = math.dist(
                    (g.nodes[a]["x"], g.nodes[a]["y"]),
                    (g.nodes[b]["x"], g.nodes[b]["y"]),
                )
                if d < best_dist:
                    best, best_dist = (a, b), d
        if best is None:
            return
        g.add_edge(
            best[0], best[1],
            length=best_dist,
            layer="(bridge)",
            material=None,
            diameter=None,
            text_length=None,
            fittings=[],
            bridged=True,
        )


def _edge_midpoint(g: nx.Graph, u: int, v: int) -> tuple[float, float]:
    return (
        (g.nodes[u]["x"] + g.nodes[v]["x"]) / 2,
        (g.nodes[u]["y"] + g.nodes[v]["y"]) / 2,
    )


def _attach_texts(g: nx.Graph, texts: list[TextItem]) -> None:
    """각 텍스트를 가장 가까운 Edge에 매칭하여 속성을 부여한다."""
    for item in texts:
        attrs = parse_text(item.text)
        if not (attrs.material or attrs.diameter or attrs.length):
            continue
        best_edge, best_dist = None, TEXT_MATCH_RADIUS
        for u, v in g.edges:
            mx, my = _edge_midpoint(g, u, v)
            d = math.dist((item.x, item.y), (mx, my))
            if d < best_dist:
                best_edge, best_dist = (u, v), d
        if best_edge is None:
            continue
        data = g.edges[best_edge]
        if attrs.material and not data["material"]:
            data["material"] = attrs.material
        if attrs.diameter and not data["diameter"]:
            data["diameter"] = attrs.diameter
        if attrs.length and not data["text_length"]:
            data["text_length"] = attrs.length


def _attach_blocks(g: nx.Graph, blocks: list[BlockItem]) -> None:
    """부속품 블록을 가장 가까운 Node에 매칭한다."""
    for block in blocks:
        if block.kind == "UNKNOWN":
            continue
        best_node, best_dist = None, BLOCK_MATCH_RADIUS
        for n in g.nodes:
            d = math.dist((block.x, block.y), (g.nodes[n]["x"], g.nodes[n]["y"]))
            if d < best_dist:
                best_node, best_dist = n, d
        if best_node is not None:
            g.nodes[best_node]["fittings"].append(block.kind)
