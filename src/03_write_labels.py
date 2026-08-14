"""
03 - 정답 라벨 확정 (모델 실행 전)

이 파일의 라벨은 out/contact_sheets/*.png 12장을 사람이 눈으로 넘기며 판정한 결과다.
어떤 모델도 돌리기 전에 확정했다. 결과를 보고 라벨을 고치면 채점이 성립하지 않는다.

업무 담당자가 out/label_viewer.html 로 300건을 다시 확인했고(2026-08-12) 고칠 칸은 없었다.
고칠 일이 생기면 결과 화면이 아니라 아래 색인 목록을 고치고 다시 돌린다.
무엇을 언제 바꿨는지가 코드에 남아야 나중에 되짚을 수 있기 때문이다.

라벨 네 가지
  card_generated      로고 + "Part No: ..." + 품명 텍스트만 있는 자동 생성 카드. 실물 없음.
  payment_placeholder "개인결제" 안내 카드. 선결제가 필요한 1회성 거래에 붙이는 것이라
                      계속 팔리는 카탈로그 상품이 아님 (업무 담당자 확인, 2026-08-12).
  real_photo          해당 품번의 부품 또는 포장을 직접 찍은 사진.
  category_stock      실물 사진이지만 카테고리 대표로 여러 품번이 공유. 그 품번의 실물은 아님.

업무 판정(촬영 대기열)은 라벨에서 파생한다
  card_generated / category_stock -> 촬영 필요
  real_photo                      -> 촬영 완료
  payment_placeholder             -> 상품이 아니므로 대기열에서 제외

색인 번호는 data/sample_manifest.csv의 행 순서(0부터)이고
컨택트시트 각 칸 아래 '#번호'와 같다.

사용법:
  python src/03_write_labels.py
"""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

from common import LABELS_CSV as OUT, MANIFEST_CSV as MANIFEST  # noqa: E402


def rng(a: int, b: int) -> list[int]:
    """a부터 b까지 (끝 포함)."""
    return list(range(a, b + 1))


# --- 육안 판정 결과 (컨택트시트 12장) ---------------------------------------
# S1_codename(#0-99)은 4장 전부 생성카드였다. 예외 없음.
CARD_GENERATED = rng(0, 99) + [
    295,  # 876103R802ABT - S3_unique에 있으나 생성카드.
          # 카드에 박힌 번호가 87610-3R801ABT 라서 판매자상품코드와 어긋나
          # 파일명 규칙에 걸리지 않았다. 규칙 기준선이 놓치는 자리.
]

PAYMENT_PLACEHOLDER = (
    rng(100, 110) + [117] + [127, 128]
    + rng(140, 146)
    + rng(169, 176) + rng(178, 181) + rng(183, 189)
    + rng(190, 199)
)

CATEGORY_STOCK = (
    rng(111, 116)      # OIL-FILTER 카테고리 대표
    + rng(118, 126)    # Air Filter 카테고리 대표
    + [129] + rng(130, 139)   # 연료필터 카트리지 / 앗세이
    + rng(147, 159) + rng(160, 168)  # 브레이크 패드
    + [214]            # S3에 섞인 OIL-FILTER 대표
    + [227, 228]       # S3에 섞인 브레이크 패드 대표
)

# 나머지 전부 real_photo. 명시하지 않고 파생시킨다 - 목록이 길고,
# 빠뜨렸을 때 조용히 틀리는 것보다 합계가 안 맞아 드러나는 편이 낫다.

LABELS = {
    "card_generated": CARD_GENERATED,
    "payment_placeholder": PAYMENT_PLACEHOLDER,
    "category_stock": CATEGORY_STOCK,
}

# 촬영 대기열 판정 - 라벨에서 파생
NEEDS_PHOTO = {
    "card_generated": "촬영필요",
    "category_stock": "촬영필요",
    "real_photo": "촬영완료",
    "payment_placeholder": "제외",
}


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", type=Path, default=None,
                    help="데모 자료용. src/00 이 만든 demo_truth.csv 를 주면 "
                         "아래 색인 목록 대신 그 파일에서 라벨을 읽는다")
    args = ap.parse_args()

    with open(MANIFEST, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    if args.truth:
        # 데모 자료는 만들 때 종류를 이미 알고 있으므로 색인을 손으로 적을 필요가 없다.
        # 실제 자료의 라벨(아래 색인 목록)은 컨택트시트를 눈으로 보고 정한 것이고,
        # 이 경로는 그것을 대신하지 않는다.
        with open(args.truth, encoding="utf-8-sig", newline="") as f:
            by_code = {t["판매자상품코드"]: t["label_true"] for t in csv.DictReader(f)}
        missing = [r for r in rows if r["판매자상품코드"] not in by_code]
        if missing:
            raise SystemExit(f"[중단] 정답 파일에 없는 상품코드 {len(missing)}건 "
                             f"(예: {missing[0]['판매자상품코드']})")
        idx_to_label = {i: by_code[r["판매자상품코드"]] for i, r in enumerate(rows)}
        print(f"정답을 {args.truth.name} 에서 읽음 (데모 자료)")
    else:
        idx_to_label = {}
        for label, idxs in LABELS.items():
            for i in idxs:
                if i in idx_to_label:
                    raise SystemExit(f"[중단] #{i} 가 {idx_to_label[i]} 와 {label} 에 중복 지정됨")
                if not 0 <= i < len(rows):
                    raise SystemExit(f"[중단] #{i} 는 표본 범위(0~{len(rows)-1}) 밖")
                idx_to_label[i] = label

    for i, r in enumerate(rows):
        label = idx_to_label.get(i, "real_photo")
        r["label_true"] = label
        r["needs_photo"] = NEEDS_PHOTO[label]
        r["idx"] = i

    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["idx"] + [c for c in rows[0] if c != "idx"])
        w.writeheader()
        w.writerows(rows)

    print(f"라벨 {len(rows)}건 확정 -> {OUT}\n")

    from collections import Counter
    print("라벨 분포")
    for label, n in Counter(r["label_true"] for r in rows).most_common():
        print(f"  {label:22s} {n:4d}건")
    print("\n촬영 대기열 판정")
    for d, n in Counter(r["needs_photo"] for r in rows).most_common():
        print(f"  {d:10s} {n:4d}건")

    print("\n층(규칙) x 라벨(정답) 교차표")
    cross: dict[tuple[str, str], int] = Counter(
        (r["stratum"], r["label_true"]) for r in rows
    )
    labels = ["card_generated", "payment_placeholder", "category_stock", "real_photo"]
    print(f"  {'':14s}" + "".join(f"{l[:13]:>15s}" for l in labels))
    for s in ["S1_codename", "S2_shared", "S3_unique"]:
        print(f"  {s:14s}" + "".join(f"{cross.get((s, l), 0):15d}" for l in labels))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
