"""FR-08/09: Flow Path 생성(시점→종점), 분기점 탐색(Degree >= 3)."""

from __future__ import annotations

import logging
import math

import networkx as nx

from .models import BlockItem, TextItem

log = logging.getLogger("gas_cad_engine.flow")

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
            n = nearest_node(block.x, block.y)
            log.info("[시점] METER 블록 발견 → 가장 가까운 Node N%d를 시점으로 선정", n + 1)
            return n, "Gas Meter"

    for item in texts:
        if any(h in item.text.upper() for h in START_TEXT_HINTS):
            n = nearest_node(item.x, item.y)
            log.info(
                "[시점] 시점 힌트 텍스트 '%s' 발견 → 가장 가까운 Node N%d를 시점으로 선정",
                item.text, n + 1,
            )
            return n, item.text

    leaves = [n for n in g.nodes if g.degree(n) == 1]
    candidates = leaves or list(g.nodes)
    start = min(candidates, key=lambda n: (g.nodes[n]["x"], g.nodes[n]["y"]))
    log.info(
        "[시점] METER 블록/힌트 텍스트 없음 → 최좌측 끝점 N%d를 시점으로 선정", start + 1
    )
    return start, "Leftmost End"


def refine_start_to_supply(g: nx.Graph, start: int, label: str) -> tuple[int, str]:
    """시점 힌트(계량기 등)가 배관 중간(degree >= 2)에 있으면,
    가스가 실제로 들어오는 인입점으로 시점을 옮긴다.

    인입점 = 구경이 가장 큰 배관이 붙어 있는 끝점(degree 1).
    상류(공급측) 배관일수록 구경이 크다는 도메인 규칙을 쓴다.
    """
    from .sections import diameter_mm

    def run_diameter(leaf: int) -> str | None:
        """끝점에서 배관을 따라가며 처음 만나는 구경 라벨 (분기 전까지)."""
        visited = {leaf}
        prev, cur = None, leaf
        while True:
            nbrs = [n for n in g.neighbors(cur) if n != prev and n not in visited]
            if not nbrs or (prev is not None and g.degree(cur) != 2):
                return None
            nxt = nbrs[0]
            dia = g.edges[cur, nxt].get("diameter")
            if dia:
                return dia
            visited.add(nxt)
            prev, cur = cur, nxt

    best, best_mm, best_dia = None, 0.0, None
    for n in g.nodes:
        if g.degree(n) != 1:
            continue
        dia = run_diameter(n)
        mm = diameter_mm(dia) or 0.0
        if mm > best_mm:
            best, best_mm, best_dia = n, mm, dia

    start_mm = (
        diameter_mm(run_diameter(start)) or 0.0 if g.degree(start) == 1 else 0.0
    )
    if best is None or best == start or best_mm <= start_mm:
        if g.degree(start) != 1:
            log.info(
                "[시점] '%s'가 배관 중간(N%d)에 있지만 끝점 구경 정보가 없어 그대로 사용",
                label, start + 1,
            )
        return start, label

    log.info(
        "[시점] '%s' 위치(N%d)보다 굵은 배관의 끝점이 있음 → 가스 인입점은 "
        "구경이 가장 큰 끝점: N%d (%s 공급배관측)으로 시점 변경",
        label, start + 1, best + 1, best_dia,
    )
    return best, f"인입점({best_dia} 공급측, {label} 상류)"


# 이 주기가 붙은 막다른 분기는 미시공(추후 설치) 배관으로 보고 제외한다
FUTURE_BRANCH_HINTS = ("추후", "PLUG")
FUTURE_BRANCH_RADIUS = 2500.0  # 주기 텍스트에서 분기 끝점을 찾는 반경
FUTURE_BRANCH_PEEL_RADIUS = 1000.0  # 실제로 제거할 조각의 최대 거리 (본관 보호)


def prune_future_branches(g: nx.Graph, texts: list[TextItem]) -> list[str]:
    """'PLUG 마감'/'추후설치' 주기가 붙은 막다른 분기를 배관망에서 제외한다.

    주기에서 가장 가까운 끝점(degree 1)부터 분기점까지 거슬러 올라가며
    제거한다. 분기가 사라져 직선 통과점이 된 노드의 TEE 부속 표시도
    지운다 (더 이상 유량 감소 지점이 아니므로).
    반환: 경고 메시지 목록.
    """
    warnings: list[str] = []
    for item in texts:
        if not any(h in item.text.upper() for h in FUTURE_BRANCH_HINTS):
            continue
        # 주기 텍스트 반경 내의 노드(=미시공 분기 조각)를 통째로 제거하고,
        # 그로 인해 고립된 잔여 노드도 정리한다
        victims = [
            n
            for n in g.nodes
            if math.dist((item.x, item.y), (g.nodes[n]["x"], g.nodes[n]["y"]))
            <= FUTURE_BRANCH_PEEL_RADIUS
        ]
        if not victims:
            continue
        removed_m = 0.0
        removed_edges = 0
        victim_set = set(victims)
        for u, v, data in g.edges(victims, data=True):
            if u in victim_set or v in victim_set:
                removed_m += (
                    data.get("piece_length") or data.get("text_length") or 0.0
                )
                removed_edges += 1
        g.remove_nodes_from(victims)
        isolated = [n for n in g.nodes if g.degree(n) == 0]
        g.remove_nodes_from(isolated)
        if removed_edges:
            log.info(
                "[제외] '%s' 주기 반경 %.0f 내 미시공 분기 제거: 배관 조각 %d개, "
                "주기 길이 합 %.1f m",
                item.text, FUTURE_BRANCH_PEEL_RADIUS, removed_edges, removed_m,
            )
            warnings.append(
                f"'{item.text}' 표기가 있는 미시공 분기(주기 합 {removed_m:.1f}m)를 "
                "구간 계산에서 제외했습니다."
            )
    if not warnings:
        return warnings
    for n in g.nodes:
        if g.degree(n) < 3 and "TEE" in g.nodes[n]["fittings"]:
            g.nodes[n]["fittings"].remove("TEE")
            log.info(
                "[제외] N%d의 TEE 표시 해제: 분기가 제외되어 직선 통과점이 됨", n + 1
            )
    return warnings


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
