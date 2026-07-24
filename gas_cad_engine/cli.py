"""CLI: python -m gas_cad_engine <file.dwg|file.dxf> [-o outdir]"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from .output import result_to_json_dict, write_csv, write_json
from .pipeline import analyze_file


def _inspect(src: Path) -> int:
    """도면 구조 요약: 레이어별 선분/텍스트 수, 부속품 텍스트, 블록 목록."""
    from collections import Counter

    from .entities import extract_entities
    from .reader import read_drawing
    from .text_parser import parse_text

    doc = read_drawing(src)
    segments, texts, blocks = extract_entities(doc)

    print(f"파일: {src.name}\n")
    print("레이어별 선분 수 (배관 레이어 후보 → -l 옵션으로 지정):")
    seg_counts = Counter(s.layer for s in segments)
    for name, c in seg_counts.most_common():
        total = sum(s.length for s in segments if s.layer == name)
        print(f"  {name:20s} 선분 {c:6d}개  총길이 {total:12.0f}")

    print("\n배관 속성(구경/재질/압력)이 인식된 텍스트:")
    found = False
    for t in texts:
        a = parse_text(t.text)
        if a.material or a.diameter or a.pressure:
            found = True
            print(f"  [{t.layer}] {t.text}")
    if not found:
        print("  (없음)")

    print("\n블록(INSERT):")
    for name, c in Counter(f"{b.name} ({b.kind})" for b in blocks).most_common(15):
        print(f"  {name}: {c}개")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gas-cad-engine",
        description="가스배관 CAD(DWG/DXF) 도면 자동 분석 엔진",
    )
    parser.add_argument("file", help="입력 DWG/DXF 파일")
    parser.add_argument(
        "-o", "--outdir", default=None, help="결과 출력 디렉토리 (기본: 입력 파일 위치)"
    )
    parser.add_argument(
        "-l",
        "--pipe-layers",
        default=None,
        help="배관 레이어명 (쉼표 구분, 예: L2,MECH). 미지정 시 자동 감지",
    )
    parser.add_argument(
        "-b",
        "--bridge",
        type=float,
        default=None,
        help="끊긴 배관 끝점을 이어줄 최대 거리 (도면 단위, 기본 300)",
    )
    parser.add_argument(
        "--flow",
        type=float,
        default=None,
        help="시점 유량 (m³/h). 지정하면 폴 공식으로 압력손실을 계산",
    )
    parser.add_argument(
        "--sg",
        type=float,
        default=0.62,
        help="가스 비중 (기본 0.62=LNG, LPG는 1.5~1.7)",
    )
    parser.add_argument(
        "--unit-scale",
        type=float,
        default=0.001,
        help="도면 단위→m 변환 계수 (mm 도면=0.001, 기본값)",
    )
    parser.add_argument(
        "--inspect",
        action="store_true",
        help="분석 대신 도면 구조(레이어/텍스트/블록)를 요약 출력",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="분석 과정 로그를 콘솔에 출력하지 않음 (로그 파일에는 항상 저장)",
    )
    args = parser.parse_args(argv)

    src = Path(args.file)

    if args.inspect:
        return _inspect(src)
    outdir = Path(args.outdir) if args.outdir else src.parent
    outdir.mkdir(parents=True, exist_ok=True)

    pipe_layers = (
        {l.strip() for l in args.pipe_layers.split(",") if l.strip()}
        if args.pipe_layers
        else None
    )

    # 분석 과정 로그: 콘솔(stderr) + 로그 파일 동시 기록
    log_path = outdir / f"{src.stem}_analysis.log"
    logger = logging.getLogger("gas_cad_engine")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(file_handler)
    if not args.quiet:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(console)

    t0 = time.time()
    result = analyze_file(
        src,
        pipe_layers=pipe_layers,
        bridge_tolerance=args.bridge,
        flow_m3h=args.flow,
        sg=args.sg,
        unit_scale=args.unit_scale,
    )
    elapsed = time.time() - t0

    json_path = write_json(result, outdir / f"{src.stem}_result.json")
    csv_path = write_csv(result, outdir / f"{src.stem}_result.csv")

    print(json.dumps(result_to_json_dict(result), ensure_ascii=False, indent=2))
    print(f"\n분석 시간: {elapsed:.2f}초", file=sys.stderr)
    print(f"JSON: {json_path}", file=sys.stderr)
    print(f"CSV : {csv_path}", file=sys.stderr)
    print(f"로그: {log_path}", file=sys.stderr)
    for w in result.warnings:
        print(f"경고: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
