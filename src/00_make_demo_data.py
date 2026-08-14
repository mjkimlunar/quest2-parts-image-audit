"""
00 - 데모 자료 만들기 (원본 상품 CSV 없이 파이프라인을 끝까지 돌려 보기 위한 것)

이 저장소에는 실제 스마트스토어 상품 CSV와 상품 이미지를 넣지 않았다.
사업 자료이기 때문이다. 그래서 남이 클론하면 01 부터 막힌다.

이 스크립트가 그 자리를 메운다. 실제 자료와 **같은 구조**를 갖는 가짜 상품 목록과
가짜 이미지를 만들어, 01~13 을 그대로 돌릴 수 있게 한다.

무엇을 흉내 내는가
  네 종류의 이미지와 그 비율, 그리고 이 PoC가 실제로 걸려 넘어졌던 자리들이다.

  생성카드      로고 + "Part No : 12345 - 6789A" + 한글 품명. 파일명이 품번이다
  개인결제      "개인결제" 글자. 여러 상품이 그림 한 장을 공유한다
  카테고리공용   가짜 제품 사진 + 카테고리 제목.
                일부에는 "상품의 이해를 돕기위한 대표이미지 입니다" 문구가 있고
                **일부에는 없다** - 실제 OIL-FILTER 이미지가 그랬고,
                그것이 C1 이 못 맞히는 16건의 원인이었다
  실물사진      가짜 제품 사진. 포장 라벨에 **품번이 인쇄돼 있다**
                - 실제 기어오일 병이 그랬고, 그것이 보조 근거가 오작동한 원인이었다

정답은 따로 파일로 남긴다(demo_truth.csv). 03 이 그 파일을 읽어 라벨을 만든다.
가짜 자료라도 정답을 모델보다 먼저 정해 두는 순서는 지킨다.

한글 글꼴이 없으면 한글이 네모로 그려지고 OCR 이 못 읽는다. 그때는 경고를 낸다.

사용법:
  python src/00_make_demo_data.py
  python src/00_make_demo_data.py --products 600 --out data/demo
"""

import argparse
import csv
import math
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]

# 실제 자료의 비율 (docs/01-문제정의서.md 3절)
MIX = {
    "card_generated": 0.762,
    "real_photo": 0.133,
    "payment_placeholder": 0.053,
    "category_stock": 0.052,
}

PART_NAMES = [
    "브라케트 어셈블리-엔진 마운팅", "풀리-댐퍼", "펌프 어셈블리-쿨런트",
    "리브드 벨트-V", "텐셔너 어셈블리", "코일 어셈블리-이그니션",
    "센서 어셈블리-산소", "디스크-프론트 휠 브레이크", "캡 어셈블리-휠 허브",
    "래치 어셈블리-후드", "미러 어셈블리-아웃사이드 리어 뷰,좌측",
    "스캘프-아웃 사이드 리어 뷰 미러,우측", "필터 어셈블리-에어",
    "볼트-아이들러", "패드 키트-리어 디스크 브레이크", "링크 어셈블리-스태빌라이저",
    "커버-프론트 도어 아웃사이드 핸들", "와이어링 앗세이-프론트",
]
CATEGORIES = [
    ("OIL-FILTER", False),          # 안내 문구 없음 - 실제 자료와 같은 함정
    ("Air Filter", True),
    ("브레이크 패드", True),
    ("연료필터 앗세이", True),
    ("연료필터 카트리지", False),    # 안내 문구 없음
]
CAPTION = "상품의 이해를 돕기위한 대표이미지 입니다."

COLS = [
    "그룹상품번호", "상품번호(스마트스토어)", "판매자상품코드", "상품명", "채널",
    "판매상태", "전시상태", "재고수량", "판매가", "대표이미지 URL", "상품등록일",
]


def load_font(size: int, bold: bool = False) -> tuple[ImageFont.FreeTypeFont, bool]:
    """한글이 그려지는 글꼴을 찾는다. 못 찾으면 (기본글꼴, False)."""
    names = (["malgunbd.ttf", "malgun.ttf"] if bold else ["malgun.ttf"])
    names += ["NanumGothic.ttf", "AppleGothic.ttf", "NotoSansCJK-Regular.ttc",
              "DejaVuSans.ttf"]
    for n in names:
        try:
            f = ImageFont.truetype(n, size)
            # 한글을 그릴 수 있는지 대충 확인
            ok = n not in ("DejaVuSans.ttf",)
            return f, ok
        except OSError:
            continue
    return ImageFont.load_default(), False


def part_number(rng: random.Random) -> str:
    head = rng.randint(10000, 99999)
    tail = "".join(rng.choice("0123456789ABCDEFGHJKLMNPRSTVWXY") for _ in range(5))
    return f"{head}{tail}"


def fake_photo(rng: random.Random, size: int) -> Image.Image:
    """제품 사진처럼 보이는 그림. 글자는 넣지 않는다.

    진짜 사진이 아니어도 된다. OCR 이 '표시 글자를 못 찾는' 상황만 만들면
    이 PoC 의 판정 구조를 시험하기에 충분하다.
    """
    bg = Image.new("RGB", (size, size), (
        rng.randint(200, 245), rng.randint(200, 245), rng.randint(200, 245)))
    d = ImageDraw.Draw(bg)
    # 바닥 그림자
    d.ellipse([size * 0.15, size * 0.62, size * 0.85, size * 0.80],
              fill=(rng.randint(170, 200),) * 3)
    # 부품 몸통
    base = (rng.randint(30, 120), rng.randint(30, 120), rng.randint(35, 130))
    shape = rng.choice(("box", "round", "ring"))
    if shape == "box":
        d.rounded_rectangle([size * .25, size * .28, size * .75, size * .68],
                            radius=int(size * .05), fill=base)
    elif shape == "round":
        d.ellipse([size * .27, size * .27, size * .73, size * .73], fill=base)
    else:
        d.ellipse([size * .24, size * .24, size * .76, size * .76], fill=base)
        d.ellipse([size * .38, size * .38, size * .62, size * .62],
                  fill=(rng.randint(200, 240),) * 3)
    # 광택
    d.ellipse([size * .33, size * .32, size * .52, size * .43],
              fill=tuple(min(255, c + 70) for c in base))
    return bg.filter(ImageFilter.GaussianBlur(0.6))


def draw_card(rng: random.Random, size: int, pno: str, name: str,
              font_ok: bool) -> Image.Image:
    """촬영하지 못한 부품에 붙이는 자동 생성 카드."""
    im = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(im)
    f_brand, _ = load_font(int(size * .045), bold=True)
    f_pno, _ = load_font(int(size * .042), bold=True)
    f_name, _ = load_font(int(size * .036))
    f_wm, _ = load_font(int(size * .12), bold=True)

    d.text((size * .5, size * .06), "HYUNDAI", font=f_brand, fill=(20, 40, 110),
           anchor="mm")
    d.text((size * .5, size * .12), "MOBIS", font=f_brand, fill=(20, 40, 110),
           anchor="mm")
    # 워터마크 (실제 자료에도 있다. OCR 을 방해하는 요소를 남겨 둔다)
    d.text((size * .5, size * .62), "AutoK", font=f_wm, fill=(238, 238, 240),
           anchor="mm")
    d.text((size * .5, size * .74), "Parts", font=f_wm, fill=(242, 238, 238),
           anchor="mm")

    d.text((size * .07, size * .44), f"Part No : {pno[:5]} - {pno[5:]}",
           font=f_pno, fill=(15, 15, 15))
    d.text((size * .07, size * .53), name if font_ok else "PART NAME",
           font=f_name, fill=(35, 35, 35))
    return im


def draw_payment(size: int, font_ok: bool) -> Image.Image:
    """선결제 안내 카드. 상품 이미지가 아니다."""
    im = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(im)
    f_brand, _ = load_font(int(size * .045), bold=True)
    f_big, _ = load_font(int(size * .16), bold=True)
    f_wm, _ = load_font(int(size * .12), bold=True)
    d.text((size * .5, size * .06), "HYUNDAI", font=f_brand, fill=(20, 40, 110),
           anchor="mm")
    d.text((size * .5, size * .12), "MOBIS", font=f_brand, fill=(20, 40, 110),
           anchor="mm")
    d.text((size * .5, size * .40), "개인결제" if font_ok else "PREPAY",
           font=f_big, fill=(90, 90, 95), anchor="mm")
    d.text((size * .5, size * .62), "AutoK", font=f_wm, fill=(236, 236, 240),
           anchor="mm")
    d.text((size * .5, size * .74), "Parts", font=f_wm, fill=(242, 236, 236),
           anchor="mm")
    return im


def draw_category(rng: random.Random, size: int, title: str, with_caption: bool,
                  font_ok: bool) -> Image.Image:
    """카테고리 대표 사진. with_caption 이 False 면 안내 문구가 없다.

    문구가 없는 쪽이 이 PoC 의 핵심 한계다 - 픽셀만으로는 실물사진과 구분되지 않는다.
    """
    im = fake_photo(rng, size)
    d = ImageDraw.Draw(im)
    f_title, _ = load_font(int(size * .07), bold=True)
    f_cap, _ = load_font(int(size * .030))

    d.rectangle([size * .03, size * .03, size * .55, size * .14],
                fill="white", outline=(60, 130, 70), width=3)
    d.text((size * .05, size * .085), title, font=f_title, fill=(70, 70, 70),
           anchor="lm")
    if with_caption:
        d.rectangle([size * .30, size * .90, size * .97, size * .965],
                    fill="white", outline=(60, 130, 70), width=2)
        d.text((size * .635, size * .932),
               CAPTION if font_ok else "REPRESENTATIVE IMAGE",
               font=f_cap, fill=(30, 30, 30), anchor="mm")
    return im


def draw_real(rng: random.Random, size: int, pno: str, font_ok: bool) -> Image.Image:
    """그 품번의 실물 사진. 포장 라벨에 품번이 인쇄돼 있다.

    이 품번 인쇄가 중요하다. '부품번호가 보이면 생성카드'라는 보조 근거가
    실제로 여기서 오작동했다(docs/03 사례 1).
    """
    im = fake_photo(rng, size)
    d = ImageDraw.Draw(im)
    f_lab, _ = load_font(int(size * .034), bold=True)
    f_sm, _ = load_font(int(size * .026))
    # 포장 라벨
    x0, y0 = size * .08, size * .06
    d.rectangle([x0, y0, x0 + size * .46, y0 + size * .17],
                fill="white", outline=(120, 120, 120), width=2)
    d.text((x0 + size * .02, y0 + size * .035), f"{pno[:5]} {pno[5:]}",
           font=f_lab, fill=(10, 10, 10))
    d.text((x0 + size * .02, y0 + size * .105),
           "MADE IN KOREA  QTY 1", font=f_sm, fill=(60, 60, 60))
    # 옅은 워터마크
    f_wm, _ = load_font(int(size * .10), bold=True)
    d.text((size * .5, size * .5), "AUTOK", font=f_wm, fill=(228, 228, 228),
           anchor="mm")
    return im


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "demo")
    ap.add_argument("--products", type=int, default=600,
                    help="만들 상품 수. 기본 600이면 01~13을 20분 안에 돌릴 수 있다")
    ap.add_argument("--size", type=int, default=600, help="이미지 한 변 픽셀")
    ap.add_argument("--seed", type=int, default=20260812,
                    help="같은 씨앗이면 같은 자료가 나온다")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    _, font_ok = load_font(20)
    if not font_ok:
        print("[경고] 한글 글꼴을 찾지 못했다. 한글 대신 영문으로 그린다.")
        print("       '개인결제'와 '대표이미지' 문구를 OCR이 읽을 수 없으므로")
        print("       C1/C3 결과가 실제와 달라진다. 한글 글꼴 설치를 권한다.")

    img_dir = args.out / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    n = args.products
    counts = {k: int(round(n * v)) for k, v in MIX.items()}
    counts["card_generated"] += n - sum(counts.values())   # 반올림 오차 흡수
    print(f"상품 {n}건 만들기")
    for k, v in counts.items():
        print(f"  {k:22s}{v:5d}건")

    # 여러 상품이 공유하는 그림은 미리 한 번만 만든다
    pay_name = "share_prepay.jpg"
    draw_payment(args.size, font_ok).save(img_dir / pay_name, quality=88)

    cat_files = []
    for i, (title, cap) in enumerate(CATEGORIES):
        fn = f"share_cat{i}.jpg"
        draw_category(rng, args.size, title, cap, font_ok).save(
            img_dir / fn, quality=88)
        cat_files.append((fn, title, cap))

    rows, truth = [], []
    pid = 13000000000
    used: set[str] = set()

    def new_pno() -> str:
        while True:
            p = part_number(rng)
            if p not in used:
                used.add(p)
                return p

    plan = ([("card_generated", None)] * counts["card_generated"]
            + [("real_photo", None)] * counts["real_photo"]
            + [("payment_placeholder", None)] * counts["payment_placeholder"]
            + [("category_stock", None)] * counts["category_stock"])
    rng.shuffle(plan)

    for label, _ in plan:
        pno = new_pno()
        name_ko = rng.choice(PART_NAMES)
        pid += rng.randint(11, 999)

        if label == "card_generated":
            # 파일명이 품번이다 -> 01 이 S1_codename 으로 분류한다
            fn = f"{pno}.jpg"
            draw_card(rng, args.size, pno, name_ko, font_ok).save(
                img_dir / fn, quality=88)
        elif label == "payment_placeholder":
            fn = pay_name
        elif label == "category_stock":
            fn = rng.choice(cat_files)[0]
        else:
            fn = f"p{rng.randrange(10**9, 10**10)}.jpg"
            draw_real(rng, args.size, pno, font_ok).save(img_dir / fn, quality=88)

        rows.append({
            "그룹상품번호": "",
            "상품번호(스마트스토어)": str(pid),
            "판매자상품코드": pno,
            "상품명": f"{name_ko} {pno} 현대모비스 순정품",
            "채널": "스마트스토어",
            "판매상태": "판매중",
            "전시상태": "전시중",
            "재고수량": str(rng.randint(0, 5)),
            "판매가": str(rng.randrange(3000, 400000, 10)),
            # 01 은 http 가 아니면 내려받지 않고 그대로 복사한다
            "대표이미지 URL": str((img_dir / fn).resolve()),
            "상품등록일": "2026-07-21 18:40:51",
        })
        truth.append({"판매자상품코드": pno, "label_true": label, "file": fn})

    csv_path = args.out / "스마트스토어상품_demo.csv"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)

    truth_path = args.out / "demo_truth.csv"
    with open(truth_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["판매자상품코드", "label_true", "file"])
        w.writeheader()
        w.writerows(truth)

    n_img = len(list(img_dir.glob("*.jpg")))
    print(f"\n상품 목록  -> {csv_path}")
    print(f"정답       -> {truth_path}")
    print(f"이미지     -> {img_dir}  ({n_img}장, 공유 그림 {1 + len(cat_files)}장 포함)")

    no_cap = [t for _, t, c in cat_files if not c]
    print(f"\n안내 문구가 없는 카테고리 그림: {no_cap}")
    print("  이 그림들은 픽셀만으로는 실물사진과 구분되지 않는다.")
    print("  C1(OCR 단독)이 틀리고 C3(OCR+URL공유)가 맞히는 자리다.")

    print("\n다음 단계")
    print(f"  python src/01_sample_and_download.py --csv {csv_path} --per-stratum 40")
    print(f"  python src/03_write_labels.py --truth {truth_path}")
    print("  (그다음은 README 의 실행 순서와 같다)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
