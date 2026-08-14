"""
04 - 라벨 검수용 HTML 만들기

data/labels_ground_truth.csv 를 썸네일과 함께 한 화면에 펼친다.
정답 라벨을 사람이 다시 확인하기 위한 도구다.

라벨은 컨택트시트를 보고 판정했으므로, 여기서 틀린 칸을 발견하면
src/03_write_labels.py 의 색인 목록을 고치고 다시 돌린다.
결과 화면에서 직접 고치지 않는 이유는, 고친 기록이 코드에 남아야
나중에 "언제 무엇을 바꿨는지"를 되짚을 수 있기 때문이다.

모델 예측 결과 파일이 있으면 같이 얹어 틀린 칸에 표시한다.

사용법:
  python src/04_label_viewer.py
  python src/04_label_viewer.py --pred out/predictions_siglip.csv
"""

import argparse
import base64
import csv
import html
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMG_DIR = ROOT / "data" / "sample_images"
LABELS = ROOT / "data" / "labels_ground_truth.csv"

LABEL_KO = {
    "card_generated": "생성카드",
    "payment_placeholder": "개인결제",
    "category_stock": "카테고리공용",
    "real_photo": "실물사진",
}
LABEL_COLOR = {
    "card_generated": "#c2410c",
    "payment_placeholder": "#6b7280",
    "category_stock": "#a16207",
    "real_photo": "#15803d",
}


def img_src(path: Path, embed: bool) -> str:
    """기본은 상대경로 참조.

    300장을 base64로 심으면 73MB짜리 HTML이 되어 브라우저도 저장소도 버겁다.
    HTML 하나만 따로 넘겨야 할 때만 --embed 로 내장한다.
    """
    if not path.exists():
        return ""
    if not embed:
        # out/ 에서 data/sample_images/ 로
        return "../data/sample_images/" + path.name
    ext = path.suffix.lower().lstrip(".")
    mime = "jpeg" if ext in ("jpg", "jpeg") else ext
    return f"data:image/{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", type=Path, default=None,
                    help="예측 결과 CSV (idx, pred 열 필요)")
    ap.add_argument("--out", type=Path, default=ROOT / "out" / "label_viewer.html")
    ap.add_argument("--embed", action="store_true",
                    help="이미지를 HTML 안에 base64로 심는다 (파일 하나로 전달할 때만)")
    args = ap.parse_args()

    with open(LABELS, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    preds: dict[str, dict] = {}
    if args.pred and args.pred.exists():
        with open(args.pred, encoding="utf-8-sig", newline="") as f:
            preds = {r["idx"]: r for r in csv.DictReader(f)}

    counts = Counter(r["label_true"] for r in rows)
    n_wrong = sum(
        1 for r in rows
        if preds.get(r["idx"], {}).get("pred", r["label_true"]) != r["label_true"]
    )

    cards = []
    for r in rows:
        true = r["label_true"]
        p = preds.get(r["idx"], {})
        pred = p.get("pred", "")
        score = p.get("score", "")
        wrong = bool(pred) and pred != true

        pred_html = ""
        if pred:
            mark = "✗" if wrong else "✓"
            pred_html = (
                f'<div class="pred {"bad" if wrong else "good"}">'
                f'{mark} 예측 {html.escape(LABEL_KO.get(pred, pred))}'
                f'{" · " + html.escape(str(score)) if score else ""}</div>'
            )

        cards.append(f"""
    <figure class="card{' wrong' if wrong else ''}" data-true="{html.escape(true)}">
      <img loading="lazy" src="{img_src(IMG_DIR / r['file'], args.embed)}" alt="">
      <figcaption>
        <div class="idx">#{html.escape(r['idx'])} · {html.escape(r['stratum'])}</div>
        <div class="code">{html.escape(r['판매자상품코드'])}</div>
        <div class="name">{html.escape(r['상품명'][:60])}</div>
        <div class="tag" style="background:{LABEL_COLOR[true]}">
          {html.escape(LABEL_KO[true])} · {html.escape(r['needs_photo'])}
        </div>
        {pred_html}
      </figcaption>
    </figure>""")

    legend = " ".join(
        f'<span class="chip" style="background:{LABEL_COLOR[k]}">{v} {counts[k]}</span>'
        for k, v in LABEL_KO.items()
    )
    pred_note = (
        f'<p class="warn">예측 얹음: {args.pred.name} · 틀린 칸 {n_wrong}건 (붉은 테두리)</p>'
        if preds else
        '<p class="note">아직 모델 예측을 얹지 않았습니다. 이 화면은 사람이 정한 정답 라벨만 보여 줍니다.</p>'
    )

    doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<title>부품 상품이미지 라벨 검수 ({len(rows)}건)</title>
<style>
  body {{ font-family: "Malgun Gothic", system-ui, sans-serif; margin: 0; background:#f8fafc; color:#0f172a; }}
  header {{ position: sticky; top:0; background:#fff; border-bottom:1px solid #e2e8f0;
            padding:14px 20px; z-index:10; }}
  h1 {{ font-size:17px; margin:0 0 8px; }}
  .chip {{ display:inline-block; color:#fff; padding:3px 9px; border-radius:99px;
           font-size:12px; margin-right:6px; }}
  .note, .warn {{ font-size:12.5px; margin:8px 0 0; color:#475569; }}
  .warn {{ color:#b91c1c; font-weight:600; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(190px,1fr));
           gap:12px; padding:16px 20px; }}
  .card {{ background:#fff; border:1px solid #e2e8f0; border-radius:8px;
           overflow:hidden; margin:0; }}
  .card.wrong {{ border:2px solid #dc2626; }}
  .card img {{ width:100%; aspect-ratio:1; object-fit:contain; background:#f1f5f9;
               display:block; }}
  figcaption {{ padding:7px 9px; font-size:11.5px; line-height:1.45; }}
  .idx {{ color:#94a3b8; font-size:10.5px; }}
  .code {{ font-family:Consolas,monospace; font-weight:700; }}
  .name {{ color:#475569; height:2.9em; overflow:hidden; }}
  .tag {{ display:inline-block; color:#fff; padding:2px 7px; border-radius:4px;
          font-size:11px; margin-top:4px; }}
  .pred {{ margin-top:4px; font-size:11px; font-weight:600; }}
  .pred.good {{ color:#15803d; }} .pred.bad {{ color:#dc2626; }}
  button {{ font:inherit; font-size:12px; padding:4px 10px; margin-right:5px;
            border:1px solid #cbd5e1; background:#fff; border-radius:5px; cursor:pointer; }}
  button.on {{ background:#0f172a; color:#fff; }}
</style></head><body>
<header>
  <h1>부품 상품이미지 라벨 검수 &middot; 표본 {len(rows)}건</h1>
  <div>{legend}</div>
  <div style="margin-top:9px">
    <button class="on" data-f="all">전체</button>
    {"".join(f'<button data-f="{k}">{v}</button>' for k, v in LABEL_KO.items())}
    <button data-f="wrong">틀린 것만</button>
  </div>
  {pred_note}
</header>
<div class="grid">{"".join(cards)}</div>
<script>
  const btns = document.querySelectorAll('button[data-f]');
  const cards = document.querySelectorAll('.card');
  btns.forEach(b => b.onclick = () => {{
    btns.forEach(x => x.classList.remove('on'));
    b.classList.add('on');
    const f = b.dataset.f;
    cards.forEach(c => {{
      const show = f === 'all' ? true
                 : f === 'wrong' ? c.classList.contains('wrong')
                 : c.dataset.true === f;
      c.style.display = show ? '' : 'none';
    }});
  }});
</script>
</body></html>"""

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(doc, encoding="utf-8")
    size_mb = args.out.stat().st_size / 1024 / 1024
    mode = "이미지 내장" if args.embed else "이미지 상대경로 참조 (data/sample_images 와 함께 두어야 함)"
    print(f"검수 화면 -> {args.out}  ({size_mb:.1f} MB, {mode})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
