# -*- coding: utf-8 -*-
"""把 TQP 資訊科技 6 份考卷 PDF（1-.pdf ~ 6-.pdf）整理成 questions.json。

來源：~/workspace/user/files/1-.pdf … 6-.pdf（每份一章，TNO I101…I106）
輸出：與 ITS App 完全相容的 questions.json（同 schema），另抽出題目圖片到 images/。

解析方法
- 文字：pdfplumber 抓文字層，以「正確解答為：X TNO：I…」切題；題幹/選項
  的斷行用「去換行＋刪中文間空格」接回；選項用 A/B/C/D 標記切分。
- 圖片：PyMuPDF（fitz）取每題「題號行 → 正確解答行」之間的內嵌圖
  （按頁、y 座標排序），跳過寬高都 < 40px 的小圖示；題目解析裡的圖
  不取（解析在正確解答行之後）。4 張圖且選項文字全空 → 圖選項
  （option_images，依 y 排序對 A/B/C/D）；其餘 → 題幹圖（images）。
- 答案、解析一律以 PDF 原文為準，不編造、不改寫。

用法（在 ~/workspace/tqp-exam/ 下）：
    python3 tools/build_tqp_bank.py
輸出：tqp-app/questions.json、tqp-app/images/*.png，終端印出驗收統計。
"""
import json
import re
import sys
from pathlib import Path

import fitz  # PyMuPDF
import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
# 本腳本放在 ~/workspace/tqp-exam/tools/ 時 ROOT 是 tqp-exam，輸出到 tqp-app/；
# 放在 tqp-app/tools/ 時 ROOT 就是 tqp-app，輸出到自身。
OUT_DIR = ROOT / "tqp-app" if (ROOT / "tqp-app").is_dir() else ROOT
IMG_DIR = OUT_DIR / "images"
PDF_DIR = Path.home() / "workspace" / "user" / "files"  # 6 份 PDF 所在位置，重跑前先放好 1-.pdf … 6-.pdf

CHAPTERS = {
    1: "一、資料結構",
    2: "二、程式語言與流程圖",
    3: "三、電腦系統",
    4: "四、資料科學",
    5: "五、專案管理與協作",
    6: "六、資訊倫理與著作權",
}
CJK = r"\u4e00-\u9fff"


def clean_text(t: str) -> str:
    """斷行接回一句：去換行，刪中文與中文之間的空格，壓掉多餘空白。"""
    t = (t or "").replace("\n", "").replace("\r", "")
    t = re.sub(rf"(?<=[{CJK}])\s+(?=[{CJK}])", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip()


def parse_options(body: str):
    """從題目本文切出題幹與 A-D 選項。回傳 (stem, {A:.., B:.., C:.., D:..} 或 None)。"""
    # 選項標記：單一字母 A-D，後面接空白或直接接內容；前面不是英數字母
    marks = [m for m in re.finditer(r"(?<![A-Za-z0-9])([A-D])(?=\s|$)", body)]
    # 只取第一次出現的 A、B、C、D 依序排列
    seq, seen = [], set()
    for m in marks:
        if m.group(1) not in seen:
            seq.append(m)
            seen.add(m.group(1))
        if seen == {"A", "B", "C", "D"}:
            break
    if [m.group(1) for m in seq] != ["A", "B", "C", "D"]:
        return None, None
    stem = clean_text(body[: seq[0].start()])
    opts = {}
    for i, m in enumerate(seq):
        end = seq[i + 1].start() if i + 1 < len(seq) else len(body)
        opts[m.group(1)] = clean_text(body[m.end(): end])
    return stem, opts


def parse_pdf(pdf_path: Path, ch_no: int):
    """回傳 [(qnum, tno, answer, stem, options, explain)]。"""
    with pdfplumber.open(pdf_path) as pdf:
        full = "\n".join((p.extract_text() or "") for p in pdf.pages)
    pat = re.compile(
        r"(\d+)\n(.*?)\n正確解答為：([A-D])\s*TNO：(I\d+)\n題目解析：(.*?)(?=\n\d+\n|\Z)",
        re.S,
    )
    out = []
    for m in pat.finditer(full):
        qnum, body, ans, tno, expl = int(m.group(1)), m.group(2), m.group(3), m.group(4), m.group(5)
        stem, opts = parse_options(body)
        if stem is None or opts is None:
            print(f"  !! {tno} 選項切分失敗，本文前 120 字：{clean_text(body)[:120]}", file=sys.stderr)
            stem, opts = clean_text(body), {"A": "", "B": "", "C": "", "D": ""}
        out.append((qnum, tno, ans, stem, opts, clean_text(expl)))
    return out


def question_spans(pdf_path: Path):
    """用 PyMuPDF 找每題「題號行 → 正確解答行」的位置區間。
    回傳 {tno: ((start_page, start_y), (end_page, end_y))}（頁碼 0-based）。"""
    doc = fitz.open(pdf_path)
    nums, anss = [], []  # (page, y, value)
    for pno, page in enumerate(doc):
        d = page.get_text("dict")
        for b in d["blocks"]:
            if b["type"] != 0:
                continue
            for line in b["lines"]:
                t = "".join(s["text"] for s in line["spans"]).strip()
                if re.fullmatch(r"\d{1,2}", t):
                    nums.append((pno, line["bbox"][1], int(t)))
                if "正確解答為" in t:
                    m = re.search(r"TNO：(I\d+)", t)
                    if m:
                        anss.append((pno, line["bbox"][1], m.group(1)))
    spans = {}
    for i, (tno, (ap, ay)) in enumerate([(a[2], (a[0], a[1])) for a in anss]):
        # 題號：取同一章內第 i 個題號（順序與答案一致）
        np_, ny = nums[i][0], nums[i][1]
        spans[tno] = ((np_, ny), (ap, ay))
    doc.close()
    return spans


def extract_images(pdf_path: Path, spans, qmeta):
    """抽圖。qmeta: {tno: (qnum, options)}。回傳 {tno: [圖片檔名...]} 與
    {tno: {A:檔名,...}}（圖選項），並把 PNG 寫進 IMG_DIR。"""
    doc = fitz.open(pdf_path)
    stem_imgs, opt_imgs = {}, {}
    for tno, ((sp, sy), (ep, ey)) in spans.items():
        _, opts = qmeta[tno]
        found = []  # (page, y, x, xref, w, h)
        for pno, page in enumerate(doc):
            for img in page.get_images(full=True):
                xref = img[0]
                rects = page.get_image_rects(xref)
                if not rects:
                    continue
                r = rects[0]
                pos = (pno, r[1])
                if (sp, sy) <= pos < (ep, ey):
                    pix = fitz.Pixmap(doc, xref)
                    w, h = pix.width, pix.height
                    if w < 40 and h < 40:  # 小圖示（例 15x15 里程碑符號）跳過
                        continue
                    found.append((pno, r[1], r[0], xref, w, h))
        # 同一 xref 在同一題重複出現只取一次；依頁、y、x 排序
        dedup, seen = [], set()
        for f in sorted(found):
            if f[3] in seen:
                continue
            seen.add(f[3])
            dedup.append(f)
        if not dedup:
            continue
        opts_empty = sum(1 for v in opts.values() if not v)
        if len(dedup) == 4 and opts_empty >= 3:
            # 圖選項：依 y 排序對 A/B/C/D
            d = {}
            for letter, (_, _, _, xref, _, _) in zip("ABCD", dedup):
                pix = fitz.Pixmap(doc, xref)
                if pix.n > 3:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                fn = f"{tno}-opt-{letter}.png"
                pix.save(IMG_DIR / fn)
                d[letter] = f"images/{fn}"
            opt_imgs[tno] = d
        else:
            lst = []
            for i, (_, _, _, xref, _, _) in enumerate(dedup, 1):
                pix = fitz.Pixmap(doc, xref)
                if pix.n > 3:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                fn = f"{tno}-{i}.png"
                pix.save(IMG_DIR / fn)
                lst.append(f"images/{fn}")
            stem_imgs[tno] = lst
    doc.close()
    return stem_imgs, opt_imgs


def main():
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    for old in IMG_DIR.glob("*.png"):
        old.unlink()
    bank = []
    all_stem_imgs, all_opt_imgs = {}, {}
    problems = []
    for ch_no in range(1, 7):
        pdf = PDF_DIR / f"{ch_no}-.pdf"
        qs = parse_pdf(pdf, ch_no)
        spans = question_spans(pdf)
        qmeta = {tno: (qnum, opts) for qnum, tno, _, _, opts, _ in qs}
        stem_imgs, opt_imgs = extract_images(pdf, spans, qmeta)
        all_stem_imgs.update(stem_imgs)
        all_opt_imgs.update(opt_imgs)
        print(f"第 {ch_no} 章 {CHAPTERS[ch_no]}：{len(qs)} 題，"
              f"題幹圖 {sum(len(v) for v in stem_imgs.values())} 張（{len(stem_imgs)} 題），"
              f"圖選項 {len(opt_imgs)} 題")
        for qnum, tno, ans, stem, opts, expl in qs:
            # I1010044 的 A 選項：文字層空白，圖是 log₂N（已看圖確認）
            if tno == "I1010044":
                opts["A"] = "log₂N"
            if not stem:
                problems.append(f"{tno} 題幹為空")
            if any(not v for v in opts.values()) and tno not in opt_imgs:
                problems.append(f"{tno} 選項有空白（非圖選項）：{opts}")
            if not expl:
                problems.append(f"{tno} 解析為空")
            if tno not in spans:
                problems.append(f"{tno} 找不到題號/答案位置，圖片未抽")
            # 圖選項：選項文字層是空的，放佔位文字，作答時以圖片為準
            if tno in opt_imgs:
                opts = {L: f"（圖片選項 {L}）" for L in "ABCD"}
            q = {
                "id": tno,
                "src": "TQP",
                "ref": f"TQP-{ch_no}-{qnum:02d}",
                "chapter": CHAPTERS[ch_no],
                "stem": stem,
                "parts": [{
                    "kind": "radio", "label": "", "options": dict(opts),
                    "answer": ans, "code": False, "horizontal": False,
                }],
                "explain": expl,
                "note": f"TNO：{tno}",
            }
            if tno in stem_imgs:
                q["images"] = stem_imgs[tno]
                q["note"] += f"；附圖 {len(stem_imgs[tno])} 張"
            if tno == "I1010044":
                q["note"] += "；A 選項原文為公式圖 log₂N"
            if tno in opt_imgs:
                q["option_images"] = opt_imgs[tno]
                q["note"] += "；選項為圖片"
            bank.append(q)
    # 1-44 的 A 選項已在迴圈內填為 log₂N（圖亦保留在 images 裡）
    bank.sort(key=lambda q: q["id"])
    with open(OUT_DIR / "questions.json", "w", encoding="utf-8") as f:
        json.dump(bank, f, ensure_ascii=False, indent=1)
    print(f"\n總計 {len(bank)} 題；題幹圖 {sum(len(v) for v in all_stem_imgs.values())} 張；"
          f"圖選項 {len(all_opt_imgs)} 題：{sorted(all_opt_imgs)}")
    from collections import Counter
    print("答案分布：", dict(sorted(Counter(q['parts'][0]['answer'] for q in bank).items())))
    print("分章：", dict(sorted(Counter(q['chapter'] for q in bank).items())))
    print("有題幹圖的題數：", len(all_stem_imgs), "；有圖選項的題數：", len(all_opt_imgs))
    if problems:
        print(f"\n待確認 {len(problems)} 項：")
        for p in problems:
            print(" -", p)
    else:
        print("\n無待確認項。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
