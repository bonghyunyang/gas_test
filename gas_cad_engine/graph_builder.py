"""FR-06/07: Geometry 분석(Node/Edge 생성) 및 배관 Network Graph 생성."""

from __future__ import annotations

import logging
import math

import networkx as nx

log = logging.getLogger("gas_cad_engine.graph")

from .models import BlockItem, Segment, TextItem
from .text_parser import parse_fitting, parse_piece_length, parse_text

SNAP_TOLERANCE = 1.0  # 좌표 스냅 허용 오차 (도면 단위)
BRIDGE_TOLERANCE = 300.0  # 끊긴 배관 끝점을 이어줄 최대 거리 (심볼/밸브 자리)
TEXT_MATCH_RADIUS = 2500.0  # Edge에 텍스트를 매칭할 최대 거리 (지시선 감안)
PIECE_LENGTH_RADIUS = 2000.0  # 조각 길이 주기('0.3' 등)를 배관 조각에 매칭할 최대 거리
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


T_JUNCTION_TOLERANCE = 5.0  # 다른 선분의 끝점이 이 거리 내에서 선 위에 닿으면 T자 접속
DUPLICATE_TOLERANCE = 40.0  # 두 끝점이 모두 이 거리 내로 다른 선분 위에 있으면 중복


def _point_seg_dist(px: float, py: float, x1: float, y1: float,
                    x2: float, y2: float) -> float:
    """점에서 선분까지의 최단 거리."""
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 <= 0:
        return math.dist((px, py), (x1, y1))
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.dist((px, py), (x1 + t * dx, y1 + t * dy))


def _annotated_extra_segments(
    segments: list[Segment],
    pipe_segments: list[Segment],
    texts: list[TextItem],
) -> list[Segment]:
    """배관 레이어 밖에 그려진 배관을 길이 주기로 찾아 편입한다.

    실도면에서는 배관 일부가 엉뚱한 레이어(0, 복구 레이어 등)에
    그려지는 경우가 있다. 조각 길이 주기('0.3' 등)는 배관에만 달리므로,
    주기에서 가장 가까운 선분이 배관 레이어 밖이면 그 선분을 배관으로
    간주해 추가한다.
    """
    from .text_parser import parse_piece_length

    def nearest(segs: list[Segment], x: float, y: float):
        best, best_d = None, PIECE_LENGTH_RADIUS
        for s in segs:
            d = _point_seg_dist(x, y, s.x1, s.y1, s.x2, s.y2)
            if d < best_d:
                best, best_d = s, d
        return best, best_d

    pipe_ids = {id(s) for s in pipe_segments}
    others = [s for s in segments if id(s) not in pipe_ids]
    extra: list[Segment] = []
    extra_ids: set[int] = set()
    for item in texts:
        if parse_piece_length(item.text) is None:
            continue
        p_seg, p_d = nearest(pipe_segments, item.x, item.y)
        o_seg, o_d = nearest(others, item.x, item.y)
        if o_seg is None or (p_seg is not None and p_d <= o_d):
            continue
        # 양 끝이 이미 배관망 위에 있는 선분은 같은 배관을 다시 그린
        # 중복(지름길)이므로 편입하지 않는다
        end1_on = any(
            _point_seg_dist(o_seg.x1, o_seg.y1, k.x1, k.y1, k.x2, k.y2)
            <= DUPLICATE_TOLERANCE
            for k in pipe_segments
        )
        end2_on = any(
            _point_seg_dist(o_seg.x2, o_seg.y2, k.x1, k.y1, k.x2, k.y2)
            <= DUPLICATE_TOLERANCE
            for k in pipe_segments
        )
        if end1_on and end2_on:
            continue
        if id(o_seg) not in extra_ids:
            extra_ids.add(id(o_seg))
            extra.append(o_seg)
            log.info(
                "[그래프] 길이주기 '%s' 옆 선분이 배관 레이어 밖에 있음 → "
                "[%s] (%.0f,%.0f)-(%.0f,%.0f) 배관으로 편입",
                item.text, o_seg.layer,
                o_seg.x1, o_seg.y1, o_seg.x2, o_seg.y2,
            )
    return extra


def _dedup_overlapping(segments: list[Segment]) -> list[Segment]:
    """다른 선분 위에 통째로 겹쳐 그려진 중복 선분을 제거한다.

    복구/변환된 도면($TD_AUDIT... 레이어)은 같은 배관을 두 번
    그려놓는 경우가 있어, 그대로 두면 가짜 분기·순환이 생긴다.
    긴 선분을 우선 유지하고, 두 끝점이 모두 유지된 선분 위에 있는
    선분을 중복으로 버린다.
    """
    kept: list[Segment] = []
    dropped = 0
    for s in sorted(segments, key=lambda s: -s.length):
        dup = False
        for k in kept:
            if (
                _point_seg_dist(s.x1, s.y1, k.x1, k.y1, k.x2, k.y2)
                <= DUPLICATE_TOLERANCE
                and _point_seg_dist(s.x2, s.y2, k.x1, k.y1, k.x2, k.y2)
                <= DUPLICATE_TOLERANCE
            ):
                dup = True
                break
        if dup:
            dropped += 1
        else:
            kept.append(s)
    if dropped:
        log.info("[그래프] 중복으로 겹쳐 그려진 선분 %d개 제거", dropped)
    return kept


def _split_at_t_junctions(segments: list[Segment]) -> list[Segment]:
    """다른 배관의 끝점이 선분 중간에 닿는 T자 접속점에서 선분을 분할한다.

    끝점끼리만 스냅하는 방식으로는 T자 분기(선 중간 접속)가 연결되지
    않으므로, 접속점을 새 끝점으로 만들어 준다.
    """
    endpoints = [(s.x1, s.y1) for s in segments] + [(s.x2, s.y2) for s in segments]
    out: list[Segment] = []
    n_split = 0
    for s in segments:
        dx, dy = s.x2 - s.x1, s.y2 - s.y1
        if s.length <= SNAP_TOLERANCE:
            out.append(s)
            continue
        # 선분 위(끝 제외)에 놓인 다른 끝점들의 위치 비율 t
        cuts: list[float] = []
        for px, py in endpoints:
            t = ((px - s.x1) * dx + (py - s.y1) * dy) / (s.length**2)
            if not (0.0 < t < 1.0):
                continue
            fx, fy = s.x1 + t * dx, s.y1 + t * dy
            if math.dist((px, py), (fx, fy)) > T_JUNCTION_TOLERANCE:
                continue
            if (
                math.dist((fx, fy), (s.x1, s.y1)) <= SNAP_TOLERANCE
                or math.dist((fx, fy), (s.x2, s.y2)) <= SNAP_TOLERANCE
            ):
                continue
            cuts.append(t)
        if not cuts:
            out.append(s)
            continue
        n_split += 1
        prev = (s.x1, s.y1)
        for t in sorted(set(cuts)) + [1.0]:
            cur = (s.x1 + t * dx, s.y1 + t * dy)
            length = math.dist(prev, cur)
            if length > SNAP_TOLERANCE:
                out.append(
                    Segment(prev[0], prev[1], cur[0], cur[1], layer=s.layer,
                            length=length)
                )
            prev = cur
    if n_split:
        log.info("[그래프] T자 접속점에서 선분 %d개 분할", n_split)
    return out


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
        log.info("[그래프] 배관 레이어 자동 감지: %s", sorted(pipe_layers))
    else:
        log.info("[그래프] 배관 레이어 지정: %s", sorted(pipe_layers))
    index = NodeIndex()
    g = nx.Graph()

    pipe_segments = [s for s in segments if _is_pipe_layer(s.layer, pipe_layers)]
    pipe_segments += _annotated_extra_segments(segments, pipe_segments, texts)
    pipe_segments = _dedup_overlapping(pipe_segments)
    pipe_segments = _split_at_t_junctions(pipe_segments)

    for seg in pipe_segments:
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
            piece_length=None,
            fittings=[],
        )

    for i, (x, y) in enumerate(index.coords):
        if i in g:
            g.nodes[i]["x"] = x
            g.nodes[i]["y"] = y
            g.nodes[i]["fittings"] = []

    log.info(
        "[그래프] 배관 선분 → Node %d개, Edge %d개 생성",
        g.number_of_nodes(), g.number_of_edges(),
    )
    _bridge_gaps(g, bridge_tolerance)
    _attach_piece_lengths(g, texts)
    _attach_blocks(g, blocks)
    _attach_fitting_texts(g, texts)
    before = g.number_of_nodes()
    _simplify(g)
    log.info(
        "[그래프] 일직선/점선 노드 병합: %d개 → %d개 (통과점 %d개 정리)",
        before, g.number_of_nodes(), before - g.number_of_nodes(),
    )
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


def _edge_dist(g: nx.Graph, u: int, v: int, x: float, y: float) -> float:
    """점에서 Edge(선분)까지의 최단 거리."""
    return _point_seg_dist(
        x, y,
        g.nodes[u]["x"], g.nodes[u]["y"],
        g.nodes[v]["x"], g.nodes[v]["y"],
    )


def _attach_piece_lengths(g: nx.Graph, texts: list[TextItem]) -> None:
    """숫자만 적힌 조각 길이 주기(m)를 가장 가까운 배관 조각에 매칭한다.

    병합(_simplify) 전의 원시 조각에 매칭해야 조각별 주기가
    올바른 배관에 붙는다. 한 조각에 여러 주기가 붙으면 합산한다.
    거리는 조각(선분)까지의 수직 최단거리 기준이다.
    """
    for item in texts:
        value = parse_piece_length(item.text)
        if value is None:
            continue
        best_edge, best_dist = None, PIECE_LENGTH_RADIUS
        for u, v in g.edges:
            d = _edge_dist(g, u, v, item.x, item.y)
            if d < best_dist:
                best_edge, best_dist = (u, v), d
        if best_edge is None:
            log.info(
                "[길이주기] '%s' → 반경 %.0f 내 배관 없음, 매칭 실패 (%.0f, %.0f)",
                item.text, PIECE_LENGTH_RADIUS, item.x, item.y,
            )
            continue
        data = g.edges[best_edge]
        data["piece_length"] = (data["piece_length"] or 0.0) + value
        log.info(
            "[길이주기] '%s' → 배관 조각 (%.0f, %.0f)부근에 매칭 (거리 %.0f): %.2f m",
            item.text, *_edge_midpoint(g, *best_edge), best_dist, value,
        )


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
            piece = None
            if e1["piece_length"] is not None or e2["piece_length"] is not None:
                piece = (e1["piece_length"] or 0.0) + (e2["piece_length"] or 0.0)
            g.add_edge(
                u, v,
                length=e1["length"] + e2["length"],
                layer=e1["layer"] if e1["layer"] != "(bridge)" else e2["layer"],
                material=e1["material"] or e2["material"],
                diameter=e1["diameter"] or e2["diameter"],
                text_length=e1["text_length"] or e2["text_length"],
                piece_length=piece,
                fittings=[],
            )
            g.remove_node(n)
            changed = True


def _bridge_gaps(g: nx.Graph, tolerance: float) -> None:
    """심볼/밸브 자리에서 끊긴 배관을 이어준다.

    끝점(degree <= 1)과, 다른 연결요소에 속한 가장 가까운 Node
    (끝점이 아니어도 됨: T자 분기점 등) 쌍 중 tolerance 이내로
    가까운 것부터 순서대로 연결한다.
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
        for a in ends:
            for b in g.nodes:
                if b == a or comp_id[a] == comp_id[b]:
                    continue
                d = math.dist(
                    (g.nodes[a]["x"], g.nodes[a]["y"]),
                    (g.nodes[b]["x"], g.nodes[b]["y"]),
                )
                if d < best_dist:
                    best, best_dist = (a, b), d
        if best is None:
            return
        log.info(
            "[그래프] 끊긴 배관 연결(bridge): 끝점 (%.0f, %.0f)–(%.0f, %.0f), 거리 %.0f",
            g.nodes[best[0]]["x"], g.nodes[best[0]]["y"],
            g.nodes[best[1]]["x"], g.nodes[best[1]]["y"], best_dist,
        )
        g.add_edge(
            best[0], best[1],
            length=best_dist,
            layer="(bridge)",
            material=None,
            diameter=None,
            text_length=None,
            piece_length=None,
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
        # 구경 변경 부속 주기(RED 50*20A, T/F 63*50mm, TEE …)의 숫자는
        # 부속 규격이지 배관 구경이 아니므로 배관 라벨로 쓰지 않는다
        if parse_fitting(item.text) in ("REDUCER", "TF", "TEE"):
            continue
        attrs = parse_text(item.text)
        if not (attrs.material or attrs.diameter or attrs.length):
            continue
        best_edge, best_dist = None, TEXT_MATCH_RADIUS
        for u, v in g.edges:
            d = _edge_dist(g, u, v, item.x, item.y)
            if d < best_dist:
                best_edge, best_dist = (u, v), d
        if best_edge is None:
            log.info(
                "[텍스트] '%s' → 반경 %.0f 내 배관 없음, 매칭 실패",
                item.text, TEXT_MATCH_RADIUS,
            )
            continue
        data = g.edges[best_edge]
        applied = []
        if attrs.material and not data["material"]:
            data["material"] = attrs.material
            applied.append(f"재질={attrs.material}")
        if attrs.diameter and not data["diameter"]:
            data["diameter"] = attrs.diameter
            applied.append(f"구경={attrs.diameter}")
        if attrs.length and not data["text_length"]:
            data["text_length"] = attrs.length
            applied.append(f"표기길이={attrs.length}")
        log.info(
            "[텍스트] '%s' → N%d-N%d 배관에 매칭 (거리 %.0f): %s",
            item.text, best_edge[0] + 1, best_edge[1] + 1, best_dist,
            ", ".join(applied) if applied else "이미 값 있음, 건너뜀",
        )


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
