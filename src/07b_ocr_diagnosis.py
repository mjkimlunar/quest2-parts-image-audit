"""
07b - C1이 왜 틀렸는지 OCR 원문을 열어 본다

정확도만 보고 인자를 만지면 표본에 맞춰 숫자만 올리게 된다.
틀린 건마다 OCR이 실제로 무엇을 읽었는지 보고, 어느 정거장에서 어긋났는지 가른다.

  (가) 글자를 아예 못 읽었다        -> 검출/인식 단계 문제. 인자로 해결 안 될 수 있다
  (나) 읽었는데 규칙이 안 잡았다     -> 낱말 목록 문제
  (다) 읽은 것을 규칙이 잘못 잡았다  -> 규칙이 의도하지 않은 것을 재고 있다

사용법:
  python src/07b_ocr_diagnosis.py
  python src/07b_ocr_diagnosis.py --show 6
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from common import LABEL_KO, OUT_DIR
from ocr_rules import KEYS, PARTNO_RE, flat, text_coverage

OCR_CACHE = OUT_DIR / "ocr_raw.json"
PRED = OUT_DIR / "predictions_C1_ocr.csv"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", type=int, default=4, help="조합마다 보여 줄 사례 수")
    ap.add_argument("--min-conf", type=float, default=0.20)
    args = ap.parse_args()

    cache = json.loads(OCR_CACHE.read_text(encoding="utf-8"))
    with open(PRED, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    wrong = [r for r in rows if r["pred"] != r["label_true"]]
    print(f"틀린 건 {len(wrong)}/{len(rows)}\n")

    groups: dict[tuple[str, str], list] = {}
    for r in wrong:
        groups.setdefault((r["label_true"], r["pred"]), []).append(r)

    for (true, pred), items in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        print("=" * 78)
        print(f"{LABEL_KO[true]} -> {LABEL_KO[pred]}   {len(items)}건")
        print("=" * 78)

        # 이 무리에서 무엇이 원인인지 세어 본다
        causes = Counter()
        for r in items:
            e = cache.get(r["file"], {"items": []})
            kept = [it for it in e["items"] if it["conf"] >= args.min_conf]
            joined_up = " ".join(it["text"] for it in kept).upper()
            has_partno = bool(PARTNO_RE.search(joined_up))
            has_key = {
                lab: any(k in flat(it["text"]) or (len(flat(it["text"])) >= 3
                                                   and flat(it["text"]) in k)
                         for it in kept for k in ks)
                for lab, ks in KEYS.items()
            }
            if not kept:
                causes["글자를 하나도 못 읽음"] += 1
            elif pred == "card_generated" and not has_key["card_generated"] and has_partno:
                causes["부품번호 형식 보조근거가 발동 (의도하지 않은 것을 잼)"] += 1
            elif not any(has_key.values()) and pred == "real_photo":
                causes["표시 낱말을 하나도 못 찾음"] += 1
            else:
                causes["기타"] += 1

        for c, n in causes.most_common():
            print(f"  원인: {c}  {n}건")
        print()

        for r in items[:args.show]:
            e = cache.get(r["file"], {"items": []})
            kept = [it for it in e["items"] if it["conf"] >= args.min_conf]
            texts = " | ".join(f"{it['text']}({it['conf']:.2f})" for it in kept[:9])
            print(f"  #{r['idx']:>3s} {r['stratum']:<12s} 점수 {r['score']}")
            print(f"       읽은 조각 {len(e['items'])}개 (conf>={args.min_conf}: {len(kept)}개) "
                  f"글자 점유율 {text_coverage(e):.3f}")
            print(f"       읽은 글자: {texts if texts else '(없음)'}")
            print(f"       판정 근거: {r['evidence'][:90]}")
            print()

    # 놓친 낱말이 원문에는 있었는지 따로 확인
    print("=" * 78)
    print("'대표이미지' 계열 문구를 실제로 읽었는가 (카테고리공용 51건)")
    print("=" * 78)
    cat = [r for r in rows if r["label_true"] == "category_stock"]
    found = notfound_any = 0
    weak = []
    for r in cat:
        e = cache.get(r["file"], {"items": []})
        hit = [it for it in e["items"]
               if any(k in flat(it["text"]) or (len(flat(it["text"])) >= 3
                                                and flat(it["text"]) in k)
                      for k in KEYS["category_stock"])]
        if hit:
            found += 1
            if max(it["conf"] for it in hit) < args.min_conf:
                weak.append((r["idx"], max(it["conf"] for it in hit),
                             hit[0]["text"]))
        else:
            notfound_any += 1
    print(f"  문구를 읽은 건       {found}건")
    print(f"  문구를 아예 못 읽은 건 {notfound_any}건")
    if weak:
        print(f"  읽었으나 신뢰도가 {args.min_conf} 미만이라 버려진 건 {len(weak)}건")
        for idx, c, t in weak[:8]:
            print(f"    #{idx}  conf={c:.3f}  '{t}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
