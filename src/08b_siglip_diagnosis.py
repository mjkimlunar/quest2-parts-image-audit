"""
08b - C2가 왜 한쪽으로 쏠렸는지 확인하고, 더 나은 읽는 법이 있는지 본다

C2는 표본 정확도 27.7%가 나왔고 거의 전부를 카테고리공용으로 찍었다.
결론을 내리기 전에 두 가지를 가른다.

  (가) 모델이 이 그림들을 실제로 구분하지 못한다
  (나) 모델은 구분하는데 내가 점수를 잘못 읽었다

(나)일 가능성이 있는 이유: SigLIP의 sigmoid 값은 짝마다 독립이라
문장이 길거나 흔한 표현이면 어느 그림에나 높게 나온다. 라벨마다 문장이 다르므로
"어느 라벨의 문장이 대체로 높은가"가 "어느 라벨이 맞는가"를 덮어 버릴 수 있다.

그래서 같은 원시 점수를 세 가지로 읽어 비교한다.
  raw     라벨별 최댓값 그대로 (08 이 쓴 방식)
  mean    라벨별 평균
  center  라벨마다 전체 표본 평균을 빼고 본다
          - "이 그림이 그 문장에 남들보다 얼마나 더 가까운가"로 바꿔 읽는 것

center 는 표본 전체를 봐야 계산되므로 한 건씩 처리하는 상황에서는 쓸 수 없다.
그 제약도 함께 적는다.

사용법:
  python src/08b_siglip_diagnosis.py
"""

import csv
import statistics
from collections import Counter
from pathlib import Path

from common import LABEL_KO, LABELS, OUT_DIR, load_labeled_rows, write_predictions

RAW = OUT_DIR / "siglip_raw_scores.csv"


def accuracy(pred_by_idx: dict[str, str], rows: list[dict]) -> tuple[int, int, int, int]:
    hit = sum(1 for r in rows if pred_by_idx.get(r["idx"]) == r["label_true"])
    s2 = [r for r in rows if r["stratum"] == "S2_shared"
          and r["label_true"] in ("payment_placeholder", "category_stock")]
    s2hit = sum(1 for r in s2 if pred_by_idx.get(r["idx"]) == r["label_true"])
    return hit, len(rows), s2hit, len(s2)


def main() -> int:
    with open(RAW, encoding="utf-8-sig", newline="") as f:
        raw = list(csv.DictReader(f))
    rows = load_labeled_rows()
    by_idx = {r["idx"]: r for r in rows}

    print("=" * 74)
    print("1. 라벨별 점수 분포 - 어느 라벨의 문장이 대체로 높은가")
    print("=" * 74)
    cols = {lab: [float(r[f"p_{lab}"]) for r in raw] for lab in LABELS}
    for lab in LABELS:
        v = sorted(cols[lab])
        print(f"  {LABEL_KO[lab]:14s} 평균 {statistics.mean(v):.5f}  "
              f"중앙 {v[len(v)//2]:.5f}  최소 {v[0]:.5f}  최대 {v[-1]:.5f}")
    means = {lab: statistics.mean(cols[lab]) for lab in LABELS}
    top = max(means, key=means.get)
    print(f"\n  평균이 가장 높은 라벨: {LABEL_KO[top]}")
    print(f"  이 라벨로 찍힌 건수: "
          f"{sum(1 for r in raw if max(LABELS, key=lambda l: float(r[f'p_{l}'])) == top)}건")
    print("  라벨마다 문장이 다르므로, 문장이 대체로 높은 라벨이 결과를 덮는다.")

    print("\n" + "=" * 74)
    print("2. 같은 점수를 다르게 읽으면 달라지는가")
    print("=" * 74)

    variants: dict[str, dict[str, str]] = {}

    # raw - 그대로
    variants["raw"] = {r["idx"]: max(LABELS, key=lambda l: float(r[f"p_{l}"]))
                       for r in raw}

    # center - 라벨마다 표본 평균을 빼고 본다
    centered = {}
    for r in raw:
        vals = {lab: float(r[f"p_{lab}"]) - means[lab] for lab in LABELS}
        centered[r["idx"]] = max(vals, key=vals.get)
    variants["center"] = centered

    # rank - 라벨마다 표본 안 순위(백분위)로 바꿔 본다
    order = {lab: {r["idx"]: i for i, r in
                   enumerate(sorted(raw, key=lambda x: float(x[f"p_{lab}"])))}
             for lab in LABELS}
    variants["rank"] = {
        r["idx"]: max(LABELS, key=lambda l: order[l][r["idx"]]) for r in raw
    }

    best_name, best_hit = None, -1
    for name, pred in variants.items():
        hit, n, s2h, s2n = accuracy(pred, rows)
        print(f"  {name:8s} 표본 정확도 {hit:3d}/{n} = {hit/n:6.1%}   "
              f"S-1 S2 분리 {s2h:2d}/{s2n} = {s2h/s2n:6.1%}")
        c = Counter(pred.values())
        print(f"           찍은 분포: "
              + ", ".join(f"{LABEL_KO[l]} {c.get(l,0)}" for l in LABELS))
        if hit > best_hit:
            best_name, best_hit = name, hit

    print(f"\n  가장 나은 읽는 법: {best_name}")

    # 가장 나은 방식으로 예측 파일을 하나 더 남긴다
    pred = variants[best_name]
    out = []
    for r in raw:
        gt = by_idx[r["idx"]]
        vals = {lab: float(r[f"p_{lab}"]) for lab in LABELS}
        p = pred[r["idx"]]
        ranked = sorted(vals.values(), reverse=True)
        out.append({
            "idx": r["idx"], "file": gt["file"], "sha1": gt.get("sha1", ""),
            "stratum": gt["stratum"], "label_true": gt["label_true"], "pred": p,
            "score": f"{vals[p]:.6f}", "margin": f"{ranked[0]-ranked[1]:.6f}",
            "evidence": f"읽는 법 '{best_name}' (표본 전체를 봐야 계산됨)",
        })
    write_predictions(OUT_DIR / f"predictions_C2b_siglip_{best_name}.csv", out)

    print("\n[읽을 때 주의]")
    print("  center/rank 는 표본 전체의 분포를 알아야 계산된다.")
    print("  상품 한 건이 새로 등록됐을 때 그 자리에서 판정할 수 없다는 뜻이고,")
    print("  운영에서 쓰려면 기준 분포를 따로 고정해 두어야 한다.")
    print("  표본에 맞춰 고른 읽는 법이므로 낙관적으로 읽힌 값이기도 하다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
