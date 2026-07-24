"""FR-10: 분석 결과를 JSON / CSV 로 출력한다."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import AnalysisResult


def result_to_json_dict(result: AnalysisResult) -> dict:
    return {
        "source": result.source,
        "start": result.start,
        "pressure": result.pressure,
        "layers": [
            {"name": l.name, "color": l.color, "entity_count": l.entity_count}
            for l in result.layers
        ],
        "paths": result.paths,
        "sections": result.sections,
        "pressure_loss": result.pressure_loss,
        "endpoints": result.endpoints,
        "branches": result.branches,
        "nodes": result.nodes,
        "warnings": result.warnings,
    }


def write_json(result: AnalysisResult, path: str | Path) -> Path:
    path = Path(path)
    path.write_text(
        json.dumps(result_to_json_dict(result), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def write_csv(result: AnalysisResult, path: str | Path) -> Path:
    """흐름 구간 기준 CSV. 구간(sections)이 있으면 구간을, 없으면 조각(paths)을 쓴다."""
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        if result.sections:
            writer.writerow(
                ["순번", "From", "To", "재질", "구경", "길이(m)", "유량감소",
                 "유량(m3/h)", "압력손실(kPa)"]
            )
            for s in result.sections:
                writer.writerow(
                    [
                        s["seq"],
                        s["from"],
                        s["to"],
                        s.get("material") or "",
                        s.get("diameter") or "",
                        s.get("length_m", ""),
                        "Y" if s.get("flow_reduced") else "",
                        s.get("flow_m3h") if s.get("flow_m3h") is not None else "",
                        s.get("pressure_loss_kpa")
                        if s.get("pressure_loss_kpa") is not None
                        else "",
                    ]
                )
            if result.pressure_loss:
                writer.writerow([])
                writer.writerow(
                    ["합계", "", "", "", "", "", "", "",
                     result.pressure_loss["total_loss_kpa"]]
                )
            return path
        writer.writerow(["순번", "From", "To", "재질", "구경", "길이(m)", "분기"])
        branch_set = set(result.branches)
        for i, seg in enumerate(result.paths, start=1):
            writer.writerow(
                [
                    i,
                    seg["from"],
                    seg["to"],
                    seg.get("material") or "",
                    seg.get("diameter") or "",
                    seg.get("length_m", ""),
                    "Y" if seg["to"] in branch_set or seg["from"] in branch_set else "",
                ]
            )
    return path
