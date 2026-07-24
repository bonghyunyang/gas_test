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
    """|순번|From|To|재질|구경|길이|분기| 형식의 CSV를 출력한다."""
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["순번", "From", "To", "재질", "구경", "길이", "분기"])
        branch_set = set(result.branches)
        for i, seg in enumerate(result.paths, start=1):
            writer.writerow(
                [
                    i,
                    seg["from"],
                    seg["to"],
                    seg.get("material") or "",
                    seg.get("diameter") or "",
                    seg.get("length", ""),
                    "Y" if seg["to"] in branch_set or seg["from"] in branch_set else "",
                ]
            )
    return path
