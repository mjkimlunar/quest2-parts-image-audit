"""
07 - 후보 C1: OCR로 그림 안의 글자를 읽고 종류를 가른다

이 후보의 발상은 이렇다. 네 종류를 가르는 결정적인 표시가 그림 안에 글자로 적혀 있다.

  생성카드     "Part No : 87610 - 3R801ABT" 라고 인쇄돼 있다
  개인결제     "개인결제" 라고 크게 적혀 있다
  카테고리공용  "상품의 이해를 돕기 위한 대표이미지 입니다" 라는 문구가 붙어 있다
  실물사진     위 표시가 없다. 글자가 있어도 부품 라벨의 글자다

그래서 글자를 읽어 표시를 찾는다. AI가 하는 일은 글자 인식이고,
읽어 낸 글자를 라벨로 옮기는 것은 얇은 규칙이다. 이 경계를 흐리지 않기 위해
원시 OCR 결과(문자열 + 좌표 + 신뢰도)를 따로 파일로 남긴다.

OCR 엔진은 easyocr(한국어+영어)을 쓴다. 볼트에서 다룬 Tesseract는 별도 시스템 설치와
한국어 학습 데이터가 필요해 pip만으로 재현되지 않는다. 엔진이 달라지면 결과도 달라지므로
사용한 엔진과 판본을 결과 파일에 함께 적는다.

단계를 나눠 둔다. OCR은 오래 걸리므로 결과를 캐시에 남기고,
분류 규칙만 바꿀 때는 --skip-ocr 로 캐시를 다시 쓴다.

사용법:
  python src/07_candidate_c1_ocr.py                 # OCR 실행 + 분류
  python src/07_candidate_c1_ocr.py --skip-ocr      # 캐시 재사용, 분류만 다시
  python src/07_candidate_c1_ocr.py --overlay       # 글자 상자를 그린 이미지도 저장
"""

import argparse
import json
import time
from pathlib import Path

from common import (IMG_DIR, OUT_DIR, load_labeled_rows, quick_report,
                    write_predictions)
# 읽어 낸 글자를 라벨로 옮기는 규칙은 따로 뺐다. 10(전체 대기열)이 같은 규칙을 쓴다.
from ocr_rules import classify, text_coverage

OCR_CACHE = OUT_DIR / "ocr_raw.json"
OVERLAY_DIR = OUT_DIR / "ocr_overlay"


def run_ocr(rows: list[dict], max_side: int, gpu: bool) -> dict:
    """이미지마다 글자를 읽어 원시 결과를 남긴다."""
    import easyocr
    import numpy as np
    from PIL import Image

    reader = easyocr.Reader(["ko", "en"], gpu=gpu, verbose=False)
    cache: dict[str, dict] = {}
    if OCR_CACHE.exists():
        cache = json.loads(OCR_CACHE.read_text(encoding="utf-8"))
        print(f"기존 캐시 {len(cache)}건을 이어서 씀 (다시 읽지 않음)")

    t0 = time.time()
    todo = [r for r in rows if r["file"] and r["file"] not in cache]
    print(f"OCR 대상 {len(todo)}건 (전체 {len(rows)}건)")

    for i, r in enumerate(todo, 1):
        path = IMG_DIR / r["file"]
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                w0, h0 = im.size
                # 큰 사진은 줄여서 읽는다. 표시 글자는 크게 인쇄돼 있어 줄여도 남는다.
                if max(im.size) > max_side:
                    im.thumbnail((max_side, max_side), Image.LANCZOS)
                arr = np.array(im)
                w, h = im.size
            res = reader.readtext(arr)
            cache[r["file"]] = {
                "orig_size": [w0, h0],
                "read_size": [w, h],
                # 좌표와 신뢰도를 버리지 않는다. 어디서 읽었는지 되짚을 수 있어야 한다.
                "items": [
                    {"text": t, "conf": float(c),
                     "box": [[float(x), float(y)] for x, y in box]}
                    for box, t, c in res
                ],
            }
        except Exception as e:  # noqa: BLE001
            cache[r["file"]] = {"error": f"{type(e).__name__}: {e}", "items": []}

        if i % 20 == 0 or i == len(todo):
            el = time.time() - t0
            # flush=True 가 없으면 출력을 파이프로 넘길 때 버퍼에 갇혀
            # 다 끝날 때까지 진행 상황이 보이지 않는다
            print(f"  {i}/{len(todo)}  {el / 60:.1f}분 경과  ({el / i:.1f}초/장) "
                  f"남은 예상 {(len(todo) - i) * el / i / 60:.0f}분", flush=True)

    OCR_CACHE.parent.mkdir(parents=True, exist_ok=True)
    OCR_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    print(f"원시 OCR -> {OCR_CACHE}  ({OCR_CACHE.stat().st_size / 1e6:.1f} MB)")
    return cache


def draw_overlays(rows: list[dict], cache: dict, limit: int,
                  only: set[str] | None = None) -> None:
    """읽은 글자 상자를 원본에 그린다. 숫자만 보고 판단하지 않기 위한 검산.

    only 를 주면 그 색인만 그린다. 틀린 건을 눈으로 볼 때 쓴다.
    """
    from PIL import Image, ImageDraw

    OVERLAY_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    for r in rows:
        if only is not None and r["idx"] not in only:
            continue
        entry = cache.get(r["file"])
        if not entry or not entry.get("items"):
            continue
        with Image.open(IMG_DIR / r["file"]) as im:
            im = im.convert("RGB")
            im = im.resize(tuple(entry["read_size"]), Image.LANCZOS)
            d = ImageDraw.Draw(im)
            for it in entry["items"]:
                pts = [tuple(p) for p in it["box"]]
                # 신뢰도가 높은 상자는 초록, 낮은 상자는 빨강
                color = (20, 160, 60) if it["conf"] >= 0.5 else (220, 40, 40)
                d.line(pts + [pts[0]], fill=color, width=2)
            im.save(OVERLAY_DIR / f"{r['idx']}_{r['label_true']}.jpg", quality=85)
        n += 1
        if n >= limit:
            break
    print(f"오버레이 {n}장 -> {OVERLAY_DIR}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-ocr", action="store_true", help="캐시만 쓰고 OCR을 다시 돌리지 않음")
    ap.add_argument("--max-side", type=int, default=1000, help="읽기 전에 줄일 최대 변 길이")
    ap.add_argument("--min-conf", type=float, default=0.20,
                    help="이 신뢰도 미만의 글자 조각은 근거로 쓰지 않음")
    ap.add_argument("--mark-threshold", type=float, default=0.30,
                    help="표시 글자의 신뢰도가 이 값 이상이어야 그 라벨로 판정한다")
    ap.add_argument("--partno-conf", type=float, default=0.0,
                    help="부품번호 형식만 보고 생성카드로 볼 때 줄 점수. 0이면 끔 (기본)")
    ap.add_argument("--gpu", action="store_true", help="GPU 사용 (이 PC는 CUDA 없음)")
    ap.add_argument("--overlay", action="store_true", help="글자 상자를 그린 이미지 저장")
    ap.add_argument("--overlay-limit", type=int, default=60)
    ap.add_argument("--overlay-idx", default="",
                    help="쉼표로 구분한 색인만 그린다 (예: 111,15,201). 틀린 건을 볼 때")
    args = ap.parse_args()

    rows = load_labeled_rows()

    if args.skip_ocr:
        if not OCR_CACHE.exists():
            raise SystemExit("[중단] 캐시가 없다. --skip-ocr 없이 한 번 돌려야 한다")
        cache = json.loads(OCR_CACHE.read_text(encoding="utf-8"))
        print(f"캐시 {len(cache)}건 재사용")
    else:
        cache = run_ocr(rows, args.max_side, args.gpu)

    t0 = time.time()
    preds = []
    for r in rows:
        entry = cache.get(r["file"], {"items": []})
        pred, score, margin, why = classify(
            entry,
            min_conf=args.min_conf,
            mark_threshold=args.mark_threshold,
            partno_conf=args.partno_conf,
        )
        preds.append({
            "idx": r["idx"], "file": r["file"], "sha1": r.get("sha1", ""),
            "stratum": r["stratum"],
            "label_true": r["label_true"], "pred": pred,
            "score": f"{score:.6f}",     # 반올림하지 않는다. 임계값을 정할 때 쓴다.
            "margin": f"{margin:.6f}",
            "evidence": why,
        })
    print(f"분류 {len(preds)}건 {time.time() - t0:.2f}초")

    write_predictions(OUT_DIR / "predictions_C1_ocr.csv", preds)
    quick_report(preds, "C1 OCR")

    if args.overlay:
        only = ({s.strip() for s in args.overlay_idx.split(",") if s.strip()}
                or None)
        draw_overlays(rows, cache, args.overlay_limit, only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
