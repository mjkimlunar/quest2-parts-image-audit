"""
13 - 전체 대기열 결과 뜯어보기

out/photo_queue.csv 를 표본에서 세운 추정과 맞춰 본다.
전수로 돌렸다고 그 결과가 맞다는 뜻은 아니므로, 표본 추정과 어긋나는지부터 본다.
어긋나면 둘 중 하나가 틀린 것이고, 어느 쪽인지 찾아야 한다.

  (실제로 이 대조에서 버그를 하나 잡았다. classify() 를 자리 인자로 부르는 바람에
   partno_conf 값이 mark_threshold 자리에 들어갔는데, 오류가 나지 않고
   그럴듯한 결과가 나왔다. 표본 추정과 맞춰 보지 않았으면 그대로 넘어갔을 것이다.)

그리고 표본에서 답이 나오지 않았던 물음 하나를 여기서 답한다.
  "URL을 2건만 공유하는 그림은 카테고리공용인가, 아니면 우연히 겹친 실물사진인가"
표본에는 그런 그림이 2장뿐이었고 둘 다 실물사진이었다. 전체에는 몇 장인지 여기서 센다.

사용법:
  python src/13_queue_analysis.py
"""

import csv
import hashlib
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "out" / "photo_queue.csv"
MANIFEST = ROOT / "data" / "sample_manifest.csv"
LABELS = ROOT / "data" / "labels_ground_truth.csv"

# 05 스크립트가 층화표본에서 낸 추정 (추정치, 95% 반폭)
SAMPLE_ESTIMATE = {
    "생성카드": (3043, 10),
    "개인결제": (202, 34),
    "카테고리공용": (210, 38),
    "실물사진": (531, 21),
}


def load(p: Path) -> list[dict]:
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def local_name(url: str) -> str:
    h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    ext = os.path.splitext(url)[1].lower()
    return h + (ext if ext in (".jpg", ".jpeg", ".png", ".gif", ".webp") else ".jpg")


def main() -> int:
    q = load(QUEUE)
    man = load(MANIFEST)
    gt = {r["대표이미지 URL"]: r for r in load(LABELS)}

    print("=" * 74)
    print("1. 표본 추정 vs 전수 판정")
    print("=" * 74)
    got = Counter(r["판정_한글"] for r in q)
    print(f"  {'라벨':14s}{'표본 추정':>12s}{'95% 구간':>16s}{'전수':>8s}  판정")
    for lab, (est, ci) in SAMPLE_ESTIMATE.items():
        n = got.get(lab, 0)
        lo, hi = est - ci, est + ci
        ok = "구간 안" if lo <= n <= hi else "*** 구간 밖 ***"
        print(f"  {lab:14s}{est:12,}{f'{lo:,}~{hi:,}':>16s}{n:8,}  {ok}")
    print("\n  구간 밖으로 나가면 표본과 전수 중 하나가 틀린 것이다.")
    print("  전수라고 맞는 것이 아니다 - 전수도 같은 모델이 판정한 결과일 뿐이다.")

    print("\n" + "=" * 74)
    print("2. 층마다 서로 다른 그림이 몇 장인가")
    print("=" * 74)
    for s in ("S1_codename", "S2_shared", "S3_unique"):
        sub = [r for r in q if r["층"] == s]
        u = len({r["대표이미지URL"] for r in sub})
        c = Counter(r["판정_한글"] for r in sub)
        print(f"  {s:14s}{len(sub):6,}건 -> 그림 {u:5,}장   "
              + ", ".join(f"{k} {v}" for k, v in c.most_common()))
    print("\n  S2 는 건수에 비해 그림이 매우 적다.")
    print("  '403건을 갈랐다'는 말은 실제로는 '그림 몇 장을 갈랐다'는 뜻이다.")

    print("\n" + "=" * 74)
    print("3. URL을 2건만 공유하는 그림 - 표본에서 답이 안 나왔던 물음")
    print("=" * 74)
    s2 = [r for r in q if r["층"] == "S2_shared"]
    cnt = Counter(r["대표이미지URL"] for r in s2)
    in_sample = {m["대표이미지 URL"] for m in man}

    two = [u for u, n in cnt.items() if n == 2]
    print(f"  2건짜리 그림 {len(two)}장")
    for u in two:
        prods = [r["판매자상품코드"] for r in s2 if r["대표이미지URL"] == u]
        seen = u in in_sample
        truth = gt.get(u, {}).get("label_true", "-") if seen else "라벨 없음"
        mark = "표본에 있음" if seen else "표본에 없음"
        print(f"    {mark:10s} 사람이 붙인 라벨: {truth:20s} 상품 {prods}")
        print(f"      내려받은 파일: data/full_images/{local_name(u)}")

    n_flip = sum(1 for r in q if r["판정주체"] == "OCR+목록")
    print(f"\n  목록 근거로 카테고리공용으로 뒤집은 건 {n_flip}건")
    print("  이 중 2건짜리 그림에서 온 것은 사람 라벨과 어긋날 수 있다.")

    print("\n" + "=" * 74)
    print("4. 대기열")
    print("=" * 74)
    for d, n in Counter(r["대기열"] for r in q).most_common():
        print(f"  {d:8s}{n:6,}건  ({n/len(q):5.1%})")
    for src, n in Counter(r["판정주체"] for r in q).most_common():
        print(f"    판정주체 {src:8s}{n:6,}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
