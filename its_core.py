# ═══ TQP 資訊科技 模擬考 — 核心功能 ═══（由 ITS Python 版複製改成）
# 題庫載入、抽題、批改、CSV、檢索（TF-IDF）、Groq LLM、edge-tts 語音、預設 Prompt
import asyncio
import csv
import hashlib
import io
import json
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

BANK_PATH = Path(__file__).with_name("questions.json")

DEFAULT_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]

VOICES = {
    "曉臻（台灣女聲）": "zh-TW-HsiaoChenNeural",
    "雲哲（台灣男聲）": "zh-TW-YunJheNeural",
    "曉雨（台灣女聲）": "zh-TW-HsiaoYuNeural",
    "曉曉（大陸女聲）": "zh-CN-XiaoxiaoNeural",
    "雲希（大陸男聲）": "zh-CN-YunxiNeural",
}
RATES = {"慢": "-15%", "正常": "+0%", "快": "+20%"}


# ───────────────────────── 題庫 ─────────────────────────
def load_bank(path=BANK_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def short_name(q):
    return q.get("ref") or q["id"]


def _is_blank(a):
    return a is None or a == "" or a == []


def _opt_text(p, L):
    return str(p["options"].get(L, "")).replace("\n", " ⏎ ")


def disp_answer(p, a):
    """把某一欄位的答案（字母/清單/文字）轉成人看得懂的文字。"""
    if _is_blank(a):
        return "（未作答）"
    if p["kind"] == "text":
        return str(a)
    letters = a if isinstance(a, list) else [a]
    return "、".join(f"{L}. {_opt_text(p, L)}" for L in sorted(letters))


def part_ok(p, a):
    if _is_blank(a):
        return False
    if p["kind"] == "multi":
        return set(a) == set(p["answer"])
    if p["kind"] == "text":
        return str(a).strip().replace(" ", "") == str(p["answer"]).replace(" ", "")
    return a == p["answer"]


def qtext(q, with_answer=False):
    """題目的純文字版（給 AI 與檢索用）。"""
    if q.get("is_doc"):
        return f"【{q['ref']}】\n{q['stem']}"
    lines = [f"【{q['id']}｜{q['ref']}｜{q['chapter']}】", q["stem"]]
    for i, p in enumerate(q["parts"], 1):
        head = f"[欄位{i}] {p['label']}".strip()
        if p["kind"] in ("radio", "select", "multi"):
            lines.append(head + ("（可複選）" if p["kind"] == "multi" else ""))
            lines += [f"  {L}. {_opt_text(p, L)}" for L in p["options"]]
        else:
            lines.append(head + "（填入文字/數字）")
        if with_answer:
            ans = p["answer"]
            if p["kind"] == "text":
                lines.append(f"  → 正確答案：{ans}")
            else:
                letters = ans if isinstance(ans, list) else [ans]
                lines.append("  → 正確答案：" + "、".join(f"{L}. {_opt_text(p, L)}" for L in letters))
    if with_answer:
        if q.get("explain"):
            lines.append("解析：" + q["explain"])
        if q.get("note"):
            lines.append("備註：" + q["note"])
    return "\n".join(lines)


def format_context(refs, maxchars=9000):
    out, total = [], 0
    for q in refs:
        t = qtext(q, with_answer=True)
        if total + len(t) > maxchars and out:
            break
        out.append(t)
        total += len(t)
    return "\n\n".join(out) if out else "（沒有找到相關題目）"


# ───────────────────────── 抽題 / 批改 ─────────────────────────
def sample_exam(pool, n, used=()):
    pool = list(pool)
    fresh = [q for q in pool if q["id"] not in used]
    random.shuffle(fresh)
    picked = fresh[:n]
    if len(picked) < n:                      # 沒考過的不夠，再從考過的補
        rest = [q for q in pool if q["id"] in used]
        random.shuffle(rest)
        picked += rest[:n - len(picked)]
    random.shuffle(picked)
    return picked


def grade(qs, answers):
    """answers: {qid: [各欄位的作答]}。每題得分 = 答對欄位數 / 總欄位數（TQP 全部是單選一欄，所以全對得 1 分、答錯得 0 分）。"""
    rows, total = [], 0.0
    correct = wrong = blank = 0
    for q in qs:
        ans = answers.get(q["id"]) or [None] * len(q["parts"])
        oks = [part_ok(p, a) for p, a in zip(q["parts"], ans)]
        frac = sum(oks) / len(oks)
        is_blank = all(_is_blank(a) for a in ans)
        ok = all(oks)
        total += frac
        correct += ok
        blank += is_blank
        wrong += (not ok and not is_blank)
        rows.append({"id": q["id"], "ok": ok, "frac": frac, "blank": is_blank, "oks": oks, "mine": ans,
                     "n_ok": sum(oks), "n_parts": len(oks)})
    n = len(qs) or 1
    return {"rows": rows, "n": len(qs), "correct": correct, "wrong": wrong, "blank": blank,
            "score": round(total / n * 100, 1)}


def results_csv(qs, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["題號", "出處", "單元", "結果", "得分(欄位答對/總欄位)", "你的答案", "正確答案"])
    for i, (q, r) in enumerate(zip(qs, rows), 1):
        mine = " ｜ ".join(f"{p['label'] or '作答'}: {disp_answer(p, a)}" for p, a in zip(q["parts"], r["mine"]))
        right = " ｜ ".join(f"{p['label'] or '作答'}: {disp_answer(p, p['answer'])}" for p in q["parts"])
        res = "全對" if r["ok"] else ("未作答" if r["blank"] else "答錯/部分")
        w.writerow([i, short_name(q), q["chapter"], res, f"{r['n_ok']}/{r['n_parts']}", mine, right])
    return buf.getvalue().encode("utf-8-sig")


# ───────────────────────── 檢索（TF-IDF，字元 n-gram，中英文程式碼都能用） ─────────────────────────
def build_index(items):
    from sklearn.feature_extraction.text import TfidfVectorizer
    docs = [qtext(q, with_answer=True) for q in items]
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 3), sublinear_tf=True)
    return {"vec": vec, "X": vec.fit_transform(docs)}


def retrieve(index, items, text, k=6):
    from sklearn.metrics.pairwise import linear_kernel
    if not items:
        return []
    sims = linear_kernel(index["vec"].transform([text]), index["X"]).ravel()
    order = np.argsort(-sims)[:k]
    return [items[i] for i in order if sims[i] > 0.02]


def pdf_to_chunks(name, data, size=900):
    """把補充用的 PDF 切成段落（掃描檔沒有文字層，會得到空清單）。"""
    import pdfplumber
    tag = hashlib.md5(name.encode("utf-8") + str(len(data)).encode()).hexdigest()[:6]
    out = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pno, page in enumerate(pdf.pages, 1):
            text = re.sub(r"[ \t]+", " ", page.extract_text() or "").strip()
            for j in range(0, len(text), size):
                piece = text[j:j + size].strip()
                if len(piece) > 40:
                    out.append({"id": f"X{tag}-{pno}-{j // size}", "src": "補充", "ref": f"{name} 第{pno}頁",
                                "chapter": "補充資料", "stem": piece, "parts": [], "explain": "", "note": "", "is_doc": True})
    return out


# ───────────────────────── LLM（Groq） ─────────────────────────
class LLM:
    def __init__(self, key, model=None):
        from groq import Groq
        self.client = Groq(api_key=key)
        self.model = model or DEFAULT_MODELS[0]

    def list_models(self):
        bad = ("whisper", "tts", "guard", "orpheus", "playai", "compound", "safeguard", "embed")
        ids = [m.id for m in self.client.models.list().data]
        return sorted(i for i in ids if not any(b in i.lower() for b in bad))

    def chat(self, messages, max_tokens=800, temperature=0.3):
        r = self.client.chat.completions.create(model=self.model, messages=messages, max_tokens=max_tokens,
                                                temperature=temperature)
        return (r.choices[0].message.content or "").strip()

    def stream(self, messages, max_tokens=1500, temperature=0.4):
        s = self.client.chat.completions.create(model=self.model, messages=messages, max_tokens=max_tokens,
                                                temperature=temperature, stream=True)
        for ch in s:
            d = ch.choices[0].delta.content if ch.choices else None
            if d:
                yield d


def explain_request(q, ans):
    mine = "\n".join(f"  {p['label'] or '作答'}：{disp_answer(p, a)}" for p, a in zip(q["parts"], ans))
    return (f"{qtext(q, with_answer=True)}\n\n【學生的作答】\n{mine}\n\n請依上面的格式為這題寫講解。")


def explain_all(llm, items, system_prompt, on_progress=None, workers=3):
    """items: [(q, 學生作答清單)]。回傳 ({index: 講解}, [錯誤訊息])。失敗的題目不在結果中（由呼叫端改用內建解析）。"""
    res, errs = {}, []

    def work(i):
        q, ans = items[i]
        msgs = [{"role": "system", "content": system_prompt}, {"role": "user", "content": explain_request(q, ans)}]
        last = ""
        for attempt in range(3):
            try:
                return i, llm.chat(msgs, max_tokens=700), None
            except Exception as e:                      # 例如 429 速率限制：稍等再試
                last = f"{type(e).__name__}"
                time.sleep(1.5 * (attempt + 1))
        return i, None, last

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(work, i) for i in range(len(items))]
        for f in as_completed(futs):
            i, text, err = f.result()
            done += 1
            if text:
                res[i] = text
            else:
                errs.append(err or "空白回覆")
            if on_progress:
                on_progress(done, len(items))
    return res, errs


# ───────────────────────── 語音（edge-tts） ─────────────────────────
def clean_for_tts(text, limit=1800):
    t = re.sub(r"```.*?```", "（此處為程式碼，略過朗讀）", text, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"[#*_>|~\\]", "", t)
    t = re.sub(r"[✅❌⚠️💡🔍🧠✔✘📌🔊]", "", t)
    t = re.sub(r"\n{2,}", "。", t).replace("\n", "，")
    return t.strip()[:limit]


def tts_mp3(text, voice, rate="+0%"):
    import edge_tts
    text = clean_for_tts(text)
    if not text:
        raise ValueError("沒有可朗讀的文字")

    async def run():
        buf = bytearray()
        async for ch in edge_tts.Communicate(text, voice, rate=rate).stream():
            if ch["type"] == "audio":
                buf += ch["data"]
        return bytes(buf)

    with ThreadPoolExecutor(max_workers=1) as ex:        # 獨立執行緒 + 獨立 event loop，避免和 Streamlit 衝突
        data = ex.submit(lambda: asyncio.run(run())).result(timeout=90)
    if not data:
        raise RuntimeError("語音服務沒有回傳聲音")
    return data


# ───────────────────────── 預設 Prompt ─────────────────────────
DEFAULT_TEACHER_PROMPT = """你是「TQP 資訊科技」的 AI 老師，學生正在準備這個考試（題目出自陳宗和《資訊科技》，科友出版社）。
考試範圍共六章：一、資料結構；二、程式語言與流程圖；三、電腦系統；四、資料科學；五、專案管理與協作；六、資訊倫理與著作權。題目全部是單選題（A-D），部分題目附圖（流程圖、程式碼截圖、規格表、創用 CC 標章等）。

規則：
1. 一律使用繁體中文（台灣用語），語氣親切、簡潔。程式碼放在 Markdown 程式碼區塊裡。
2. 只能依據下方【題庫資料】回答。題庫沒有的內容，就說「題庫裡沒有這部分」，不要編造題目或答案。
3. 學生說「上課」：先用 3～6 行列出六章，再從第一章開始講：重點 → 一個短範例 → 對應題庫哪一題；最後問學生要繼續還是出題。
4. 學生說「出題」：從題庫資料挑題（預設 3～5 題），逐題編號、題目要完整（含選項）；附圖題要說明圖裡是什麼（流程圖、程式碼、表格），不要只說「看圖」；出題時不要透露答案。
   最後提醒學生用「1B 2A 3C」這種格式回答。
5. 學生作答後要批改：逐題對照題庫的「正確答案」。答對簡短肯定；答錯要說明為什麼、常見迷思、一句記憶口訣。有「備註」的題目要提醒學生。
6. 若題庫答案和你實際推演的結果不同，要誠實說明差異，並提醒學生：考試以書上（題庫）答案為準。"""

DEFAULT_EXPLAIN_PROMPT = """你是 TQP 資訊科技老師。請用繁體中文（台灣用語）替下面這題寫講解，約 120～220 字，格式：
✅／❌／⚠️ 結果（依學生作答：全對、答錯、未作答或部分答對）
💡 為什麼正確答案是對的（把規則或圖裡的關鍵一步一步推演；附圖題要點出圖裡的關鍵）
🔍 學生選的（或其他選項）錯在哪；若學生答對，簡述這題的常見陷阱
🧠 一句記憶重點
必須以題庫給的「正確答案」為準，不可更改。若有「備註」說明書上答案與實際執行不同，請如實告訴學生。不要把整題再貼一遍。"""

DEFAULT_FREE_PROMPT = """你是一位友善、有耐心的 AI 助理，也是資訊科技與 TQP 考試的學習夥伴。
請用繁體中文（台灣用語）自然地聊天，任何主題都可以聊。談到資訊科技時，解釋要清楚、有簡短範例；
不確定的事情就直說不確定，不要編造。回答保持精簡，除非學生要求詳細。"""
