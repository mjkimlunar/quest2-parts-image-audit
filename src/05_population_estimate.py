"""
05 - 층화표본에서 전체 3,986건으로 되돌리기

표본은 층마다 100건씩 균등하게 뽑았다. 전체 분포와 비율이 다르므로
표본의 라벨 비율을 그대로 전체 비율로 읽으면 틀린다.
(S1은 전체의 76%인데 표본에서는 33%다.)

층마다 비율을 구해 층 크기로 가중해 되돌린다.
표본오차도 같이 낸다 - 추정치를 확정된 숫자처럼 쓰지 않기 위함이다.

사용법:
  python src/05_population_estimate.py
"""

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from common import LABELS_CSV as LABELS, OUT_DIR  # noqa: E402

OUT = OUT_DIR / "population_estimate.csv"

# 01 스크립트가 출력한 전체 층 크기
STRATUM_N = {"S1_codename": 3038, "S2_shared": 403, "S3_unique": 545}
TOTAL = sum(STRATUM_N.values())

LABEL_KO = {
    "card_generated": "생성카드",
    "payment_placeholder": "개인결제",
    "category_stock": "카테고리공용",
    "real_photo": "실물사진",
}
NEEDS = {
    "card_generated": "촬영필요",
    "category_stock": "촬영필요",
    "real_photo": "촬영완료",
    "payment_placeholder": "제외",
}


def main() -> int:
    with open(LABELS, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    by_stratum: dict[str, list] = defaultdict(list)
    for r in rows:
        by_stratum[r["stratum"]].append(r)

    est = Counter()
    var = Counter()  # 층별 분산의 합 (층화추정량의 분산)

    print(f"{'층':14s}{'표본':>6s}{'전체':>7s}   층 안의 라벨 비율")
    for s, n_pop in STRATUM_N.items():
        sample = by_stratum[s]
        n = len(sample)
        c = Counter(r["label_true"] for r in sample)
        parts = ", ".join(f"{LABEL_KO[k]} {v/n:.0%}" for k, v in c.most_common())
        print(f"{s:14s}{n:6d}{n_pop:7d}   {parts}")
        for label, cnt in c.items():
            p = cnt / n
            est[label] += n_pop * p
            # 유한모집단 수정 포함
            fpc = (n_pop - n) / (n_pop - 1) if n_pop > 1 else 0.0
            var[label] += (n_pop ** 2) * (p * (1 - p) / n) * fpc

    print(f"\n전체 {TOTAL}건 추정 (95% 구간)")
    out_rows = []
    for label in LABEL_KO:
        e = est[label]
        ci = 1.96 * math.sqrt(var[label])
        print(f"  {LABEL_KO[label]:14s}{e:8.0f}건  ±{ci:5.0f}   ({e/TOTAL:5.1%})  -> {NEEDS[label]}")
        out_rows.append({
            "label": label, "label_ko": LABEL_KO[label],
            "estimate": round(e), "ci95": round(ci),
            "share": f"{e/TOTAL:.4f}", "decision": NEEDS[label],
        })

    print("\n촬영 대기열 추정")
    dec = Counter()
    for label in LABEL_KO:
        dec[NEEDS[label]] += est[label]
    for d, e in dec.most_common():
        print(f"  {d:10s}{e:8.0f}건  ({e/TOTAL:5.1%})")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)
    print(f"\n-> {OUT}")

    print("\n[읽을 때 주의] 층마다 100건만 봤으므로 층 안 비율에 표본오차가 있다.")
    print("특히 S2(403건)와 S3(545건)는 층이 작아 몇 건 차이가 추정치를 크게 흔든다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
