"""
02 - 층별 컨택트시트 만들기

내려받은 표본을 층마다 격자로 붙여 한 장으로 만든다.
사람이 눈으로 종류를 파악하기 위한 것이고, 라벨링 시트의 원본이기도 하다.

숫자만 보고 판단하지 않기 위한 단계다. 규칙이 나눈 층(S1/S2/S3)과
실제 이미지 종류가 얼마나 어긋나는지는 그려 보기 전에는 알 수 없다.

사용법:
  python src/02_contact_sheet.py --cols 6 --rows 6 --cell 180
"""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
IMG_DIR = ROOT / "data" / "sample_images"
MANIFEST = ROOT / "data" / "sample_manifest.csv"
OUT_DIR = ROOT / "out" / "contact_sheets"

# 한글 품명은 시트에 넣지 않는다(폰트 의존을 피함). 색인 번호와 품번만 표기하고
# 품명은 라벨링 HTML에서 브라우저 폰트로 보여 준다.
LABEL_H = 26


def load_font(size: int):
    for name in ("malgun.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fit(img: Image.Image, box: int) -> Image.Image:
    """비율을 유지한 채 box x box 안에 넣고 흰 바탕에 가운데 정렬."""
    img = img.convert("RGB")
    img.thumbnail((box, box), Image.LANCZOS)
    canvas = Image.new("RGB", (box, box), (245, 245, 245))
    canvas.paste(img, ((box - img.width) // 2, (box - img.height) // 2))
    return canvas


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--rows", type=int, default=6)
    ap.add_argument("--cell", type=int, default=180)
    args = ap.parse_args()

    with open(MANIFEST, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    by_stratum = defaultdict(list)
    for i, r in enumerate(rows):
        if r["file"]:
            by_stratum[r["stratum"]].append((i, r))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    font = load_font(13)
    per_sheet = args.cols * args.rows
    made = []

    for stratum, items in sorted(by_stratum.items()):
        for sheet_no in range((len(items) + per_sheet - 1) // per_sheet):
            chunk = items[sheet_no * per_sheet:(sheet_no + 1) * per_sheet]
            cell_h = args.cell + LABEL_H
            sheet = Image.new(
                "RGB", (args.cols * args.cell, args.rows * cell_h), (255, 255, 255)
            )
            draw = ImageDraw.Draw(sheet)
            for k, (idx, r) in enumerate(chunk):
                cx, cy = (k % args.cols) * args.cell, (k // args.cols) * cell_h
                try:
                    with Image.open(IMG_DIR / r["file"]) as im:
                        sheet.paste(fit(im, args.cell), (cx, cy))
                except Exception as e:  # noqa: BLE001
                    draw.rectangle(
                        [cx, cy, cx + args.cell - 1, cy + args.cell - 1],
                        fill=(255, 230, 230),
                    )
                    draw.text((cx + 6, cy + 6), f"ERR {type(e).__name__}",
                              fill=(150, 0, 0), font=font)
                draw.rectangle(
                    [cx, cy, cx + args.cell - 1, cy + args.cell - 1],
                    outline=(200, 200, 200),
                )
                code = (r["판매자상품코드"] or "-")[:18]
                draw.text((cx + 4, cy + args.cell + 4), f"#{idx}  {code}",
                          fill=(20, 20, 20), font=font)

            out = OUT_DIR / f"{stratum}_sheet{sheet_no + 1}.png"
            sheet.save(out)
            made.append((out, len(chunk)))
            print(f"  {out.name}  ({len(chunk)}칸)")

    print(f"\n컨택트시트 {len(made)}장: {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
