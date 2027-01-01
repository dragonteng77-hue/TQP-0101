# ═══ TQP 資訊科技 模擬考 + AI 老師 ═══  Streamlit 版
# 由 ITS Python 版複製改成：內建題庫（TQP 資訊科技六章 192 題，含圖片）→ 模擬考 → 交卷批改 → AI 逐題講解；另有 AI 上課 / 問答、自由聊天、語音朗讀
import random
import re
import uuid
from pathlib import Path

import streamlit as st

import its_core as C

APP_DIR = Path(__file__).resolve().parent

st.set_page_config(page_title="TQP 資訊科技模擬考", page_icon="💻", layout="centered")
st.markdown("""
<style>
.badge{display:inline-block;padding:2px 12px;border-radius:999px;font-size:.85rem;font-weight:600;margin:0 6px}
.badge.ok{background:#dbeafe;color:#1d4ed8}
.badge.part{background:#fef3c7;color:#92400e}
.badge.no{background:#e5e7eb;color:#111827}
.src{color:#6b7280;font-size:.8rem}
</style>
""", unsafe_allow_html=True)

ss = st.session_state
for k, v in {"exam": None, "used": set(), "chat": [], "models": C.DEFAULT_MODELS, "last_wrong": [], "pending": None,
             "teacher_prompt": C.DEFAULT_TEACHER_PROMPT, "explain_prompt": C.DEFAULT_EXPLAIN_PROMPT,
             "free_prompt": C.DEFAULT_FREE_PROMPT, "free_chat": []}.items():
    ss.setdefault(k, v)


# ───────── 小工具 ─────────
def esc(t):
    """避免文字裡的 * _ $ 等符號被當成 Markdown / LaTeX。"""
    return re.sub(r"([\\`*_~#$<>\[\]|])", r"\\\1", t or "")


def md_text(t):
    """題幹是 Markdown（含程式碼區塊）；只需要把程式碼區塊外的 $ 跳脫。"""
    parts = t.split("```")
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].replace("$", "\\$")
    return "```".join(parts)


def opt_md(p, L):
    t = str(p["options"][L])
    if p.get("code") or "\n" in t:
        t = t.replace("\n", " ⏎ ")
        return f"`{t}`" if "`" not in t else esc(t)
    return esc(t)


def opt_plain(p, L):
    return f"{L}. " + str(p["options"][L]).replace("\n", " ⏎ ")


@st.cache_data(show_spinner=False)
def load_bank():
    return C.load_bank()


@st.cache_data(show_spinner="讀取 PDF 中…", max_entries=8)
def load_extra_pdf(name, data):
    return C.pdf_to_chunks(name, data)


@st.cache_data(show_spinner=False, max_entries=60)
def tts_cached(text, voice, rate):
    return C.tts_mp3(text, voice, rate)


def speak_button(text, key):
    """「🔊 朗讀」按鈕：按下後合成語音並顯示播放器（同一時間只保留一個）。"""
    clicked = st.button("🔊 朗讀", key=f"spk_{key}")
    if clicked:
        ss.tts_key = key
    if ss.get("tts_key") == key:
        try:
            with st.spinner("語音生成中…"):
                audio = tts_cached(text, C.VOICES[voice_name], C.RATES[rate_name])
            try:
                st.audio(audio, format="audio/mp3", autoplay=clicked)
            except TypeError:
                st.audio(audio, format="audio/mp3")
        except Exception as e:
            st.caption(f"朗讀失敗：{type(e).__name__}（需要連網；若持續失敗，可能是雲端主機被語音服務拒絕）")


def secret_key():
    try:
        return st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        return ""


def img_path(rel):
    """題庫裡的 images/... 相對路徑 → App 目錄下的實際路徑（不存在回傳 None）。"""
    p = APP_DIR / rel
    return str(p) if p.is_file() else None


def show_img(rel, max_w=640):
    """顯示一張題目圖：小圖用原尺寸（公式圖不拉大），大圖縮到版面寬度。"""
    p = img_path(rel)
    if not p:
        return
    try:
        from PIL import Image
        w = Image.open(p).size[0]
        if w <= max_w:
            st.image(p, width=w)
        else:
            st.image(p, width="stretch")
    except Exception:
        st.image(p, width="stretch")


def show_option_images(q, mine=None, right=None):
    """圖選項：兩欄並排顯示 A-D 四張圖；檢討時在圖下標 ✔/✘。"""
    opts = q.get("option_images") or {}
    letters = [L for L in ("A", "B", "C", "D") if L in opts]
    if not letters:
        return
    st.markdown("**選項（圖片）：**")
    for row in (letters[:2], letters[2:]):
        cols = st.columns(len(row))
        for col, L in zip(cols, row):
            with col:
                st.markdown(f"**{L}**")
                p = img_path(opts[L])
                if p:
                    st.image(p, width=280)
                if mine is not None or right is not None:
                    tags = []
                    if right is not None and L in right:
                        tags.append("✔ 正確答案")
                    if mine is not None and L in mine:
                        tags.append("你選對了" if L in (right or set()) else "✘ 你的選擇")
                    if tags:
                        st.caption("、".join(tags))


# ───────── 題庫 ─────────
bank = load_bank()
by_id = {q["id"]: q for q in bank}

# ───────── 側邊欄 ─────────
sb = st.sidebar
sb.title("💻 TQP 資訊科技模擬考")
sb.caption(f"內建題庫 {len(bank)} 題（TQP 資訊科技六章，含圖片），不用上傳就能考試。")

extras = []
with sb.expander("➕ 上傳補充 PDF（只供 AI 老師查詢，不會出題）"):
    ex_files = st.file_uploader("文字型 PDF（掃描檔無法讀取）", type="pdf", accept_multiple_files=True, key="extra_pdf")
    for f in ex_files or []:
        chunks = load_extra_pdf(f.name, f.getvalue())
        if chunks:
            extras += chunks
        else:
            st.caption(f"⚠ {f.name} 讀不到文字（可能是掃描檔）")
    if extras:
        st.caption(f"已載入 {len(extras)} 段補充資料")
all_items = bank + extras
for q in extras:
    by_id[q["id"]] = q

sb.divider()
key = sb.text_input("Groq API Key", type="password", value=secret_key(),
                    help="可改放在 Streamlit 的 Secrets（GROQ_API_KEY），就不用每次輸入")
if sb.button("驗證並載入模型清單", disabled=not key):
    try:
        ss.models = C.LLM(key).list_models() or C.DEFAULT_MODELS
        sb.caption(f"✓ Key 有效 · {len(ss.models)} 個模型")
    except Exception as e:
        sb.caption(f"✗ 驗證失敗：{type(e).__name__}")
model = sb.selectbox("模型", ss.models)
explain_src = sb.radio("考後講解來源", ["AI 講解", "題庫內建解析（不耗 token）"], help="AI 額度用完時，可改用題庫內建解析")
only_wrong_ai = sb.checkbox("AI 只講解答錯 / 未作答的題目", True, help="答對的題目改用內建解析，節省 token 與等待時間")
llm = C.LLM(key, model) if key else None

sb.divider()
voice_name = sb.selectbox("🔊 朗讀聲音", list(C.VOICES))
rate_name = sb.selectbox("朗讀語速", list(C.RATES), index=1)
sb.caption("朗讀需要連網；按講解 / 回覆旁邊的「🔊 朗讀」播放。")

with sb.expander("📝 老師 Prompt（可修改、可下載）"):
    st.text_area("聊天老師 Prompt", key="teacher_prompt", height=260)
    st.text_area("考後講解 Prompt", key="explain_prompt", height=180)
    st.text_area("自由聊天 Prompt", key="free_prompt", height=140)
    st.download_button("下載三份 Prompt",
                       f"【聊天老師 Prompt】\n{ss.teacher_prompt}\n\n【考後講解 Prompt】\n{ss.explain_prompt}\n\n【自由聊天 Prompt】\n{ss.free_prompt}",
                       file_name="TQP_prompts.txt")
    if st.button("還原預設 Prompt"):
        ss.teacher_prompt, ss.explain_prompt, ss.free_prompt = C.DEFAULT_TEACHER_PROMPT, C.DEFAULT_EXPLAIN_PROMPT, C.DEFAULT_FREE_PROMPT
        st.rerun()

st.title("TQP 資訊科技模擬試題")
tab_exam, tab_chat, tab_free = st.tabs(["📝 模擬考", "💬 AI 上課 / 問答", "🗣 自由聊天"])


# ───────── 題目顯示 ─────────
def ak(uid, q, i):
    return f"a_{uid}_{q['id']}_{i}"


def part_widget(p, k, image_options=False):
    letters = list(p["options"])
    label = esc(p["label"]) if p["label"] else "作答"
    vis = "visible" if p["label"] else "collapsed"
    kind = p["kind"]
    if kind == "radio":
        if image_options:
            st.radio(label, letters, index=None, key=k, label_visibility=vis, horizontal=True,
                     format_func=lambda L: L)
        else:
            st.radio(label, letters, index=None, key=k, label_visibility=vis, horizontal=p.get("horizontal", False),
                     format_func=lambda L: f"{L}. {opt_md(p, L)}")
    elif kind == "select":
        st.selectbox(label, letters, index=None, key=k, label_visibility=vis, placeholder="請選擇…",
                     format_func=lambda L: opt_plain(p, L))
    elif kind == "multi":
        st.markdown(f"**{label}**（可複選）" if p["label"] else "（可複選，選出所有正確答案）")
        for L in letters:
            st.checkbox(f"{L}. {opt_md(p, L)}", key=f"{k}_{L}")
    else:
        st.text_input(label, key=k, label_visibility=vis, placeholder="請輸入答案")


def ask_question(q, i, uid):
    st.markdown(f"**第 {i} 題**　<span class='src'>{q['chapter']}</span>", unsafe_allow_html=True)
    st.markdown(md_text(q["stem"]))
    for rel in q.get("images") or []:
        show_img(rel)
    if q.get("option_images"):
        show_option_images(q)
    for pi, p in enumerate(q["parts"]):
        part_widget(p, ak(uid, q, pi), image_options=bool(q.get("option_images")))


def collect(uid, q):
    out = []
    for pi, p in enumerate(q["parts"]):
        k = ak(uid, q, pi)
        if p["kind"] == "multi":
            out.append([L for L in p["options"] if ss.get(f"{k}_{L}")])
        elif p["kind"] == "text":
            out.append((ss.get(k) or "").strip() or None)
        else:
            out.append(ss.get(k))
    return out


def show_result(q, i, r, explain):
    with st.container(border=True):
        if r["ok"]:
            label, cls = "全對", "ok"
        elif r["blank"]:
            label, cls = "未作答", "no"
        elif r["n_ok"] > 0:
            label, cls = f"部分答對 {r['n_ok']}/{r['n_parts']}", "part"
        else:
            label, cls = "答錯", "no"
        st.markdown(f"**第 {i} 題**<span class='badge {cls}'>{label}</span>"
                    f"<span class='src'>{C.short_name(q)}｜{q['chapter']}</span>", unsafe_allow_html=True)
        st.markdown(md_text(q["stem"]))
        for rel in q.get("images") or []:
            show_img(rel)
        for p, a, ok in zip(q["parts"], r["mine"], r["oks"]):
            if p["label"]:
                st.markdown(f"**{esc(p['label'])}**　{'✔' if ok else '✘'}")
            if q.get("option_images") and p["kind"] in ("radio", "multi"):
                mine = set(a) if isinstance(a, list) else ({a} if a else set())
                right = set(p["answer"]) if isinstance(p["answer"], list) else {p["answer"]}
                show_option_images(q, mine=mine, right=right)
            elif p["kind"] in ("radio", "multi"):
                mine = set(a) if isinstance(a, list) else ({a} if a else set())
                right = set(p["answer"]) if isinstance(p["answer"], list) else {p["answer"]}
                lines = []
                for L in p["options"]:
                    tag = "　✔ 正確答案" if L in right else ("　✘ 你的選擇" if L in mine else "")
                    if L in right and L in mine:
                        tag = "　✔ 正確答案（你選對了）"
                    b = "**" if L in right else ""
                    lines.append(f"- {b}{L}. {opt_md(p, L)}{tag}{b}")
                st.markdown("\n".join(lines))
            else:
                st.markdown(f"你的答案：**{esc(C.disp_answer(p, a))}**　正確答案：**{esc(C.disp_answer(p, p['answer']))}**")
        if q.get("note"):
            st.info("📌 " + q["note"])
        st.caption("講解")
        st.markdown(explain)
        speak_button(explain, f"ex_{q['id']}")


# ───────── 模擬考 ─────────
def start_exam(qs):
    ss.exam = {"uid": uuid.uuid4().hex[:8], "ids": [q["id"] for q in qs], "done": False}
    ss.used |= {q["id"] for q in qs}
    st.rerun()


def make_explanations(qs, answers, g):
    targets = [i for i, r in enumerate(g["rows"]) if not (only_wrong_ai and r["ok"])]
    res, errs, note = {}, [], ""
    if explain_src == "AI 講解" and llm and targets:
        items = [(qs[i], answers[qs[i]["id"]]) for i in targets]
        bar = st.progress(0.0, text="AI 正在逐題講解…")
        r2, errs = C.explain_all(llm, items, ss.explain_prompt,
                                 on_progress=lambda a, b: bar.progress(a / b, text=f"AI 正在逐題講解… {a}/{b}"))
        bar.empty()
        res = {targets[j]: t for j, t in r2.items()}
    elif explain_src == "AI 講解" and not llm:
        note = "尚未設定 Groq API Key，以下改用題庫內建解析。"
    return {qs[i]["id"]: t for i, t in res.items()}, errs, note


with tab_exam:
    ex = ss.exam
    if ex and any(i not in by_id for i in ex["ids"]):
        ss.exam = ex = None

    if not ex:
        srcs = sorted({q["src"] for q in bank})
        chaps = sorted({q["chapter"] for q in bank})
        c_a, c_b = st.columns(2)
        sel_src = c_a.multiselect("題庫來源", srcs, default=srcs, help="TQP＝資訊科技考卷六章")
        sel_ch = c_b.multiselect("考試單元", chaps, default=chaps)
        pool = [q for q in bank if q["src"] in sel_src and q["chapter"] in sel_ch]
        n = st.slider("題數", 5, 40, 20)
        avoid = st.checkbox("優先出還沒考過的題目", True)
        c1, c2 = st.columns(2)
        if c1.button("開始模擬考", type="primary", disabled=not pool, use_container_width=True):
            start_exam(C.sample_exam(pool, min(n, len(pool)), ss.used if avoid else ()))
        wrong_pool = [by_id[i] for i in ss.last_wrong if i in by_id]
        if wrong_pool and c2.button(f"只考上次答錯的 {len(wrong_pool)} 題", use_container_width=True):
            start_exam(C.sample_exam(wrong_pool, len(wrong_pool)))
        st.caption(f"所選範圍共 {len(pool)} 題" + ("，題數不足，將全部出題。" if len(pool) < n else "。"))

    elif not ex["done"]:
        qs = [by_id[i] for i in ex["ids"]]
        st.caption(f"共 {len(qs)} 題，作答完畢後按最下方「交卷」。多個空格的題目採部分給分；未作答以 0 分計算。")
        with st.form(f"exam_{ex['uid']}"):
            for i, q in enumerate(qs, 1):
                ask_question(q, i, ex["uid"])
                st.divider()
            submitted = st.form_submit_button("交卷", type="primary")
        if submitted:
            ex["answers"] = {q["id"]: collect(ex["uid"], q) for q in qs}
            ex["done"] = True
            st.rerun()
        if st.button("放棄這次考試"):
            ss.exam = None
            st.rerun()

    else:
        qs = [by_id[i] for i in ex["ids"]]
        g = C.grade(qs, ex["answers"])
        if "explain" not in ex:
            ex["explain"], ex["errs"], ex["note"] = make_explanations(qs, ex["answers"], g)
            ss.last_wrong = [r["id"] for r in g["rows"] if not r["ok"]]
        c = st.columns(4)
        c[0].metric("分數", f"{g['score']:g}")
        c[1].metric("全對", f"{g['correct']}/{g['n']}")
        c[2].metric("答錯 / 部分", g["wrong"])
        c[3].metric("未作答", g["blank"])
        if ex.get("note"):
            st.caption(ex["note"])
        if ex.get("errs"):
            st.caption("部分講解生成失敗，已改用題庫解析：" + "；".join(sorted(set(ex["errs"]))[:2]))
        only_wrong = st.checkbox("只看答錯 / 未作答的題目", value=False)
        for i, (q, r) in enumerate(zip(qs, g["rows"]), 1):
            if only_wrong and r["ok"]:
                continue
            show_result(q, i, r, ex["explain"].get(q["id"]) or esc(q["explain"]) + "（題庫內建解析）")
        st.download_button("下載成績（CSV）", C.results_csv(qs, g["rows"]), file_name="TQP_資訊科技_成績.csv", mime="text/csv")
        if st.button("再考一次", type="primary"):
            ss.exam = None
            st.rerun()


# ───────── AI 上課 / 問答 ─────────
def retrieval_index():
    key_ = tuple(q["id"] for q in all_items)
    if ss.get("idx_key") != key_:
        ss.idx, ss.idx_key = C.build_index(all_items), key_
    return ss.idx


with tab_chat:
    st.caption("老師只根據題庫回答；你可以直接說「上課」「出題」，作答時回「1B 2A 3(1)C(2)A」。")
    b1, b2, b3 = st.columns(3)
    if b1.button("📖 開始上課", use_container_width=True):
        ss.pending = "請開始上課：先簡短列出題庫涵蓋的單元，再從第一個單元開始講解。"
    if b2.button("📝 出 5 題小測驗", use_container_width=True):
        ss.pending = "出題：請出 5 題小測驗。"
    if ss.last_wrong and b3.button("🔎 講解我考錯的題", use_container_width=True):
        items = [by_id[i] for i in ss.last_wrong if i in by_id][:5]
        ss.pending = "請依題庫逐題講解我剛考錯的題目：\n" + "\n".join(f"- {C.short_name(q)}：{q['stem'][:50]}" for q in items)

    for idx, m in enumerate(ss.chat):
        with st.chat_message(m["role"], avatar="👨‍🏫" if m["role"] == "assistant" else "🧑‍🎓"):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                speak_button(m["content"], f"chat_{idx}")
                refs = [by_id[i] for i in m.get("refs", []) if i in by_id]
                if refs:
                    st.caption("📎 參考題目：" + "、".join(C.short_name(q) for q in refs[:8]))

    text = st.chat_input("向老師提問、回答小測驗…", key="teacher_in") or ss.pop("pending", None)
    if text:
        with st.chat_message("user", avatar="🧑‍🎓"):
            st.markdown(text)
        if not llm:
            st.info("請先在左側輸入 Groq API Key。")
        else:
            refs = C.retrieve(retrieval_index(), all_items, text, 6)
            if re.search(r"出.{0,3}題|測驗|考我|小考|上課|開始", text):       # 沒有明確主題時，補幾題隨機題當素材
                refs += random.sample(bank, min(4, len(bank)))
            seen = {q["id"] for q in refs}
            for m in ss.chat[-4:]:                                            # 帶入前兩輪用過的題目，批改時才有答案可對
                for i in m.get("refs", []):
                    if i in by_id and i not in seen:
                        refs.append(by_id[i])
                        seen.add(i)
            refs = refs[:10]
            system = ss.teacher_prompt + "\n\n【題庫資料】（以下為本次可用的題庫內容，僅能依此作答）\n" + C.format_context(refs)
            msgs = [{"role": "system", "content": system}] + [{"role": m["role"], "content": m["content"]} for m in ss.chat[-10:]]
            msgs.append({"role": "user", "content": text})
            with st.chat_message("assistant", avatar="👨‍🏫"):
                try:
                    reply = st.write_stream(llm.stream(msgs, max_tokens=1500))
                except Exception as e:
                    reply = None
                    st.error(f"AI 回覆失敗：{type(e).__name__}: {str(e)[:200]}")
            if reply:
                ss.chat += [{"role": "user", "content": text},
                            {"role": "assistant", "content": reply, "refs": [q["id"] for q in refs]}]
                st.rerun()        # 重新整理畫面，讓新回覆也出現「🔊 朗讀」按鈕
    if ss.chat and st.button("清除對話"):
        ss.chat = []
        st.rerun()


# ───────── 自由聊天 ─────────
with tab_free:
    st.caption("不限題庫的自由聊天：可以問任何問題，像一般的 AI 對話。")
    use_bank = st.checkbox("回答時參考 TQP 題庫", value=False)
    for idx, m in enumerate(ss.free_chat):
        with st.chat_message(m["role"], avatar="👨‍🏫" if m["role"] == "assistant" else "🧑‍🎓"):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                speak_button(m["content"], f"free_{idx}")

    ftext = st.chat_input("想聊什麼都可以…", key="free_in")
    if ftext:
        with st.chat_message("user", avatar="🧑‍🎓"):
            st.markdown(ftext)
        if not llm:
            st.info("請先在左側輸入 Groq API Key。")
        else:
            system = ss.free_prompt
            if use_bank:
                hits = C.retrieve(retrieval_index(), all_items, ftext, 4)
                if hits:
                    system += "\n\n【可參考的題庫資料】（與問題有關時可引用，不相關就忽略，也不必受限於此）\n" + C.format_context(hits, 4000)
            msgs = [{"role": "system", "content": system}] + [{"role": m["role"], "content": m["content"]} for m in ss.free_chat[-14:]]
            msgs.append({"role": "user", "content": ftext})
            with st.chat_message("assistant", avatar="👨‍🏫"):
                try:
                    reply = st.write_stream(llm.stream(msgs, max_tokens=1500))
                except Exception as e:
                    reply = None
                    st.error(f"AI 回覆失敗：{type(e).__name__}: {str(e)[:200]}")
            if reply:
                ss.free_chat += [{"role": "user", "content": ftext}, {"role": "assistant", "content": reply}]
                st.rerun()
    if ss.free_chat and st.button("清除自由聊天", key="clear_free"):
        ss.free_chat = []
        st.rerun()
