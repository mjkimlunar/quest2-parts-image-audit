"""
08 - 후보 C2: SigLIP2 제로샷 분류

그림과 설명 문장을 같은 좌표계에 놓고, 어느 설명에 가까운지로 종류를 가른다.
학습은 하지 않는다(제로샷). 이 업무를 위해 만들어진 모델이 아니라 범용 모델을
그대로 가져다 쓰는 쪽이 어디까지 되는지 보는 것이 목적이다.

SigLIP 계열을 고른 이유는 두 가지다.
  1. 여러 언어를 함께 학습해 한국어 문장을 그대로 넣을 수 있다
  2. 짝마다 맞다/아니다를 따로 학습해서 점수에 임계값을 걸 수 있다
     softmax 로 바꾸면 합이 1이 되어 '어느 것도 아니다'를 표현할 자리가 사라진다.
     그래서 sigmoid 를 그대로 쓴다.

설명 문장은 코드에 박지 않고 --prompts 로 바꿀 수 있게 한다.
문장을 바꾸면 결과가 크게 달라지므로, 쓴 문장을 결과 파일에 함께 남긴다.

사용법:
  python src/08_candidate_c2_siglip.py
  python src/08_candidate_c2_siglip.py --model google/siglip2-base-patch16-224
  python src/08_candidate_c2_siglip.py --prompts data/prompts.json
"""

import argparse
import csv
import json
import time
from pathlib import Path

import torch
from PIL import Image

from common import (IMG_DIR, LABELS, OUT_DIR, load_labeled_rows, quick_report,
                    write_predictions)

# 라벨마다 설명 문장 여러 개. 여러 개를 쓰는 이유는 한 문장이 우연히 잘 맞거나
# 잘 안 맞는 것을 줄이기 위해서다. 라벨 점수는 그 라벨 문장들 중 최댓값으로 한다.
DEFAULT_PROMPTS = {
    "card_generated": [
        "부품번호와 품명만 글자로 적혀 있는 흰 배경 카드",
        "a plain white placeholder card showing only a part number and text",
        "a text-only catalog card with a logo, no photograph of a product",
    ],
    "payment_placeholder": [
        "개인결제라고 크게 적힌 안내 이미지",
        "an image whose only content is large text meaning personal payment",
        "a notice card with large Korean letters and no product",
    ],
    "category_stock": [
        "부품 사진 위아래에 대표이미지 안내 문구가 있는 상품 이미지",
        "a product photo with a category title and a disclaimer caption",
        "a generic representative photo of a product category with text overlay",
    ],
    "real_photo": [
        "자동차 부품을 직접 찍은 사진",
        "a photograph of an actual car part or its package",
        "a real photo of a mechanical component on a plain background",
    ],
}


def as_tensor(out):
    """get_*_features 의 반환형을 텐서로 맞춘다.

    transformers 판본에 따라 텐서를 그대로 주기도 하고
    BaseModelOutputWithPooling 을 주기도 한다 (5.x에서 바뀌었다).
    판본에 따라 조용히 다른 것을 계산하지 않도록 여기서 한 번에 흡수한다.
    """
    if isinstance(out, torch.Tensor):
        return out
    for attr in ("pooler_output", "last_hidden_state"):
        v = getattr(out, attr, None)
        if isinstance(v, torch.Tensor):
            return v if v.dim() == 2 else v[:, 0]
    raise TypeError(f"특징 텐서를 꺼낼 수 없음: {type(out)}")


def load_images(paths: list[Path]) -> list[Image.Image]:
    out = []
    for p in paths:
        with Image.open(p) as im:
            out.append(im.convert("RGB").copy())
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="google/siglip2-base-patch16-224")
    ap.add_argument("--prompts", type=Path, default=None,
                    help="설명 문장 JSON. 생략하면 기본 문장을 쓴다")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--threads", type=int, default=0, help="0이면 torch 기본값")
    args = ap.parse_args()

    if args.threads:
        torch.set_num_threads(args.threads)

    prompts = (json.loads(args.prompts.read_text(encoding="utf-8"))
               if args.prompts else DEFAULT_PROMPTS)
    for lab in LABELS:
        if lab not in prompts:
            raise SystemExit(f"[중단] '{lab}' 라벨의 설명 문장이 없다")

    # 문장을 한 줄로 펴고, 어느 문장이 어느 라벨 것인지 기억해 둔다
    texts, owner = [], []
    for lab in LABELS:
        for t in prompts[lab]:
            texts.append(t)
            owner.append(lab)

    from transformers import AutoModel, AutoProcessor

    print(f"모델 불러오는 중: {args.model}  (첫 실행이면 가중치를 내려받는다)")
    t0 = time.time()
    processor = AutoProcessor.from_pretrained(args.model)
    model = AutoModel.from_pretrained(args.model)
    model.eval()
    print(f"  {time.time() - t0:.1f}초")

    rows = [r for r in load_labeled_rows() if r["file"]]
    print(f"이미지 {len(rows)}건 · 설명 문장 {len(texts)}개 · CPU")

    # 문장은 한 번만 부호화하면 되므로 미리 계산해 둔다
    with torch.no_grad():
        tin = processor(text=texts, padding="max_length", truncation=True,
                        return_tensors="pt")
        tfeat = as_tensor(model.get_text_features(**tin))
        tfeat = tfeat / tfeat.norm(dim=-1, keepdim=True)

    logit_scale = model.logit_scale.exp()
    logit_bias = model.logit_bias

    all_scores = []
    t0 = time.time()
    for i in range(0, len(rows), args.batch):
        chunk = rows[i:i + args.batch]
        imgs = load_images([IMG_DIR / r["file"] for r in chunk])
        with torch.no_grad():
            iin = processor(images=imgs, return_tensors="pt")
            ifeat = as_tensor(model.get_image_features(**iin))
            ifeat = ifeat / ifeat.norm(dim=-1, keepdim=True)
            logits = ifeat @ tfeat.T * logit_scale + logit_bias
            # sigmoid 를 그대로 쓴다. softmax 로 바꾸지 않는다.
            probs = torch.sigmoid(logits)
        all_scores.append(probs)
        done = min(i + args.batch, len(rows))
        if done % 40 == 0 or done == len(rows):
            el = time.time() - t0
            print(f"  {done}/{len(rows)}  {el:.0f}초  ({el / done:.2f}초/장)")

    scores = torch.cat(all_scores)          # (N, 문장수)
    elapsed = time.time() - t0

    # 라벨 점수 = 그 라벨 문장들 중 최댓값
    per_label = torch.zeros(len(rows), len(LABELS))
    for j, lab in enumerate(LABELS):
        cols = [k for k, o in enumerate(owner) if o == lab]
        per_label[:, j] = scores[:, cols].max(dim=1).values

    preds, raw_rows = [], []
    for n, r in enumerate(rows):
        v = per_label[n]
        order = torch.argsort(v, descending=True)
        pred = LABELS[order[0]]
        top, second = v[order[0]].item(), v[order[1]].item()
        best_text = texts[max(
            (k for k, o in enumerate(owner) if o == pred),
            key=lambda k: scores[n, k].item())]
        preds.append({
            "idx": r["idx"], "file": r["file"], "sha1": r.get("sha1", ""),
            "stratum": r["stratum"],
            "label_true": r["label_true"], "pred": pred,
            "score": f"{top:.6f}",        # 반올림하지 않는다
            "margin": f"{top - second:.6f}",
            "evidence": f"'{best_text}'",
        })
        raw_rows.append({"idx": r["idx"], "label_true": r["label_true"],
                         **{f"p_{lab}": f"{per_label[n, j].item():.6f}"
                            for j, lab in enumerate(LABELS)}})

    # 중간 산출물: 라벨별 원시 점수. 임계값을 나중에 다시 훑을 때 쓴다.
    raw_path = OUT_DIR / "siglip_raw_scores.csv"
    with open(raw_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(raw_rows[0].keys()))
        w.writeheader()
        w.writerows(raw_rows)
    print(f"원시 점수 -> {raw_path}")

    (OUT_DIR / "siglip_prompts_used.json").write_text(
        json.dumps({"model": args.model, "prompts": prompts}, ensure_ascii=False, indent=2),
        encoding="utf-8")

    write_predictions(OUT_DIR / "predictions_C2_siglip.csv", preds)
    quick_report(preds, f"C2 SigLIP2 ({args.model})")
    print(f"\n처리 시간 {elapsed:.0f}초 = {elapsed / len(rows):.2f}초/장 (CPU)")
    print(f"전체 3,986건 환산 약 {elapsed / len(rows) * 3986 / 60:.0f}분")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
