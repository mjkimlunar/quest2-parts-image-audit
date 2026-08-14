"""
09 - 후보 채점

out/predictions_*.csv 를 모두 읽어 성공 기준(문제 정의서 6절) 대비로 채점한다.

  S-1  S2_shared 안에서 개인결제/카테고리공용 분리 정확도 >= 90%   (주 기준)
  S-2  표본 300건 4종 분류 정확도 >= 82.0% (규칙 기준선 이상)
  S-3  #295 를 생성카드로 맞히는가
  S-4  '모른다'로 넘기는 임계값 구간이 있는가
       (넘긴 것 제외 정확도 >= 98% 이면서 넘기는 비율 <= 20%)

표본은 층마다 100건씩 균등하게 뽑았으므로, 표본 정확도를 전체 정확도로 읽으면 안 된다.
층 크기로 가중한 값을 함께 낸다.

사용법:
  python src/09_evaluate.py
  python src/09_evaluate.py --md docs/_표_검증결과.md
"""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

from common import LABEL_KO, LABELS, OUT_DIR, STRATUM_N

TOTAL = sum(STRATUM_N.values())
S1_TARGET, S2_TARGET = 0.90, 0.820
S4_ACC, S4_ABSTAIN = 0.98, 0.20
HARD_CASE = "295"


def load(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def weighted_accuracy(rows: list[dict]) -> float:
    """층별 정확도를 층 크기로 가중해 전체 정확도를 추정한다."""
    by_s = defaultdict(list)
    for r in rows:
        by_s[r["stratum"]].append(r)
    num = sum(
        STRATUM_N[s] * (sum(1 for r in rs if r["pred"] == r["label_true"]) / len(rs))
        for s, rs in by_s.items() if s in STRATUM_N
    )
    return num / TOTAL


def unique_image_accuracy(rows: list[dict]) -> tuple[int, int]:
    """서로 다른 그림 기준 정확도.

    같은 그림이 여러 상품에 붙어 있으면 건 단위 정확도가 부풀려진다.
    개인결제 카드는 표본 50건이 전부 같은 그림 한 장이라, 그 한 장을 맞히면
    50건이 한꺼번에 맞는다. 그림 단위로 세면 그 한 장은 1로 계산된다.

    그림 하나에 여러 판정이 붙으면(같은 그림이 다른 라벨로 쓰였다면) 다수결로 본다.
    """
    by_img: dict[str, list] = defaultdict(list)
    for r in rows:
        key = r.get("sha1") or r.get("file", "")
        if key:
            by_img[key].append(r)
    hit = 0
    for group in by_img.values():
        preds = Counter(r["pred"] for r in group)
        trues = Counter(r["label_true"] for r in group)
        if preds.most_common(1)[0][0] == trues.most_common(1)[0][0]:
            hit += 1
    return hit, len(by_img)


def s1_score(rows: list[dict]) -> tuple[int, int]:
    sub = [r for r in rows if r["stratum"] == "S2_shared"
           and r["label_true"] in ("payment_placeholder", "category_stock")]
    return sum(1 for r in sub if r["pred"] == r["label_true"]), len(sub)


def s4_band(rows: list[dict]) -> tuple[float, float, float, float] | None:
    """점수를 올려 가며 '넘긴 것 제외 정확도'와 '넘기는 비율'을 함께 본다.

    임계값을 걸 수 있으려면 점수가 있어야 한다. 규칙 후보는 점수가 없어 여기서 빠진다.
    두 조건을 함께 만족하는 구간이 없으면 없다고 적는다. 임의로 정하지 않는다.
    """
    scored = [r for r in rows if r.get("score", "").strip()]
    if len(scored) < len(rows):
        return None
    vals = sorted({float(r["score"]) for r in scored})
    band = []
    for t in vals:
        kept = [r for r in scored if float(r["score"]) >= t]
        if not kept:
            continue
        acc = sum(1 for r in kept if r["pred"] == r["label_true"]) / len(kept)
        abstain = 1 - len(kept) / len(scored)
        if acc >= S4_ACC and abstain <= S4_ABSTAIN:
            band.append((t, acc, abstain))
    if not band:
        return None
    lo, hi = band[0], band[-1]
    return lo[0], hi[0], hi[1], hi[2]


def confusion(rows: list[dict]) -> str:
    c = Counter((r["label_true"], r["pred"]) for r in rows)
    head = "| 정답 \\ 예측 | " + " | ".join(LABEL_KO[l] for l in LABELS) + " |"
    sep = "|---" * (len(LABELS) + 1) + "|"
    body = []
    for t in LABELS:
        cells = []
        for p in LABELS:
            n = c.get((t, p), 0)
            cells.append(f"**{n}**" if t == p and n else (str(n) if n else "·"))
        body.append(f"| {LABEL_KO[t]} | " + " | ".join(cells) + " |")
    return "\n".join([head, sep] + body)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=OUT_DIR / "evaluation_table.md")
    args = ap.parse_args()

    files = sorted(OUT_DIR.glob("predictions_*.csv"))
    if not files:
        raise SystemExit("[중단] out/predictions_*.csv 가 없다. 후보 스크립트를 먼저 돌린다")

    results = []
    for p in files:
        name = p.stem.replace("predictions_", "")
        rows = load(p)
        hit = sum(1 for r in rows if r["pred"] == r["label_true"])
        s1h, s1n = s1_score(rows)
        hard = next((r for r in rows if r["idx"] == HARD_CASE), None)
        band = s4_band(rows)
        uh, un = unique_image_accuracy(rows)
        results.append({
            "name": name, "rows": rows,
            "acc": hit / len(rows), "n": len(rows),
            "wacc": weighted_accuracy(rows),
            "uacc": uh / un if un else 0.0, "uh": uh, "un": un,
            "s1": s1h / s1n if s1n else 0.0, "s1h": s1h, "s1n": s1n,
            "s3": (hard["pred"] == "card_generated") if hard else None,
            "s3pred": hard["pred"] if hard else "-",
            "band": band,
        })

    results.sort(key=lambda d: (-d["s1"], -d["acc"]))

    lines = ["# 후보 채점 결과", "",
             f"표본 {results[0]['n']}건 (층마다 100건) · 전체 {TOTAL:,}건", "",
             "## 성공 기준 대비", "",
             "| 후보 | S-1 S2 분리 (≥90%) | S-2 표본 정확도 (≥82.0%) | 가중 정확도 | 그림 단위 정확도 | S-3 #295 | S-4 임계값 구간 |",
             "|---|---|---|---|---|---|---|"]

    for d in results:
        s1 = f"{d['s1']:.1%} ({d['s1h']}/{d['s1n']}) {'✅' if d['s1'] >= S1_TARGET else '❌'}"
        s2 = f"{d['acc']:.1%} {'✅' if d['acc'] >= S2_TARGET else '❌'}"
        s3 = ("✅ 맞힘" if d["s3"] else f"❌ {LABEL_KO.get(d['s3pred'], d['s3pred'])}로 봄")
        if d["band"] is None:
            s4 = "❌ 점수 없음 / 구간 없음"
        else:
            lo, hi, acc, ab = d["band"]
            s4 = f"✅ {lo:.4f}~{hi:.4f} (정확도 {acc:.1%}, 넘김 {ab:.1%})"
        ua = f"{d['uacc']:.1%} ({d['uh']}/{d['un']}장)"
        lines.append(f"| **{d['name']}** | {s1} | {s2} | {d['wacc']:.1%} | {ua} | {s3} | {s4} |")

    lines += ["",
              "> **가중 정확도**는 층 크기(S1 3,038 / S2 403 / S3 545)로 되돌린 전체 추정치다.",
              "> **그림 단위 정확도**는 같은 그림이 여러 상품에 붙어 생기는 부풀림을 걷어낸 값이다.",
              f"> 표본 {results[0]['n']}건은 서로 다른 그림 {results[0]['un']}장으로 이루어져 있다.",
              ""]

    for d in results:
        lines += ["", f"## {d['name']} 혼동표", "", confusion(d["rows"]), ""]
        wrong = [r for r in d["rows"] if r["pred"] != r["label_true"]]
        if wrong:
            lines.append(f"틀린 {len(wrong)}건")
            lines.append("")
            lines.append("| # | 층 | 정답 | 예측 | 점수 | 근거 |")
            lines.append("|---|---|---|---|---|---|")
            for r in wrong[:25]:
                lines.append(
                    f"| {r['idx']} | {r['stratum']} | {LABEL_KO[r['label_true']]} | "
                    f"{LABEL_KO.get(r['pred'], r['pred'])} | {r.get('score', '') or '-'} | "
                    f"{(r.get('evidence', '') or '-')[:70]} |")
            if len(wrong) > 25:
                lines.append(f"| … | | | | | 나머지 {len(wrong) - 25}건은 예측 CSV 참조 |")
        else:
            lines.append("틀린 건 없음")

    md = "\n".join(lines)
    args.md.parent.mkdir(parents=True, exist_ok=True)
    args.md.write_text(md, encoding="utf-8")

    # 화면 요약
    print(f"{'후보':14s}{'S-1 S2분리':>12s}{'표본':>8s}{'가중':>8s}{'그림단위':>10s}{'S-3':>6s}  S-4")
    for d in results:
        band = "없음" if d["band"] is None else f"{d['band'][0]:.3f}~{d['band'][1]:.3f}"
        print(f"{d['name']:14s}{d['s1']:11.1%}{d['acc']:8.1%}{d['wacc']:8.1%}"
              f"{d['uacc']:10.1%}{'O' if d['s3'] else 'X':>6s}  {band}")
    print(f"\n-> {args.md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
