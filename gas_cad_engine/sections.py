"""가스 흐름 기준 구간(Section) 생성.

시점→종점 경로를 따라가며 배관 속성(재질/구경)을 전파하고,
다음 지점에서 구간을 끊는다.

- 재질 또는 구경이 바뀌는 지점 (레듀샤/T-F 등)
- 유량 감소 포인트: 분기점(degree >= 3) 또는 TEE
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

import networkx as nx

log = logging.getLogger("gas_cad_engine.sections")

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
    length: float  # m (실연장: 도면에서 잰 배관 길이, 부속 환산길이 미포함)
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


def has_piece_lengths(g: nx.Graph) -> bool:
    """조각 길이 주기('0.3' 등)가 하나라도 매칭된 도면인가.

    주기가 있는 계통도는 축척대로 그려지지 않으므로,
    길이는 주기 합산만 쓰고 기하 길이는 무시한다.
    """
    return any(d.get("piece_length") is not None for _, _, d in g.edges(data=True))


def edge_length_m(data: dict, unit_scale: float, annotated: bool) -> float:
    """배관 조각 하나의 실연장(m).

    annotated(주기 기반) 도면: 조각 주기 합 > L= 표기 > 0 (주기 없는 조각은
    브리지/심볼 자리로 간주). 일반 도면: L= 표기 > 기하 길이 × unit_scale.
    """
    if annotated:
        if data.get("piece_length") is not None:
            return data["piece_length"]
        if data.get("text_length") is not None:
            return data["text_length"]
        return 0.0
    return data.get("text_length") or data["length"] * unit_scale


def build_sections(
    g: nx.Graph, start: int, endpoints: list[int], unit_scale: float = 0.001
) -> list[Section]:
    """시점에서 모든 종점까지 흐름을 따라가며 구간을 만든다.

    구간 길이는 m 단위 실연장이다: 배관에 'L=5.0' 표기 길이(m)가 있으면
    그 값을, 없으면 도면에서 잰 기하 길이 × unit_scale(mm 도면=0.001)을 쓴다.
    부속품 환산길이는 포함하지 않는다.

    속성(재질/구경)은 흐름 방향으로 전파된다: 라벨이 없는 배관은
    직전 구간의 재질/구경을 이어받고, 아직 라벨을 만나지 못한 구간은
    처음 만나는 라벨을 구간 전체에 소급 적용한다 (라벨은 보통 배관
    중간에 한 번만 표기되므로). 서로 다른 라벨로 바뀔 때만 구간을 끊는다.
    """
    sections: list[Section] = []
    visited_edges: set[frozenset] = set()
    seq = 0
    annotated = has_piece_lengths(g)
    if annotated:
        log.info(
            "  길이 기준: 도면에 조각별 길이 주기(m)가 있음 → 주기 합산 사용 "
            "(계통도 축척 무시)"
        )
    else:
        log.info(
            "  길이 기준: 길이 주기 없음 → 도면에서 잰 기하 길이 × %g (m 환산)",
            unit_scale,
        )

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
            log.info(
                "  [걷기] %s에서 새 구간 시작 → %s 방향 (승계 속성: 재질=%s, 구경=%s)",
                _node_name(node), _node_name(nxt), material or "없음", diameter or "없음",
            )
            while True:
                ekey = frozenset((prev, cur))
                visited_edges.add(ekey)
                data = g.edges[prev, cur]
                # 새 라벨이 있으면 그 지점부터 속성 갱신
                new_mat = data.get("material")
                new_dia = data.get("diameter")
                if (new_mat and new_mat != cur_mat) or (new_dia and new_dia != cur_dia):
                    log.info(
                        "    %s-%s 배관에서 라벨 발견: %s %s (현재 구간 속성: %s %s)",
                        _node_name(prev), _node_name(cur),
                        new_mat or "-", new_dia or "-",
                        cur_mat or "?", cur_dia or "?",
                    )
                # 구간 절단은 '알고 있던 라벨'과 '새 라벨'이 서로 다를 때만.
                # 아직 라벨이 없던 구간(None)은 처음 만난 라벨을 소급 적용한다.
                attr_changed = (new_mat and cur_mat and new_mat != cur_mat) or (
                    new_dia and cur_dia and new_dia != cur_dia
                )
                if attr_changed and sec_len > 0:
                    # 속성이 바뀌는 배관을 만남 → 여기서 구간을 끊고
                    # 바뀐 배관부터 새 구간으로 다시 걷는다
                    visited_edges.discard(ekey)
                    seq += 1
                    log.info(
                        "  [구간 %d 확정] %s→%s: %s %s, 길이 %.2f m — 절단 사유: "
                        "재질/구경 변경 (%s %s → %s %s)",
                        seq, _node_name(sec_start), _node_name(prev),
                        cur_mat or "?", cur_dia or "?", sec_len,
                        cur_mat or "?", cur_dia or "?",
                        new_mat or cur_mat or "?", new_dia or cur_dia or "?",
                    )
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
                sec_len += edge_length_m(data, unit_scale, annotated)
                sec_fittings.extend(g.nodes[cur]["fittings"])

                degree = g.degree(cur)
                node_fit = set(g.nodes[cur]["fittings"])
                is_branch = degree >= 3 or (node_fit & FLOW_REDUCING_FITTINGS)
                is_change = bool(node_fit & CHANGE_FITTINGS)
                is_end = degree == 1

                if is_end or is_branch or is_change:
                    seq += 1
                    reason = (
                        "종점 도달 (연결 배관 1개)"
                        if is_end
                        else f"유량 감소 포인트 (분기, 연결 배관 {degree}개"
                        + (f", 부속 {sorted(node_fit & FLOW_REDUCING_FITTINGS)}" if node_fit & FLOW_REDUCING_FITTINGS else "")
                        + ")"
                        if is_branch
                        else f"구경 변경 부속 {sorted(node_fit & CHANGE_FITTINGS)}"
                    )
                    log.info(
                        "  [구간 %d 확정] %s→%s: %s %s, 길이 %.2f m — 절단 사유: %s",
                        seq, _node_name(sec_start), _node_name(cur),
                        cur_mat or "?", cur_dia or "?", sec_len, reason,
                    )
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
    if annotated:
        sections = _consolidate(sections)
    return sections


def _consolidate(sections: list[Section]) -> list[Section]:
    """주기 기반 도면의 구간 정리.

    계통도의 이중선·심볼 지그재그·G.L선 등이 만든 가짜 분기 때문에
    생긴 0m 구간을 제거하고, 같은 재질/구경으로 이어지는 구간을
    병합한다. 실제 분기(한 지점에 살아있는 구간 3개 이상)는 유지한다.
    """
    zero = [s for s in sections if s.length <= 1e-6]
    live = [s for s in sections if s.length > 1e-6]
    if zero:
        log.info(
            "  [정리] 길이 주기가 없는 0 m 구간 %d개 제거 (심볼/이중선/보조선)",
            len(zero),
        )

    # 0 m 구간(및 각 구간 자체)의 양 끝을 같은 접점 그룹으로 묶는다
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        parent[find(a)] = find(b)

    for s in zero:
        union(s.from_node, s.to_node)

    def compatible(a: Section, b: Section) -> bool:
        mat_ok = not a.material or not b.material or a.material == b.material
        dia_ok = not a.diameter or not b.diameter or a.diameter == b.diameter
        return mat_ok and dia_ok

    STUB_ABSORB_MAX_M = 1.0  # 이보다 짧은 막다른 가지는 본관에 흡수

    changed = True
    while changed:
        changed = False
        # 접점 그룹별로 닿아 있는 구간 수를 센다
        touch: dict[str, list[Section]] = {}
        for s in live:
            for node in (s.from_node, s.to_node):
                touch.setdefault(find(node), []).append(s)

        # 짧은 막다른 가지(반대쪽 끝이 어디에도 안 닿음)를 본관에 흡수
        for grp, secs in touch.items():
            if len(secs) < 3:
                continue
            for s in secs:
                outer = s.from_node if find(s.to_node) == grp else s.to_node
                is_stub = len(touch.get(find(outer), [])) == 1
                if not (is_stub and s.length < STUB_ABSORB_MAX_M):
                    continue
                host = next(
                    (h for h in secs if h is not s and compatible(h, s)), None
                )
                if host is None:
                    continue
                log.info(
                    "  [정리] 막다른 가지 %s→%s (%.2f m)를 %s→%s 구간에 흡수",
                    s.from_node, s.to_node, s.length,
                    host.from_node, host.to_node,
                )
                host.length += s.length
                host.material = host.material or s.material
                host.diameter = host.diameter or s.diameter
                host.fittings = sorted(set(host.fittings + s.fittings))
                live.remove(s)
                changed = True
                break
            if changed:
                break
        if changed:
            continue

        for grp, secs in touch.items():
            if len(secs) != 2 or secs[0] is secs[1]:
                continue
            a, b = secs
            if not compatible(a, b):
                continue
            # a에 b를 흡수: 바깥쪽 끝점끼리 연결
            a_out = a.from_node if find(a.to_node) == grp else a.to_node
            b_out = b.to_node if find(b.from_node) == grp else b.from_node
            log.info(
                "  [정리] 구간 병합: %s→%s (%s %s, %.2f m) + %s→%s (%s %s, %.2f m)",
                a.from_node, a.to_node, a.material or "?", a.diameter or "?",
                a.length,
                b.from_node, b.to_node, b.material or "?", b.diameter or "?",
                b.length,
            )
            a.from_node, a.to_node = a_out, b_out
            a.material = a.material or b.material
            a.diameter = a.diameter or b.diameter
            a.length += b.length
            a.fittings = sorted(set(a.fittings + b.fittings))
            a.flow_reduced = a.flow_reduced or b.flow_reduced
            live.remove(b)
            changed = True
            break

    # 유량 감소 표시 재계산: 정리 후에도 실제 분기(한 접점에 구간 3개
    # 이상)가 남아 있는 경우만 유지한다
    touch_count: dict[str, int] = {}
    for s in live:
        for node in (s.from_node, s.to_node):
            g_id = find(node)
            touch_count[g_id] = touch_count.get(g_id, 0) + 1
    for s in live:
        s.flow_reduced = any(
            touch_count.get(find(n), 0) >= 3 for n in (s.from_node, s.to_node)
        )

    for i, s in enumerate(live, start=1):
        s.seq = i
    return live
