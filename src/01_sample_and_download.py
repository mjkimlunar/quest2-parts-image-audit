"""
01 - 층화표본 추출 + 대표이미지 다운로드

스마트스토어 상품 CSV에서 대표이미지 URL을 세 층(strata)으로 나눠 표본을 뽑고,
네이버 상품 CDN(shop*.phinf.naver.net)에서 이미지를 내려받는다.

층 구분은 '지금 규칙만으로 알 수 있는 것'을 기준으로 한다.
이 층이 곧 라벨이 아니다 - 층은 규칙 기준선이 보는 세계이고,
실제 이미지 종류(실물사진/품번생성/공용예외)는 사람이 눈으로 확인해 따로 라벨한다.
둘이 얼마나 어긋나는지가 이 PoC가 재려는 것이다.

  S1_codename : 이미지 파일명에 판매자상품코드가 들어 있음
  S2_shared   : 파일명에 코드 없음 + 같은 URL을 2개 이상 상품이 공유
  S3_unique   : 파일명에 코드 없음 + URL은 그 상품 하나만 사용

표본은 난수를 쓰지 않는다. 정렬 후 등간격으로 뽑아 다시 돌려도 같은 표본이 나오게 한다.

사용법:
  python src/01_sample_and_download.py --per-stratum 100
"""

import argparse
import csv
import hashlib
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = Path(r"C:\mywork\ltpt-dev\data\raw\스마트스토어상품_20260725_210519.csv")

# 쓰는 곳은 common 이 정한다. PARTS_AUDIT_DATA 로 데모와 실제를 갈라 놓기 위함이다.
from common import DATA_DIR, IMG_DIR, MANIFEST_CSV as MANIFEST  # noqa: E402

COL_CODE = "판매자상품코드"
COL_NAME = "상품명"
COL_URL = "대표이미지 URL"
COL_PID = "상품번호(스마트스토어)"

# 재고수량과 판매가는 명세에 담지 않는다.
# 이 명세는 저장소에 올라가는데, 재고는 밖에서 볼 수 없는 사업 자료다.
# 판정에 쓰지도 않으므로 처음부터 꺼내지 않는다.


def read_csv_rows(path: Path, encoding: str | None) -> tuple[list[dict], str]:
    """인코딩을 지정하지 않으면 후보를 차례로 시도한다.

    스마트스토어 내려받기 파일은 시기·설정에 따라 UTF-8(BOM)일 때도 있고
    cp949일 때도 있어서, 하나로 고정하면 다른 사람이 재현할 때 깨진다.
    """
    candidates = [encoding] if encoding else ["utf-8-sig", "cp949", "utf-8"]
    last_err: Exception | None = None
    for enc in candidates:
        try:
            with open(path, encoding=enc, newline="") as f:
                rows = list(csv.DictReader(f))
            if rows and COL_URL in rows[0]:
                return rows, enc
            last_err = ValueError(f"'{COL_URL}' 열이 없음 (enc={enc})")
        except (UnicodeDecodeError, LookupError) as e:
            last_err = e
    raise RuntimeError(f"CSV를 읽지 못함: {path} / 마지막 오류: {last_err}")


def norm(s: str) -> str:
    """비교용 정규화 - 영숫자만 남기고 대문자로."""
    return re.sub(r"[^A-Za-z0-9]", "", s or "").upper()


def stratum_of(row: dict, url_counts: Counter) -> str:
    url = (row.get(COL_URL) or "").strip()
    code = norm(row.get(COL_CODE))
    stem = norm(os.path.splitext(os.path.basename(url))[0])
    if code and code in stem:
        return "S1_codename"
    if url_counts[url] >= 2:
        return "S2_shared"
    return "S3_unique"


def evenly_spaced(items: list, k: int) -> list:
    """정렬된 목록에서 등간격으로 k개. 난수 없음 = 재실행해도 같은 표본."""
    n = len(items)
    if n <= k:
        return list(items)
    step = n / k
    return [items[int(i * step)] for i in range(k)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    ap.add_argument("--encoding", default=None,
                    help="생략하면 utf-8-sig -> cp949 -> utf-8 순으로 자동 판별")
    ap.add_argument("--per-stratum", type=int, default=100,
                    help="층마다 뽑을 표본 수")
    ap.add_argument("--delay", type=float, default=0.15,
                    help="요청 간 대기 초 (CDN에 부담 주지 않기 위함)")
    ap.add_argument("--timeout", type=float, default=15.0)
    ap.add_argument("--overwrite", action="store_true",
                    help="이미 받은 파일도 다시 받는다 (기본: 건너뜀)")
    args = ap.parse_args()

    if not args.csv.exists():
        print(f"[중단] CSV를 찾을 수 없음: {args.csv}", file=sys.stderr)
        return 1

    rows, used_enc = read_csv_rows(args.csv, args.encoding)
    print(f"CSV 총 {len(rows)}행 읽음: {args.csv.name} (encoding={used_enc})")

    url_counts = Counter((r.get(COL_URL) or "").strip() for r in rows)

    buckets: dict[str, list] = {"S1_codename": [], "S2_shared": [], "S3_unique": []}
    for r in rows:
        if not (r.get(COL_URL) or "").strip():
            continue
        buckets[stratum_of(r, url_counts)].append(r)

    print("\n전체 분포 (규칙으로 나눈 층)")
    for s, b in buckets.items():
        print(f"  {s:12s} {len(b):5d}건")

    # 정렬 키: 상품코드 - 재실행 시 같은 순서를 보장
    picked = []
    for s, b in buckets.items():
        b_sorted = sorted(b, key=lambda r: (r.get(COL_CODE) or "", r.get(COL_PID) or ""))
        for r in evenly_spaced(b_sorted, args.per_stratum):
            picked.append((s, r))
    print(f"\n표본 {len(picked)}건 선정 (층마다 최대 {args.per_stratum}건, 등간격)")

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": "quest2-parts-image-audit/1.0 (PoC; local)"})

    out_rows = []
    ok = skipped = failed = 0
    for i, (stratum, r) in enumerate(picked, 1):
        url = (r.get(COL_URL) or "").strip()
        code = (r.get(COL_CODE) or "").strip() or "NOCODE"
        # 파일명 충돌 방지: URL 해시를 붙인다
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
        ext = os.path.splitext(url)[1].lower() or ".jpg"
        if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
            ext = ".jpg"
        fname = f"{stratum}__{re.sub(r'[^A-Za-z0-9]', '', code)}__{h}{ext}"
        dest = IMG_DIR / fname

        status = ""
        if dest.exists() and not args.overwrite:
            status = "skip"
            skipped += 1
        elif not url.lower().startswith(("http://", "https://")):
            # 데모 자료(src/00)는 URL 자리에 로컬 경로를 넣는다.
            # 내려받지 않고 복사한다. 그래야 원본 CSV 없이도 01~13 이 그대로 돈다.
            try:
                dest.write_bytes(Path(url).read_bytes())
                status = "copy"
                ok += 1
            except Exception as e:  # noqa: BLE001
                status = f"fail:{type(e).__name__}"
                failed += 1
        else:
            try:
                resp = session.get(url, timeout=args.timeout)
                resp.raise_for_status()
                dest.write_bytes(resp.content)
                status = "ok"
                ok += 1
                time.sleep(args.delay)
            except Exception as e:  # noqa: BLE001 - 실패도 기록으로 남긴다
                status = f"fail:{type(e).__name__}"
                failed += 1

        # 내용 해시. 같은 그림이 몇 건에 붙어 있는지 세려면 필요하다.
        # 표본 300건이 실제로는 서로 다른 그림 몇 장인지가 채점에서 중요해진다.
        sha1 = (hashlib.sha1(dest.read_bytes()).hexdigest()[:16]
                if dest.exists() else "")

        out_rows.append({
            "stratum": stratum,
            "file": fname if status != "" and not status.startswith("fail") else "",
            "download_status": status,
            "bytes": dest.stat().st_size if dest.exists() else 0,
            "sha1": sha1,
            COL_CODE: r.get(COL_CODE, ""),
            COL_PID: r.get(COL_PID, ""),
            COL_NAME: r.get(COL_NAME, ""),
            COL_URL: url,
            "url_share_count": url_counts[url],
            "label_true": "",      # 사람이 채울 칸 - 모델 실행 전에 채운다
            "label_note": "",
        })

        if i % 25 == 0 or i == len(picked):
            print(f"  {i}/{len(picked)}  성공 {ok} / 건너뜀 {skipped} / 실패 {failed}")

    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)

    print(f"\n이미지: {IMG_DIR}")
    print(f"명세:   {MANIFEST}")
    print(f"결과:   성공 {ok} / 건너뜀 {skipped} / 실패 {failed}")
    if failed:
        print("실패 건은 manifest의 download_status 열에 사유가 남아 있음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
