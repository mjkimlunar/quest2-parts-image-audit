"""OCR 결과를 라벨로 옮기는 규칙.

07(표본 채점)과 10(전체 대기열)이 같은 규칙을 쓰게 하려고 따로 뺐다.
두 곳에 같은 규칙을 복사해 두면 한쪽만 고쳐졌을 때 조용히 어긋난다.

여기서 하는 일은 AI가 아니다. 글자를 알아보는 것이 AI가 한 일이고,
읽어 낸 글자를 라벨로 옮기는 것은 아래의 얇은 규칙이다. 그 경계를 흐리지 않으려고
파일을 나눴다.
"""

import re

# 그림 안에 인쇄된 표시. 띄어쓰기와 기호를 지운 문자열에서 찾는다.
# OCR이 공백을 자주 흘리기 때문이다.
KEYS = {
    "card_generated": ["partno", "파트no"],
    "payment_placeholder": ["개인결제", "개인걸제", "게인결제", "개인결재"],
    "category_stock": ["대표이미지", "이해를돕기", "이해를돕기위한", "대표이미지입니다",
                       "돕기위한대표"],
}

# 생성카드 보조 근거: 현대모비스 부품번호 형식 (5자리 숫자 + 5자 이상 영숫자)
PARTNO_RE = re.compile(r"\d{5}[-\s]?[A-Z0-9]{5,}")


def flat(s: str) -> str:
    return re.sub(r"[\s\-_.:·]", "", s or "").lower()


def text_coverage(entry: dict) -> float:
    """글자 상자가 그림에서 차지하는 넓이 비율."""
    if not entry.get("items"):
        return 0.0
    w, h = entry.get("read_size", [1, 1])
    if not w or not h:
        return 0.0
    total = 0.0
    for it in entry["items"]:
        xs = [p[0] for p in it["box"]]
        ys = [p[1] for p in it["box"]]
        total += (max(xs) - min(xs)) * (max(ys) - min(ys))
    return min(total / (w * h), 1.0)


def classify(entry: dict, min_conf: float = 0.20,
             mark_threshold: float = 0.30,
             partno_conf: float = 0.0) -> tuple[str, float, float, str]:
    """표시 글자를 찾아 라벨을 정한다.

    판정 구조
      1. 세 가지 표시(Part No / 개인결제 / 대표이미지)를 찾고, 찾은 것 중
         신뢰도가 가장 높은 것을 고른다
      2. 그 신뢰도가 mark_threshold 이상이면 그 라벨로 판정한다
      3. 미만이면 real_photo 로 둔다 - "표시를 못 찾았다"는 뜻이다

    mark_threshold 를 인자로 드러낸 이유:
      처음에는 real_photo 점수를 (1 - 표시점수) 로 두고 넷 중 최댓값을 골랐는데,
      표시를 신뢰도 0.48 로 제대로 읽고도 (1-0.48)=0.52 가 더 커서 real_photo 가
      이기는 일이 생겼다. 경계가 0.5 에 암묵적으로 박혀 있었던 것이다.
      경계는 코드에 숨기지 않고 인자로 꺼낸다.

    partno_conf 의 기본값이 0(끔)인 이유:
      "Part No" 글자를 놓쳐도 부품번호 형식이 보이면 생성카드로 보려 했으나,
      실물 사진에도 포장 라벨에 품번이 인쇄돼 있어 그대로 발동했다.
      이 보조 근거는 '생성카드인가'가 아니라 '부품번호가 어디든 보이는가'를
      재고 있었다. 켜려면 값을 주면 되지만 기본은 끈다.

    돌려주는 것: (라벨, 점수, 1등과 2등 표시의 차, 근거 문자열)
    """
    items = [it for it in entry.get("items", []) if it["conf"] >= min_conf]

    marks = {k: 0.0 for k in KEYS}
    ev: dict[str, str] = {}

    for label, keys in KEYS.items():
        for it in items:
            ft = flat(it["text"])
            if not ft:
                continue
            for k in keys:
                # 조각이 낱말을 품거나, 낱말 안에 들어가는 짧은 조각이거나
                if k in ft or (len(ft) >= 3 and ft in k):
                    if it["conf"] > marks[label]:
                        marks[label] = it["conf"]
                        ev[label] = f"'{it['text'].strip()}' conf={it['conf']:.4f}"
                    break

    if partno_conf > 0 and marks["card_generated"] == 0.0:
        # 조각을 이어 붙여 찾지 않는다. 이어 붙이면 '86300' 과 'PARTS' 가 만나
        # '86300 PARTS' 라는 없는 부품번호가 생긴다. 조각 하나 안에서만 찾는다.
        for it in items:
            m = PARTNO_RE.search(it["text"].upper())
            if m and text_coverage(entry) > 0.02:
                marks["card_generated"] = partno_conf
                ev["card_generated"] = f"부품번호 형식 '{m.group()}' (보조 근거)"
                break

    ranked = sorted(marks.items(), key=lambda kv: kv[1], reverse=True)
    best_label, best = ranked[0]
    second = ranked[1][1]

    if best >= mark_threshold:
        return best_label, best, best - second, ev.get(best_label, "")

    why = (f"표시 글자 없음 (가장 높은 표시 {best:.4f} < 경계 {mark_threshold}, "
           f"글자 점유율 {text_coverage(entry):.3f}, 읽은 조각 {len(items)}개)")
    return "real_photo", 1.0 - best, mark_threshold - best, why
