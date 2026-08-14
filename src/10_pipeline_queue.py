"""
10 - 전체 3,986건 촬영 대기열 만들기 (규칙 + OCR 결합)

표본에서 확인한 것을 그대로 전체에 적용한다. 두 방법을 자리에 맞게 나눠 쓴다.

  S1 (파일명에 상품코드 있음, 3,038건)
      규칙으로 생성카드 판정. 표본 100건에서 100건 맞았다.
      이 층은 그림을 열어 볼 필요가 없다. 3,038장을 읽으면 네 시간이 걸리는데
      규칙이 이미 답을 알고 있다.

  S2 + S3 (948건)
      규칙이 원리적으로 못 가르거나(S2) 관례가 깨질 수 있는(S3) 자리다.
      그림을 열어 OCR로 판정한다.

같은 URL을 여러 상품이 공유하므로 URL 단위로 한 번만 읽는다.
S2는 403건이 그림 몇 장으로 덮여 있어 실제로 읽을 장수는 크게 줄어든다.

주의: 이 결합은 S1에서 규칙이 완벽하다는 관찰에 기대고 있다.
표본 100건 기준이므로 95% 하한은 96.4%다. 3,038건 중 최대 110건 가량이
생성카드가 아닐 수 있고, 그 건들은 이 대기열에서 잘못 분류된 채 남는다.
그 몫을 요약에 함께 적는다.

사용법:
  python src/10_pipeline_queue.py --dry-run     # 몇 장을 받고 얼마나 걸릴지만 확인
  python src/10_pipeline_queue.py               # 실제 실행
"""

import argparse
import csv
import hashlib
import json
import os
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests

from common import LABEL_KO, NEEDS_PHOTO, OUT_DIR
from ocr_rules import classify

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = Path(r"C:\mywork\ltpt-dev\data\raw\스마트스토어상품_20260725_210519.csv")
FULL_IMG_DIR = ROOT / "data" / "full_images"
SAMPLE_IMG_DIR = ROOT / "data" / "sample_images"
OCR_CACHE = OUT_DIR / "ocr_raw_full.json"
SAMPLE_CACHE = OUT_DIR / "ocr_raw.json"
QUEUE_OUT = OUT_DIR / "photo_queue.csv"

COL_CODE, COL_NAME, COL_URL = "판매자상품코드", "상품명", "대표이미지 URL"
COL_PID = "상품번호(스마트스토어)"

# S1 규칙의 표본 근거. 요약에 그대로 적는다.
S1_SAMPLE_HIT, S1_SAMPLE_N = 100, 100
S1_LOWER_95 = 0.964   # 100/100 의 95% 하한 (Wilson)


def norm(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()


def read_csv_rows(path: Path) -> list[dict]:
    for enc in ("utf-8-sig", "cp949", "utf-8"):
        try:
            with open(path, encoding=enc, newline="") as f:
                rows = list(csv.DictReader(f))
            if rows and COL_URL in rows[0]:
                return rows
        except (UnicodeDecodeError, LookupError):
            continue
    raise SystemExit(f"[중단] CSV를 읽지 못함: {path}")


def stratum_of(r: dict, url_counts: Counter) -> str:
    url = (r.get(COL_URL) or "").strip()
    code, stem = norm(r.get(COL_CODE)), norm(os.path.splitext(os.path.basename(url))[0])
    if code and code in stem:
        return "S1_codename"
    return "S2_shared" if url_counts[url] >= 2 else "S3_unique"


def local_name(url: str) -> str:
    h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    ext = os.path.splitext(url)[1].lower()
    return h + (ext if ext in (".jpg", ".jpeg", ".png", ".gif", ".webp") else ".jpg")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    ap.add_argument("--dry-run", action="store_true", help="받을 장수와 예상 시간만 출력")
    ap.add_argument("--max-side", type=int, default=1000)
    ap.add_argument("--min-conf", type=float, default=0.20)
    ap.add_argument("--mark-threshold", type=float, default=0.30,
                    help="표시 글자의 신뢰도가 이 값 이상이어야 그 라벨로 판정한다")
    ap.add_argument("--partno-conf", type=float, default=0.0,
                    help="부품번호 형식만 보고 생성카드로 볼 때 줄 점수. 0이면 끔 (기본)")
    ap.add_argument("--share-threshold", type=int, default=3,
                    help="OCR이 표시를 못 찾았고 URL을 이 건수 이상이 공유하면 "
                         "카테고리공용으로 본다 (채택안 C3). 0이면 끄고 C1 단독이 된다. "
                         "기본값 3의 근거는 src/11 주석과 src/13 출력 참조")
    ap.add_argument("--review-below", type=float, default=0.0,
                    help="점수가 이 값 미만이면 '사람검토'로 돌린다. 0이면 끄기")
    ap.add_argument("--delay", type=float, default=0.15)
    args = ap.parse_args()

    rows = read_csv_rows(args.csv)
    url_counts = Counter((r.get(COL_URL) or "").strip() for r in rows)
    for r in rows:
        r["_stratum"] = stratum_of(r, url_counts)

    need_ocr = [r for r in rows if r["_stratum"] != "S1_codename"]
    urls = sorted({(r.get(COL_URL) or "").strip() for r in need_ocr if r.get(COL_URL)})

    print(f"전체 {len(rows):,}건")
    for s, n in Counter(r["_stratum"] for r in rows).most_common():
        print(f"  {s:14s}{n:6,}건")
    print(f"\n그림을 열어야 하는 상품 {len(need_ocr):,}건 -> 서로 다른 URL {len(urls):,}장")
    print(f"  (같은 그림을 여러 상품이 공유해 {len(need_ocr) - len(urls):,}번의 읽기를 아꼈다)")

    # 표본에서 이미 읽은 것 재사용
    cache: dict[str, dict] = {}
    if OCR_CACHE.exists():
        cache = json.loads(OCR_CACHE.read_text(encoding="utf-8"))
    sample_cache = (json.loads(SAMPLE_CACHE.read_text(encoding="utf-8"))
                    if SAMPLE_CACHE.exists() else {})
    # 표본 캐시는 파일명이 키라 URL 해시로 옮겨 붙인다
    sample_by_sha: dict[str, dict] = {}
    if sample_cache:
        man = ROOT / "data" / "sample_manifest.csv"
        if man.exists():
            with open(man, encoding="utf-8-sig", newline="") as f:
                for m in csv.DictReader(f):
                    if m["file"] in sample_cache:
                        sample_by_sha[local_name(m[COL_URL])] = sample_cache[m["file"]]

    todo = [u for u in urls if local_name(u) not in cache and local_name(u) not in sample_by_sha]
    reused = len(urls) - len(todo)
    print(f"  이미 읽어 둔 것 {reused}장 재사용 · 새로 읽을 것 {len(todo)}장")
    # 장당 시간은 표본 300장을 실제로 돌려 잰 값이다 (17.2초/장, 이 노트북 CPU).
    # 처음에 4.5초로 잡아 두었다가 실측치로 바꿨다 - 짐작한 값을 그대로 두면
    # 예상 시간이 네 배 어긋난다.
    SEC_PER_IMAGE = 17.2
    print(f"  예상 시간 약 {len(todo) * SEC_PER_IMAGE / 60:.0f}분 "
          f"(장당 {SEC_PER_IMAGE}초, 표본 300장 실측)")

    if args.dry_run:
        print("\n--dry-run 이므로 여기서 멈춘다.")
        return 0

    if todo:
        import easyocr
        import numpy as np
        from PIL import Image

        FULL_IMG_DIR.mkdir(parents=True, exist_ok=True)
        session = requests.Session()
        session.headers.update({"User-Agent": "quest2-parts-image-audit/1.0 (PoC; local)"})
        reader = easyocr.Reader(["ko", "en"], gpu=False, verbose=False)

        t0 = time.time()
        for i, url in enumerate(todo, 1):
            dest = FULL_IMG_DIR / local_name(url)
            try:
                if not dest.exists():
                    resp = session.get(url, timeout=15)
                    resp.raise_for_status()
                    dest.write_bytes(resp.content)
                    time.sleep(args.delay)
                with Image.open(dest) as im:
                    im = im.convert("RGB")
                    if max(im.size) > args.max_side:
                        im.thumbnail((args.max_side, args.max_side), Image.LANCZOS)
                    arr, (w, h) = np.array(im), im.size
                res = reader.readtext(arr)
                cache[local_name(url)] = {
                    "read_size": [w, h],
                    "items": [{"text": t, "conf": float(c),
                               "box": [[float(x), float(y)] for x, y in b]}
                              for b, t, c in res],
                }
            except Exception as e:  # noqa: BLE001
                cache[local_name(url)] = {"error": f"{type(e).__name__}: {e}", "items": []}

            if i % 25 == 0 or i == len(todo):
                el = time.time() - t0
                print(f"  {i}/{len(todo)}  {el / 60:.1f}분  ({el / i:.1f}초/장) "
                      f"남은 예상 {(len(todo) - i) * el / i / 60:.0f}분", flush=True)

            if i % 100 == 0:      # 중간에 끊겨도 다시 읽지 않도록 자주 저장
                OCR_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

        OCR_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        print(f"원시 OCR -> {OCR_CACHE}")

    lookup = {**sample_by_sha, **cache}

    out = []
    for r in rows:
        url = (r.get(COL_URL) or "").strip()
        if r["_stratum"] == "S1_codename":
            label, score, why, src = "card_generated", "", "파일명에 상품코드 (규칙)", "규칙"
        else:
            entry = lookup.get(local_name(url), {"items": []})
            # 반드시 키워드로 넘긴다. 자리로 넘기면 partno_conf 가 mark_threshold
            # 자리에 들어가도 오류가 나지 않고 그럴듯한 결과가 나온다. 실제로 그랬다.
            label, sc, _margin, why = classify(
                entry,
                min_conf=args.min_conf,
                mark_threshold=args.mark_threshold,
                partno_conf=args.partno_conf,
            )
            score, src = f"{sc:.6f}", "OCR"

            # 채택안 C3: OCR이 표시를 못 찾았는데 같은 그림을 여러 상품이 쓰고 있으면
            # 그 품번의 실물이 아니다. 공유하고 있다는 사실은 픽셀에 없고 목록에 있다.
            share = url_counts[url]
            if (args.share_threshold and label == "real_photo"
                    and share >= args.share_threshold):
                label = "category_stock"
                score, src = "", "OCR+목록"
                why = (f"OCR에서 표시를 못 찾았으나 같은 URL을 {share}건이 공유 "
                       f"(목록에서 온 근거, OCR 점수 아님)")

            if args.review_below and score and float(score) < args.review_below:
                label = "review_needed"

        out.append({
            "판매자상품코드": r.get(COL_CODE, ""),
            "상품번호": r.get(COL_PID, ""),
            "상품명": r.get(COL_NAME, ""),
            "층": r["_stratum"],
            "판정": label,
            "판정_한글": LABEL_KO.get(label, "사람검토"),
            "대기열": NEEDS_PHOTO.get(label, "사람검토"),
            "점수": score,
            "판정근거": why,
            "판정주체": src,
            "대표이미지URL": url,
        })

    order = {"촬영필요": 0, "사람검토": 1, "촬영완료": 2, "제외": 3}
    out.sort(key=lambda d: (order.get(d["대기열"], 9), d["판정"], d["판매자상품코드"]))

    QUEUE_OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(QUEUE_OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)

    print(f"\n촬영 대기열 -> {QUEUE_OUT}")
    print("\n대기열 요약")
    for d, n in Counter(o["대기열"] for o in out).most_common():
        print(f"  {d:8s}{n:6,}건  ({n / len(out):5.1%})")
    print("\n판정 내역")
    for lab, n in Counter(o["판정_한글"] for o in out).most_common():
        print(f"  {lab:14s}{n:6,}건")
    print("\n판정 주체")
    for src, n in Counter(o["판정주체"] for o in out).most_common():
        print(f"  {src:6s}{n:6,}건  ({n / len(out):5.1%})")

    n_rule = sum(1 for o in out if o["판정주체"] == "규칙")
    print(f"\n[읽을 때 주의] {n_rule:,}건은 그림을 열어 보지 않고 규칙으로 판정했다.")
    print(f"  근거는 표본 {S1_SAMPLE_HIT}/{S1_SAMPLE_N}이고 95% 하한은 {S1_LOWER_95:.1%}다.")
    print(f"  이 층에서 최대 {int(n_rule * (1 - S1_LOWER_95)):,}건 가량이 다른 종류일 수 있다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
