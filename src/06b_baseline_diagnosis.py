"""
06b - 기준선 B0b가 무엇을 재고 있는지 확인

B0b는 표본에서 98.0%, S2 분리에서 100.0%가 나왔다. 그대로 받아들이기 전에
그 값이 의도한 것을 재고 있는지 확인한다.

의도: "글자만 있는 그림은 파일이 작고, 사진은 크다"
확인할 것: 정말 그 성질을 재고 있는가, 아니면 특정 파일 하나를 알아본 것인가

사용법:
  python src/06b_baseline_diagnosis.py
"""

import hashlib
from collections import Counter, defaultdict
from pathlib import Path

from common import IMG_DIR, LABEL_KO, load_labeled_rows


def main() -> int:
    rows = load_labeled_rows()

    print("=" * 72)
    print("1. 라벨마다 서로 다른 이미지가 몇 개인가")
    print("=" * 72)
    by_label: dict[str, list] = defaultdict(list)
    for r in rows:
        p = IMG_DIR / r["file"]
        if p.exists():
            by_label[r["label_true"]].append(
                (hashlib.sha1(p.read_bytes()).hexdigest(), int(r["bytes"]), r["idx"])
            )

    for label, items in by_label.items():
        digests = Counter(h for h, _, _ in items)
        sizes = Counter(s for _, s, _ in items)
        print(f"\n{LABEL_KO[label]} ({label})  표본 {len(items)}건")
        print(f"  서로 다른 이미지 파일: {len(digests)}개")
        print(f"  서로 다른 파일 크기  : {len(sizes)}개")
        if len(digests) <= 5:
            for h, c in digests.most_common():
                sz = next(s for hh, s, _ in items if hh == h)
                print(f"    {h[:10]}  {sz:>9,}B  x{c}건")

    print("\n" + "=" * 72)
    print("2. 그래서 B0b의 임계값은 무엇을 가른 것인가")
    print("=" * 72)
    pay = [s for _, s, _ in by_label["payment_placeholder"]]
    cat = sorted(s for _, s, _ in by_label["category_stock"])
    print(f"  개인결제 파일 크기      : {sorted(set(pay))} (종류 {len(set(pay))}개)")
    print(f"  카테고리공용 최소 크기  : {cat[0]:,}B")
    print(f"  쓸 수 있는 임계값 구간  : {max(pay) + 1:,}B ~ {cat[0]:,}B")
    print()
    if len(set(pay)) == 1:
        print("  개인결제 쪽 크기가 한 종류뿐이다.")
        print("  '작다/크다'라는 성질을 잰 것이 아니라, 그 파일 하나를 알아본 것이다.")
        print("  같은 안내 카드를 다시 만들어 올려 크기가 달라지면 이 규칙은 그대로 깨진다.")

    print("\n" + "=" * 72)
    print("3. 크기가 겹치는 구간이 실제로 있는가 (전체 표본)")
    print("=" * 72)
    card = sorted(s for _, s, _ in by_label["card_generated"])
    real = sorted(s for _, s, _ in by_label["real_photo"])
    print(f"  생성카드   최소 {card[0]:>9,}  중앙 {card[len(card)//2]:>9,}  최대 {card[-1]:>9,}")
    print(f"  실물사진   최소 {real[0]:>9,}  중앙 {real[len(real)//2]:>9,}  최대 {real[-1]:>9,}")
    overlap = sum(1 for s in real if s <= card[-1])
    print(f"  생성카드 최대({card[-1]:,}B)보다 작은 실물사진: {overlap}건")
    if overlap:
        print("  두 띠가 겹친다. 크기만으로는 생성카드와 실물사진을 가를 수 없다.")
        print("  B0b가 이 둘을 가른 것은 크기가 아니라 파일명 규칙(B0a) 덕분이다.")

    print("\n" + "=" * 72)
    print("결론")
    print("=" * 72)
    print("  B0b의 98.0%는 두 가지가 겹쳐 나온 값이다.")
    print("   - 생성카드/실물사진 구분  <- 파일명 규칙 (픽셀도 크기도 아님)")
    print("   - 개인결제/카테고리공용 구분 <- 파일 하나의 크기를 외운 것")
    print("  둘 다 파일명 관례와 특정 파일이 그대로 유지될 때만 성립한다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
