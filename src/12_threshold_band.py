"""
12 - 임계값 구간이 실제로 있는지 확인 (성공 기준 S-4)

S-4: 확신이 낮은 건을 사람에게 넘기는 임계값 구간이 있는가
     (넘긴 것 제외 정확도 >= 98% 이면서 넘기는 비율 <= 20%)

임계값을 올리면 두 가지가 함께 움직인다.
  올릴수록 남은 것의 정확도는 오르고
  올릴수록 사람에게 넘기는 양도 는다
두 조건을 함께 만족하는 구간이 있으면 쓸 수 있고, 없으면 없다고 적는다.
임의로 하나 정해 놓고 만족했다고 적지 않는다.

C3는 따로 본다. C3의 점수 열에는 두 성질이 섞여 있다.
  OCR로 판정한 건 -> 글자 신뢰도 (0~1)
  URL 공유로 뒤집은 건 -> 목록에서 온 값이라 1.0 을 넣어 두었다
같은 열이라고 같은 척도가 아니므로, 통째로 임계값을 걸면 뒤집은 건이
언제나 살아남아 정확도가 부풀려진다. 그래서 OCR로 판정한 건만 따로도 잰다.

사용법:
  python src/12_threshold_band.py
"""

import csv
from pathlib import Path

from common import OUT_DIR

TARGET_ACC, MAX_ABSTAIN = 0.98, 0.20
FILES = {
    "C1_ocr": OUT_DIR / "predictions_C1_ocr.csv",
    "C3_ocr_plus_share": OUT_DIR / "predictions_C3_ocr_plus_share.csv",
    "C2b_siglip_rank": OUT_DIR / "predictions_C2b_siglip_rank.csv",
}


def load(p: Path) -> list[dict]:
    with open(p, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("score", "").strip()]


def sweep(rows: list[dict], title: str) -> None:
    n = len(rows)
    if not n:
        print(f"\n[{title}] 점수가 있는 건이 없다")
        return
    vals = sorted({float(r["score"]) for r in rows})
    print(f"\n[{title}]  대상 {n}건 · 서로 다른 점수 {len(vals)}개")
    print(f"  {'임계값':>10s}{'남은 건':>9s}{'넘김비율':>10s}{'남은 것 정확도':>15s}")

    band = []
    curve = []
    for t in vals:
        kept = [r for r in rows if float(r["score"]) >= t]
        if not kept:
            continue
        acc = sum(1 for r in kept if r["pred"] == r["label_true"]) / len(kept)
        ab = 1 - len(kept) / n
        curve.append((t, len(kept), ab, acc))
        if acc >= TARGET_ACC and ab <= MAX_ABSTAIN:
            band.append(t)

    # 전 구간을 다 찍지 않고 12개 지점만 고르게 뽑아 본다
    step = max(1, len(curve) // 12)
    for t, k, ab, acc in curve[::step] + [curve[-1]]:
        ok = acc >= TARGET_ACC and ab <= MAX_ABSTAIN
        print(f"  {t:10.4f}{k:9d}{ab:10.1%}{acc:15.1%}{'  <- 조건 만족' if ok else ''}")

    first_acc, last_acc = curve[0][3], curve[-1][3]
    if band:
        print(f"  => 쓸 수 있는 구간 {min(band):.4f} ~ {max(band):.4f}")
    else:
        print(f"  => 구간 없음")
        if last_acc <= first_acc:
            print(f"     임계값을 올려도 정확도가 오르지 않는다 "
                  f"({first_acc:.1%} -> {last_acc:.1%}).")
            print(f"     점수가 높은 쪽에 틀린 건이 몰려 있다는 뜻이고,")
            print(f"     이 점수는 '맞을 가능성'을 재고 있지 않다.")
        else:
            print(f"     정확도 {TARGET_ACC:.0%}를 넘기려면 {MAX_ABSTAIN:.0%}보다 "
                  f"많이 넘겨야 한다.")


def main() -> int:
    for name, path in FILES.items():
        if not path.exists():
            print(f"[건너뜀] {path.name} 없음")
            continue
        rows = load(path)
        sweep(rows, name)

        if name == "C3_ocr_plus_share":
            ocr_only = [r for r in rows if "목록에서 온 근거" not in r.get("evidence", "")]
            listed = len(rows) - len(ocr_only)
            print(f"\n  위 구간에는 목록으로 뒤집은 {listed}건이 섞여 있다."
                  f" 그 건들은 점수를 1.0으로 넣어 두어 어떤 임계값에도 살아남는다.")
            sweep(ocr_only, "C3 중 OCR로 판정한 건만")

    print("\n" + "=" * 70)
    print("정리")
    print("=" * 70)
    print("  임계값을 걸 수 있으려면 점수가 순위용이 아니라 짝마다 독립된 값이어야 하고,")
    print("  한 열 안의 값이 같은 척도여야 한다. 규칙 후보(B0)는 점수 자체가 없어")
    print("  '확신이 낮으니 사람이 보라'를 표현할 방법이 없다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
