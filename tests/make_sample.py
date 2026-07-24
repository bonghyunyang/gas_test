"""테스트용 가스배관 샘플 DXF 생성.

배치 (단위: mm):
    Meter(0,0) ── N ── (5000,0) Tee ── (10000,0) 종점A
                            │
                        (5000,4000) 종점B (Valve)
"""

from __future__ import annotations

from pathlib import Path

import ezdxf


def make_sample_dxf(path: str | Path) -> Path:
    doc = ezdxf.new("R2018")
    doc.layers.add("GAS_PIPE", color=1)
    doc.layers.add("TEXT", color=3)
    doc.layers.add("SYMBOL", color=5)

    for name in ("GAS_METER", "TEE", "BALL_VALVE"):
        doc.blocks.new(name=name)

    msp = doc.modelspace()

    # 배관
    msp.add_line((0, 0), (5000, 0), dxfattribs={"layer": "GAS_PIPE"})
    msp.add_line((5000, 0), (10000, 0), dxfattribs={"layer": "GAS_PIPE"})
    msp.add_line((5000, 0), (5000, 4000), dxfattribs={"layer": "GAS_PIPE"})

    # 부속품 블록
    msp.add_blockref("GAS_METER", (0, 0), dxfattribs={"layer": "SYMBOL"})
    msp.add_blockref("TEE", (5000, 0), dxfattribs={"layer": "SYMBOL"})
    msp.add_blockref("BALL_VALVE", (5000, 4000), dxfattribs={"layer": "SYMBOL"})

    # 텍스트: 구경/재질/길이/압력
    msp.add_text(
        "SGP 50A L=5.0", dxfattribs={"layer": "TEXT"}
    ).set_placement((2500, 200))
    msp.add_text(
        "SGP 25A L=5.0", dxfattribs={"layer": "TEXT"}
    ).set_placement((7500, 200))
    msp.add_text(
        "PE 25A L=4.0", dxfattribs={"layer": "TEXT"}
    ).set_placement((5200, 2000))
    msp.add_text(
        "공급압력 2.3kPa", dxfattribs={"layer": "TEXT"}
    ).set_placement((0, 5000))

    path = Path(path)
    doc.saveas(str(path))
    return path


if __name__ == "__main__":
    out = make_sample_dxf(Path(__file__).parent / "sample_gas.dxf")
    print(f"생성: {out}")
