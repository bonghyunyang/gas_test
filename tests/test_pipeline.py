"""파이프라인 통합 테스트: 샘플 DXF → 분석 → JSON/CSV 검증."""

import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from gas_cad_engine import analyze_file
from gas_cad_engine.output import write_csv, write_json
from gas_cad_engine.text_parser import parse_text
from tests.make_sample import make_sample_dxf


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    dxf = make_sample_dxf(tmp_path_factory.mktemp("dxf") / "sample.dxf")
    return analyze_file(dxf)


def test_start_is_meter(result):
    assert result.start == "Gas Meter"


def test_pressure(result):
    assert result.pressure == 2.3


def test_two_endpoints(result):
    assert len(result.endpoints) == 2


def test_one_branch(result):
    assert len(result.branches) == 1


def test_three_path_segments(result):
    assert len(result.paths) == 3


def test_edge_attributes(result):
    materials = {p["material"] for p in result.paths}
    diameters = {p["diameter"] for p in result.paths}
    assert materials == {"SGP", "PE"}
    assert diameters == {"50A", "25A"}
    # 텍스트 길이(L=5.0 등, m)가 기하 길이(5000 도면단위)보다 우선 적용됨
    assert all(p["length_m"] in (5.0, 4.0) for p in result.paths)


def test_fittings_detected(result):
    all_fittings = {f for p in result.paths for f in p["fittings"]}
    assert "METER" in all_fittings
    assert "TEE" in all_fittings
    assert "VALVE" in all_fittings


def test_layers(result):
    names = {l.name for l in result.layers}
    assert {"GAS_PIPE", "TEXT", "SYMBOL"} <= names
    gas = next(l for l in result.layers if l.name == "GAS_PIPE")
    assert gas.entity_count == 3


def test_outputs(result, tmp_path):
    jp = write_json(result, tmp_path / "r.json")
    cp = write_csv(result, tmp_path / "r.csv")
    data = json.loads(jp.read_text(encoding="utf-8"))
    assert data["pressure"] == 2.3
    assert len(data["paths"]) == 3
    rows = list(csv.reader(cp.open(encoding="utf-8-sig")))
    assert rows[0][:6] == ["순번", "From", "To", "재질", "구경", "길이(m)"]
    assert len(rows) >= 4


def test_sections(result):
    # 샘플: 계량기 → Tee(분기) 이후 50A/25A 구간 → 종점 2개 = 3개 구간
    assert len(result.sections) == 3
    first = result.sections[0]
    assert first["material"] == "SGP"
    assert first["diameter"] == "50A"
    # Tee 노드에서 유량 감소 표시
    assert any(s["flow_reduced"] for s in result.sections)


def test_pressure_loss_calculation():
    from gas_cad_engine.pressure import pole_loss_kpa

    # 폴 공식 검증: Q=2.4m³/h, 20A(안지름 21.9mm), L=10m, S=0.62
    loss = pole_loss_kpa(2.4, "20A", 10.0, 0.62)
    # H = 2.4² * 0.62 * 10 / (0.707² * 2.19⁵) = 1.4235 mmH2O ≈ 0.01396 kPa
    assert loss is not None
    assert abs(loss - 0.014) < 0.002


@pytest.mark.parametrize(
    "text,material,diameter,length,pressure",
    [
        ("SGP 50A L=12.3", "SGP", "50A", 12.3, None),
        ("PE관 DN25", "PE", "25A", None, None),
        ("Ø32 스테인리스", "SUS", "32A", None, None),
        ("공급압력 2.3kPa", None, None, None, 2.3),
        ("P=1.0", None, None, None, 1.0),
    ],
)
def test_text_parser(text, material, diameter, length, pressure):
    attrs = parse_text(text)
    assert attrs.material == material
    assert attrs.diameter == diameter
    assert attrs.length == length
    assert attrs.pressure == pressure
