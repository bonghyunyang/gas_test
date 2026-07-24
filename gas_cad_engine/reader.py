"""FR-01: DWG/DXF 파일을 읽어 Drawing 객체를 반환한다.

DXF는 ezdxf로 직접 읽는다.
DWG는 ODA File Converter가 설치되어 있으면 DXF로 변환 후 읽는다.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import ezdxf
from ezdxf.document import Drawing

ODA_CANDIDATES = [
    "ODAFileConverter",
    "/Applications/ODAFileConverter.app/Contents/MacOS/ODAFileConverter",
]


class UnsupportedFileError(Exception):
    pass


def _find_oda_converter() -> str | None:
    for cand in ODA_CANDIDATES:
        if shutil.which(cand) or Path(cand).exists():
            return cand
    return None


def _convert_with_oda(converter: str, dwg_path: Path) -> Path:
    out_dir = Path(tempfile.mkdtemp(prefix="gascad_"))
    in_dir = Path(tempfile.mkdtemp(prefix="gascad_in_"))
    shutil.copy(dwg_path, in_dir / dwg_path.name)
    # ODAFileConverter <in> <out> <outver> <outtype> <recurse> <audit> [filter]
    subprocess.run(
        [converter, str(in_dir), str(out_dir), "ACAD2018", "DXF", "0", "1"],
        check=True,
        capture_output=True,
    )
    dxf_path = out_dir / (dwg_path.stem + ".dxf")
    if not dxf_path.exists():
        raise UnsupportedFileError(f"DWG → DXF 변환 실패: {dwg_path}")
    return dxf_path


def _convert_with_libredwg(dwg_path: Path) -> Path:
    out_dir = Path(tempfile.mkdtemp(prefix="gascad_"))
    dxf_path = out_dir / (dwg_path.stem + ".dxf")
    proc = subprocess.run(
        ["dwg2dxf", "-y", "-o", str(dxf_path), str(dwg_path)],
        capture_output=True,
        text=True,
    )
    if not dxf_path.exists() or dxf_path.stat().st_size == 0:
        raise UnsupportedFileError(
            f"DWG → DXF 변환 실패 (dwg2dxf): {proc.stderr[:500]}"
        )
    return dxf_path


def _convert_dwg_to_dxf(dwg_path: Path) -> Path:
    oda = _find_oda_converter()
    if oda:
        return _convert_with_oda(oda, dwg_path)
    if shutil.which("dwg2dxf"):
        return _convert_with_libredwg(dwg_path)
    raise UnsupportedFileError(
        "DWG 변환기를 찾을 수 없습니다. 다음 중 하나를 설치하세요:\n"
        "  1) brew install libredwg  (오픈소스)\n"
        "  2) ODA File Converter: "
        "https://www.opendesign.com/guestfiles/oda_file_converter"
    )


def read_drawing(path: str | Path) -> Drawing:
    """DWG 또는 DXF 파일을 읽어 ezdxf Drawing 객체를 반환한다."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()
    if suffix == ".dxf":
        return ezdxf.readfile(str(path))
    if suffix == ".dwg":
        dxf_path = _convert_dwg_to_dxf(path)
        return ezdxf.readfile(str(dxf_path))
    raise UnsupportedFileError(f"지원하지 않는 파일 형식: {suffix} (DWG/DXF만 지원)")
