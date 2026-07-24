"""Gas CAD Intelligence Engine.

DWG/DXF 가스배관 도면을 분석하여 배관 네트워크(Graph)를 생성하고
JSON/CSV 결과를 출력하는 엔진.
"""

__version__ = "0.1.0"

from .pipeline import analyze_file  # noqa: F401
