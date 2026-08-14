"""공용 상수와 입출력.

후보 스크립트(06/07/08)가 같은 자료를 읽고 같은 형식으로 결과를 남기게 한다.
예측 파일 형식을 한곳에 모아 두어야 채점 스크립트가 후보를 구분 없이 다룰 수 있다.
"""

import csv
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 작업 폴더를 환경변수로 갈라 둔다.
#
# 데모 자료(src/00)를 돌릴 때 실제 결과를 덮어쓰지 않기 위해서다.
# 이것이 없으면 데모를 한 번 돌리는 순간 data/sample_manifest.csv 와
# labels_ground_truth.csv 가 가짜 자료로 바뀌고, 실제 라벨 300건이 사라진다.
#
#   실제:  (설정 없음)                      -> data/, out/
#   데모:  PARTS_AUDIT_DATA=data/demo_run
#          PARTS_AUDIT_OUT=out/demo_run     -> 그쪽에만 쓴다
DATA_DIR = Path(os.environ.get("PARTS_AUDIT_DATA") or (ROOT / "data"))
OUT_DIR = Path(os.environ.get("PARTS_AUDIT_OUT") or (ROOT / "out"))
if not DATA_DIR.is_absolute():
    DATA_DIR = ROOT / DATA_DIR
if not OUT_DIR.is_absolute():
    OUT_DIR = ROOT / OUT_DIR

IMG_DIR = DATA_DIR / "sample_images"
MANIFEST_CSV = DATA_DIR / "sample_manifest.csv"
LABELS_CSV = DATA_DIR / "labels_ground_truth.csv"

LABELS = ["card_generated", "payment_placeholder", "category_stock", "real_photo"]

LABEL_KO = {
    "card_generated": "생성카드",
    "payment_placeholder": "개인결제",
    "category_stock": "카테고리공용",
    "real_photo": "실물사진",
}

# 라벨에서 업무 판정으로
NEEDS_PHOTO = {
    "card_generated": "촬영필요",
    "category_stock": "촬영필요",
    "real_photo": "촬영완료",
    "payment_placeholder": "제외",
}

# 전체 층 크기 (01 스크립트 출력). 층화표본을 전체로 되돌릴 때 쓴다.
STRATUM_N = {"S1_codename": 3038, "S2_shared": 403, "S3_unique": 545}

# 예측 파일의 고정 열. score 는 반올림하지 않고 그대로 적는다 - 임계값을 정할 때 쓴다.
# sha1 은 그림의 내용 해시다. 같은 그림이 여러 건에 붙어 있어 건 단위 정확도가
# 부풀려지는 것을 채점에서 걷어내기 위해 함께 나른다.
PRED_FIELDS = ["idx", "file", "sha1", "stratum", "label_true", "pred",
               "score", "margin", "evidence"]


def load_labeled_rows() -> list[dict]:
    with open(LABELS_CSV, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_predictions(path: Path, rows: list[dict]) -> None:
    """예측을 파일로 남긴다. 덮어쓰지 않고 후보마다 다른 이름을 쓴다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PRED_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"예측 {len(rows)}건 -> {path}")


def quick_report(rows: list[dict], title: str) -> None:
    """돌린 자리에서 바로 보이는 요약. 정식 채점은 09 스크립트가 한다."""
    from collections import Counter

    n = len(rows)
    hit = sum(1 for r in rows if r["pred"] == r["label_true"])
    print(f"\n[{title}] 표본 정확도 {hit}/{n} = {hit / n:.1%}")

    s2 = [r for r in rows if r["stratum"] == "S2_shared"
          and r["label_true"] in ("payment_placeholder", "category_stock")]
    if s2:
        s2hit = sum(1 for r in s2 if r["pred"] == r["label_true"])
        print(f"  S-1 주기준 · S2 안 개인결제/카테고리공용 분리: "
              f"{s2hit}/{len(s2)} = {s2hit / len(s2):.1%}")

    wrong = Counter((r["label_true"], r["pred"]) for r in rows if r["pred"] != r["label_true"])
    if wrong:
        print("  틀린 조합 (정답 -> 예측)")
        for (t, p), c in wrong.most_common(8):
            print(f"    {LABEL_KO.get(t, t)} -> {LABEL_KO.get(p, p)}  {c}건")
