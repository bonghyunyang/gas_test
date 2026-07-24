"""가스 흐름 기준 구간(Section) 생성.

시점→종점 경로를 따라가며 배관 속성(재질/구경)을 전파하고,
다음 지점에서 구간을 끊는다.

- 재질 또는 구경이 바뀌는 지점 (레듀샤/T-F 등)
- 유량 감소 포인트: 분기점(degree >= 3) 또는 TEE
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import networkx as nx

# 구간을 끊는 유량 감소 부속 (분기)
FLOW_REDUCING_FITTINGS = {"TEE"}
# 구경/재질 변경 부속
CHANGE_FITTINGS = {"REDUCER", "TF"}


@dataclass
class Section:
    """흐름 순서 한 구간: 재질/구경이 동일하고 분기가 없는 연속 배관."""

    seq: int
    from_node: str
    to_node: str
    material: str | None
    diameter: str | None
    length: float
    fittings: list[str] = field(default_factory=list)
    flow_reduced: bool = False  # 이 구간이 끝나는 지점이 유량 감소 포인트인가
    pressure_loss: float | None = None  # kPa (계산 시)
    flow: float | None = None  # m³/h (계산 시)


def diameter_mm(diameter: str | None) -> float | None:
    """'50A' / '63mm' → 호칭경 숫자(mm)."""
    if not diameter:
        return None
    m = re.search(r"([\d.]+)", diameter)
    return float(m.group(1)) if m else None


def _node_name(n: int) -> str:
    return f"N{n + 1}"


def build_sections(g: nx.Graph, start: int, endpoints: list[int]) -> list[Section]:
    """시점에서 모든 종점까지 흐름을 따라가며 구간을 만든다.

    속성(재질/구경)은 흐름 방향으로 전파된다: 라벨이 없는 배관은
    직전 구간의 재질/구경을 이어받는다 (구경 변경 부속이 없는 한).
    """
    sections: list[Section] = []
    visited_edges: set[frozenset] = set()
    seq = 0

    def walk(node: int, material: str | None, diameter: str | None) -> None:
        nonlocal seq
        for nxt in g.neighbors(node):
            key = frozenset((node, nxt))
            if key in visited_edges:
                continue
            # 이 방향으로 새 구간 시작
            cur_mat, cur_dia = material, diameter
            sec_len = 0.0
            sec_fittings: list[str] = []
            sec_start = node
            cur, prev = nxt, node
            while True:
                ekey = frozenset((prev, cur))
                visited_edges.add(ekey)
                data = g.edges[prev, cur]
                # 새 라벨이 있으면 그 지점부터 속성 갱신
                new_mat = data.get("material")
                new_dia = data.get("diameter")
                attr_changed = (new_mat and new_mat != cur_mat) or (
                    new_dia and new_dia != cur_dia
                )
                if attr_changed and sec_len > 0:
                    # 속성이 바뀌는 배관을 만남 → 여기서 구간을 끊고
                    # 바뀐 배관부터 새 구간으로 다시 걷는다
                    visited_edges.discard(ekey)
                    seq += 1
                    sections.append(
                        Section(
                            seq=seq,
                            from_node=_node_name(sec_start),
                            to_node=_node_name(prev),
                            material=cur_mat,
                            diameter=cur_dia,
                            length=sec_len,
                            fittings=sorted(set(sec_fittings)),
                        )
                    )
                    walk(prev, cur_mat, cur_dia)
                    break
                cur_mat = new_mat or cur_mat
                cur_dia = new_dia or cur_dia
                sec_len += data.get("text_length") or data["length"]
                sec_fittings.extend(g.nodes[cur]["fittings"])

                degree = g.degree(cur)
                node_fit = set(g.nodes[cur]["fittings"])
                is_branch = degree >= 3 or (node_fit & FLOW_REDUCING_FITTINGS)
                is_change = bool(node_fit & CHANGE_FITTINGS)
                is_end = degree == 1

                if is_end or is_branch or is_change:
                    seq += 1
                    sections.append(
                        Section(
                            seq=seq,
                            from_node=_node_name(sec_start),
                            to_node=_node_name(cur),
                            material=cur_mat,
                            diameter=cur_dia,
                            length=sec_len,
                            fittings=sorted(set(sec_fittings)),
                            flow_reduced=bool(is_branch),
                        )
                    )
                    if not is_end:
                        walk(cur, cur_mat, cur_dia)
                    break

                # degree 2 통과점: 계속 진행
                nxt2 = next(n for n in g.neighbors(cur) if n != prev)
                prev, cur = cur, nxt2

    walk(start, None, None)
    return sections
