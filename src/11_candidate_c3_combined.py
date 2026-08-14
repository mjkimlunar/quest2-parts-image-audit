"""
11 - 후보 C3: OCR(픽셀) + URL 공유 횟수(목록)

C1 진단에서 나온 결론을 그대로 코드로 옮긴 것이다.

C1이 틀린 16건은 전부 카테고리공용을 실물사진으로 본 것이었고,
원인은 모델이 약해서가 아니라 **그 그림에 구분할 표시가 없어서**였다.
OIL-FILTER 이미지에는 "대표이미지" 문구가 아예 인쇄돼 있지 않다.

`category_stock`의 정의는 "여러 품번이 공유하는 사진"인데,
공유하고 있다는 사실은 그림 안에 없다. 목록에 있다.
그래서 픽셀에서 나오지 않는 정보를 목록에서 가져와 합친다.

  OCR이 표시를 찾았으면      -> 그 판정을 그대로 쓴다
  OCR이 표시를 못 찾았고
    URL을 2건 이상이 공유하면 -> category_stock (그 품번의 실물이 아니다)
    URL이 그 상품 전용이면    -> real_photo

이 결합은 공짜가 아니다. 정말로 그 품번의 실물인데 우연히 두 상품이 같은 사진을
쓰는 경우를 카테고리공용으로 본다. 표본에 그런 건이 있고, 아래에서 세어 준다.

사용법:
  python src/11_candidate_c3_combined.py
  python src/11_candidate_c3_combined.py --share-threshold 3
"""

import argparse
import json
from pathlib import Path

from common import (LABEL_KO, OUT_DIR, load_labeled_rows, quick_report,
                    write_predictions)
from ocr_rules import classify

OCR_CACHE = OUT_DIR / "ocr_raw.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-conf", type=float, default=0.20)
    ap.add_argument("--mark-threshold", type=float, default=0.30)
    ap.add_argument("--partno-conf", type=float, default=0.0)
    ap.add_argument("--share-threshold", type=int, default=3,
                    help="URL을 이 건수 이상이 공유하면 그 품번의 실물이 아니라고 본다")
    # 기본값이 3인 근거:
    #   처음에는 2로 두었고 표본에서 실물사진 2건(#177 #182)을 카테고리공용으로 잘못 뒤집었다.
    #   전체 자료에서 2건만 공유하는 그림이 몇 장인지 세어 보니 3장뿐이었고(src/13),
    #   3장을 전부 눈으로 확인하니 셋 다 실물사진이었다.
    #     - 82651L8200ABP / AGT  같은 손잡이의 색상 변형
    #     - 86300L8000 / 86300L8000  같은 품번이 두 번 등록된 중복 건
    #     - 86320D9000 / 863533W500  기아 엠블럼 실물 사진
    #   표본에서 고른 값이 아니라 해당 그림 전체(3장)를 다 본 뒤 정한 값이다.
    #   다만 앞으로 2건만 공유하는 카테고리 대표 사진이 새로 생기면 이 값은 다시 봐야 한다.
    args = ap.parse_args()

    if not OCR_CACHE.exists():
        raise SystemExit("[중단] out/ocr_raw.json 이 없다. 07 을 먼저 돌린다")
    cache = json.loads(OCR_CACHE.read_text(encoding="utf-8"))

    rows = load_labeled_rows()
    preds = []
    n_fallback = 0
    for r in rows:
        entry = cache.get(r["file"], {"items": []})
        pred, score, margin, why = classify(
            entry,
            min_conf=args.min_conf,
            mark_threshold=args.mark_threshold,
            partno_conf=args.partno_conf,
        )
        share = int(r["url_share_count"])
        if pred == "real_photo" and share >= args.share_threshold:
            pred = "category_stock"
            score = 1.0        # 목록에서 온 값이라 OCR 점수와 성질이 다르다
            why = (f"OCR에서 표시를 못 찾았으나 같은 URL을 {share}건이 공유 "
                   f"(목록에서 온 근거, OCR 점수 아님)")
            n_fallback += 1
        preds.append({
            "idx": r["idx"], "file": r["file"], "sha1": r.get("sha1", ""),
            "stratum": r["stratum"], "label_true": r["label_true"], "pred": pred,
            "score": f"{score:.6f}", "margin": f"{margin:.6f}", "evidence": why,
        })

    write_predictions(OUT_DIR / "predictions_C3_ocr_plus_share.csv", preds)
    quick_report(preds, f"C3 OCR + URL공유(>={args.share_threshold})")

    print(f"\nURL 공유 근거로 뒤집은 건 {n_fallback}건")
    hurt = [p for p in preds
            if p["label_true"] == "real_photo" and p["pred"] == "category_stock"]
    if hurt:
        print(f"그중 잘못 뒤집은 건 {len(hurt)}건 - 정말 그 품번의 실물인데 "
              f"우연히 URL을 공유하는 경우다")
        for p in hurt:
            print(f"  #{p['idx']}  {p['evidence'][:70]}")
    print("\n[읽을 때 주의] score 열에 두 성질이 섞여 있다.")
    print("  OCR 판정은 글자 신뢰도이고, 뒤집은 건의 1.0 은 목록에서 온 값이다.")
    print("  같은 열에 있다고 같은 척도가 아니므로 임계값을 통째로 걸면 안 된다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
