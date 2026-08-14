"""
06 - 후보 B0: 규칙 기준선 (모델 없음)

지금 그 업무를 처리할 수 있는 방식이다. 픽셀은 보지 않고 파일명, URL 공유 횟수,
파일 크기만 쓴다. 이것을 후보에 넣지 않으면 새로 만든 것이 쓸 만한지 판단할 기준선이 없다.

기준선에는 최선의 기회를 준다. 두 가지를 돌린다.

  B0a  파일명 + URL 공유 여부만
  B0b  B0a + 파일 크기 임계값
       생성카드와 개인결제는 단색 배경의 글자 그림이라 파일이 작고,
       실물 사진은 크다. S2 안을 파일 크기로 가를 수 있는지 확인한다.
       이 시도가 되면 픽셀을 볼 필요가 없다는 뜻이므로 먼저 확인해야 한다.

임계값은 코드에 박지 않고 인자로 받는다.

사용법:
  python src/06_candidate_b0_rules.py
  python src/06_candidate_b0_rules.py --size-threshold 40000
"""

import argparse
import os
import re
from pathlib import Path

from common import IMG_DIR, OUT_DIR, load_labeled_rows, quick_report, write_predictions


def norm(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()


def predict_b0a(r: dict) -> tuple[str, str]:
    """파일명과 URL 공유 여부만 본다."""
    code = norm(r["판매자상품코드"])
    stem = norm(os.path.splitext(os.path.basename(r["대표이미지 URL"]))[0])
    if code and code in stem:
        return "card_generated", "파일명에 상품코드 있음"
    if int(r["url_share_count"]) >= 2:
        # S2 안을 가를 수 없다. 그 층의 다수 라벨을 찍는다.
        return "payment_placeholder", f"URL을 {r['url_share_count']}건이 공유(다수 라벨 추정)"
    return "real_photo", "URL이 이 상품 전용"


def predict_b0b(r: dict, size_threshold: int) -> tuple[str, str]:
    """B0a에 파일 크기를 더한다. 공유 URL 안에서만 크기로 가른다."""
    pred, why = predict_b0a(r)
    if int(r["url_share_count"]) >= 2:
        size = int(r["bytes"])
        if size >= size_threshold:
            return "category_stock", f"URL 공유 + {size:,}B >= {size_threshold:,}B (사진으로 봄)"
        return "payment_placeholder", f"URL 공유 + {size:,}B < {size_threshold:,}B (글자 그림으로 봄)"
    return pred, why


def sweep_threshold(rows: list[dict]) -> None:
    """S2 안에서 파일 크기가 두 라벨을 가르는지 훑어본다.

    가장 잘 되는 값을 고르는 것이지 검증이 아니다.
    기준선에 유리한 쪽으로 최대한 맞춰 주고도 못 넘으면 그것이 결론이다.
    """
    s2 = [r for r in rows if r["stratum"] == "S2_shared"
          and r["label_true"] in ("payment_placeholder", "category_stock")]
    sizes = sorted(int(r["bytes"]) for r in s2)
    print(f"\nS2 안 {len(s2)}건의 파일 크기로 가를 수 있는지 훑어보기")
    for lab in ("payment_placeholder", "category_stock"):
        v = sorted(int(r["bytes"]) for r in s2 if r["label_true"] == lab)
        if v:
            print(f"  {lab:22s} n={len(v):3d}  최소 {v[0]:>8,}  중앙 {v[len(v)//2]:>8,}  최대 {v[-1]:>8,}")

    best = (0.0, 0)
    for t in sizes:
        hit = sum(
            1 for r in s2
            if (int(r["bytes"]) >= t) == (r["label_true"] == "category_stock")
        )
        if hit / len(s2) > best[0]:
            best = (hit / len(s2), t)
    print(f"  가장 잘 되는 임계값 {best[1]:,}B 에서 정확도 {best[0]:.1%}"
          f"  (표본에 맞춰 고른 값이므로 낙관적으로 읽힌 값이다)")
    return best[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size-threshold", type=int, default=None,
                    help="B0b가 쓸 파일 크기 경계(바이트). 생략하면 표본에서 가장 잘 되는 값을 찾아 쓴다")
    args = ap.parse_args()

    rows = load_labeled_rows()
    best_t = sweep_threshold(rows)
    threshold = args.size_threshold if args.size_threshold is not None else best_t

    for name, fn in (("B0a", lambda r: predict_b0a(r)),
                     ("B0b", lambda r: predict_b0b(r, threshold))):
        preds = []
        for r in rows:
            pred, why = fn(r)
            preds.append({
                "idx": r["idx"], "file": r["file"], "sha1": r.get("sha1", ""),
                "stratum": r["stratum"],
                "label_true": r["label_true"], "pred": pred,
                "score": "",       # 규칙은 점수를 내지 않는다. 그래서 임계값을 걸 수 없다.
                "margin": "",
                "evidence": why,
            })
        out = OUT_DIR / f"predictions_{name}.csv"
        write_predictions(out, preds)
        quick_report(preds, f"{name} 규칙 기준선"
                            + (f" (크기 경계 {threshold:,}B)" if name == "B0b" else ""))

    print("\n규칙은 점수를 내지 않으므로 '확신이 낮으니 사람이 보라'를 표현할 수 없다 (S-4 불가).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
