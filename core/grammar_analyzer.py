from __future__ import annotations

import io
import os
import re
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import httpx

from core.config import BUNDLE_DIR, DATA_DIR, EXE_DIR

BUNDLED_NLTK_DIR = BUNDLE_DIR / "nltk_data"
MAC_RESOURCES_NLTK_DIR = EXE_DIR.parent / "Resources" / "nltk_data"
NLTK_DATA_DIR = DATA_DIR / "nltk_data"
_CANDIDATE_NLTK_DIRS = [NLTK_DATA_DIR, BUNDLED_NLTK_DIR, MAC_RESOURCES_NLTK_DIR]
TAGGER_REL_PATH = Path("taggers") / "averaged_perceptron_tagger_eng"
TAGGER_ZIP_URL = (
    "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/"
    "taggers/averaged_perceptron_tagger_eng.zip"
)

ROLE_COLORS: Dict[str, Dict[str, str]] = {
    "S": {"zh": "主语", "badge": "主", "text": "#1D4ED8", "badge_bg": "#DBEAFE", "badge_fg": "#1E40AF"},
    "V": {"zh": "谓语", "badge": "谓", "text": "#BE123C", "badge_bg": "#FFE4E6", "badge_fg": "#9F1239"},
    "O": {"zh": "宾语", "badge": "宾", "text": "#047857", "badge_bg": "#D1FAE5", "badge_fg": "#065F46"},
    "C": {"zh": "补语", "badge": "补", "text": "#0E7490", "badge_bg": "#CFFAFE", "badge_fg": "#155E75"},
    "Attr": {"zh": "定语", "badge": "定", "text": "#B45309", "badge_bg": "#FEF3C7", "badge_fg": "#92400E"},
    "Adv": {"zh": "状语", "badge": "状", "text": "#6D28D9", "badge_bg": "#EDE9FE", "badge_fg": "#5B21B6"},
    "Conj": {"zh": "连词", "badge": "连", "text": "#64748B", "badge_bg": "#F1F5F9", "badge_fg": "#475569"},
    "Other": {"zh": "其他", "badge": "词", "text": "#0F172A", "badge_bg": "#F1F5F9", "badge_fg": "#334155"},
}

CLAUSE_STYLE = {"badge_bg": "#E0E7FF", "badge_fg": "#3730A3", "underline": "#6366F1"}
PHRASE_STYLE = {"badge_bg": "#FFEDD5", "badge_fg": "#9A3412", "underline": "#EA580C"}

# Curated multi-word phrases & idioms (lowercase tuple -> Chinese gloss)
_CURATED_PHRASES: Dict[Tuple[str, ...], str] = {
    ("in", "real", "time"): "实时",
    ("walk", "to", "work"): "走路上班",
    ("go", "to", "work"): "去上班",
    ("do", "so"): "这样做",
    ("to", "the", "top"): "到顶部",
    ("at", "the", "top"): "在顶部",
    ("on", "the", "side"): "在侧边",
    ("to", "the", "side"): "向侧边",
    ("at", "the", "same", "time"): "同时",
    ("in", "the", "meantime"): "与此同时",
    ("on", "the", "other", "hand"): "另一方面",
    ("in", "fact"): "事实上",
    ("in", "addition"): "此外",
    ("as", "soon", "as"): "一……就",
    ("as", "long", "as"): "只要",
    ("as", "well", "as"): "以及",
    ("in", "order", "to"): "为了",
    ("so", "that"): "以便",
    ("so", "far"): "目前为止",
    ("right", "now"): "现在 / 立刻",
    ("by", "default"): "默认情况下",
    ("for", "example"): "例如",
    ("for", "instance"): "例如",
    ("such", "as"): "例如",
    ("at", "least"): "至少",
    ("at", "most"): "至多",
    ("more", "than"): "超过 / 多于",
    ("less", "than"): "少于",
    ("instead", "of"): "而不是",
    ("because", "of"): "因为 / 由于",
    ("due", "to"): "由于",
    ("according", "to"): "根据",
    ("thanks", "to"): "多亏了",
    ("in", "front", "of"): "在……前面",
    ("in", "charge", "of"): "负责",
    ("in", "terms", "of"): "就……而言",
    ("make", "sure"): "确保",
    ("figure", "out"): "弄清楚",
    ("find", "out"): "查明",
    ("point", "out"): "指出",
    ("work", "out"): "解决 / 制定出",
    ("carry", "out"): "执行 / 实施",
    ("set", "up"): "设置 / 建立",
    ("pick", "up"): "拿起 / 学会",
    ("turn", "on"): "打开",
    ("turn", "off"): "关闭",
    ("log", "in"): "登录",
    ("sign", "in"): "登录",
    ("sign", "up"): "注册",
    ("give", "up"): "放弃",
    ("keep", "up"): "跟上 / 保持",
    ("put", "off"): "推迟",
    ("take", "off"): "起飞 / 脱下",
    ("take", "over"): "接管",
    ("take", "care", "of"): "照顾 / 处理",
    ("look", "forward", "to"): "期待",
    ("pay", "attention", "to"): "注意",
    ("get", "used", "to"): "习惯于",
    ("used", "to"): "过去常常",
    ("a", "lot", "of"): "许多",
    ("lots", "of"): "许多",
    ("kind", "of"): "有点 / 种类",
    ("sort", "of"): "有点",
    ("no", "longer"): "不再",
    ("each", "other"): "彼此",
    ("one", "another"): "互相",
    ("all", "the", "time"): "一直",
    ("on", "time"): "按时",
    ("in", "time"): "及时",
    ("by", "the", "way"): "顺便说一句",
    ("at", "first"): "起初",
    ("at", "last"): "终于",
    ("from", "home"): "居家 / 在家",
    ("work", "from", "home"): "居家办公",
    ("working", "from", "home"): "居家办公",
    ("depends", "on"): "取决于",
    ("depend", "on"): "取决于",
    ("focus", "on"): "专注于",
    ("based", "on"): "基于",
    ("wait", "for"): "等待",
    ("look", "for"): "寻找",
    ("ask", "for"): "请求",
    ("deal", "with"): "处理 / 应对",
    ("agree", "with"): "同意",
    ("compare", "with"): "与……相比",
    ("compared", "to"): "与……相比",
    ("translate", "into"): "翻译成",
    ("turn", "into"): "变成",
    ("click", "on"): "点击",
    ("move", "to"): "移动到",
    ("moved", "to"): "移动到",
    ("pin", "to", "the", "top"): "置顶",
    ("pinned", "to", "the", "top"): "被置顶",
}

_PHRASAL_PARTICLES = {"up", "out", "off", "on", "in", "down", "away", "back", "over"}

_SUBORDINATORS: Dict[str, str] = {
    "once": "时间/条件",
    "if": "条件",
    "unless": "条件",
    "when": "时间",
    "while": "时间/对比",
    "before": "时间",
    "after": "时间",
    "until": "时间",
    "till": "时间",
    "since": "时间/原因",
    "because": "原因",
    "although": "让步",
    "though": "让步",
    "whereas": "对比",
    "whenever": "时间",
    "wherever": "地点",
}

_REL_MARKERS = {"that", "which", "who", "whom", "whose"}
_NOUN_CLAUSE_VERBS = {
    "know", "knows", "knew", "think", "thinks", "thought", "say", "says", "said",
    "believe", "believes", "believed", "see", "sees", "saw", "show", "shows", "showed",
    "wonder", "wonders", "ask", "asks", "asked", "tell", "tells", "told",
    "realize", "realizes", "realized", "ensure", "ensures", "check", "checks",
    "confirm", "confirms", "hope", "hopes", "hoped", "mean", "means", "meant",
    "notice", "notices", "noticed", "find", "finds", "found", "explain", "explains",
    "suggest", "suggests", "feel", "feels", "felt", "remember", "forgot", "forget",
}

_LINKING_VERBS = {
    "be", "am", "is", "are", "was", "were", "been", "being",
    "seem", "seems", "seemed", "become", "becomes", "became",
    "feel", "feels", "felt", "look", "looks", "looked",
    "sound", "sounds", "sounded", "remain", "remains", "remained",
    "stay", "stays", "stayed", "appear", "appears", "appeared",
    "prove", "proves", "proved", "grow", "grows", "grew",
}

_INTRANSITIVE_VERBS = {
    "walk", "walks", "walked", "go", "goes", "went", "gone",
    "come", "comes", "came", "work", "works", "worked",
    "live", "lives", "lived", "happen", "happens", "happened",
    "wait", "waits", "waited", "arrive", "arrives", "arrived",
    "stay", "stays", "stayed", "exist", "exists", "sleep", "slept",
    "sit", "sat", "stand", "stood", "fall", "fell", "fallen",
    "retract", "retracts", "retracted",
}

_OBJ_COMP_VERBS = {
    "make", "makes", "made", "keep", "keeps", "kept",
    "find", "finds", "found", "leave", "leaves", "left",
    "consider", "considers", "considered", "call", "calls", "called",
    "let", "lets", "help", "helps", "helped",
    "allow", "allows", "allowed", "ask", "asks", "asked",
    "tell", "tells", "told", "enable", "enables", "enabled",
    "force", "forces", "forced", "get", "gets", "got",
}

_ATTR_PREPS = {"of", "for", "about"}
_AUX_WORDS = {
    "am", "is", "are", "was", "were", "be", "been", "being",
    "do", "does", "did", "have", "has", "had",
    "can", "could", "will", "would", "shall", "should", "may", "might", "must",
}
_NEG_WORDS = {"not", "n't", "never"}
_DET_WORDS = {
    "a", "an", "the", "this", "that", "these", "those", "my", "your", "his", "her",
    "its", "our", "their", "some", "any", "no", "every", "each", "many", "much",
    "few", "several", "most", "all", "both", "such",
}
_PRON_SUBJ = {"i", "you", "he", "she", "it", "we", "they", "who", "everyone", "someone", "anyone", "nobody", "everything", "something", "nothing", "this", "that", "these", "those"}
_PRON_OBJ = {"me", "him", "her", "us", "them", "it", "you", "whom", "myself", "yourself", "himself", "herself", "itself", "ourselves", "themselves"}

# Fallback lexicon for when NLTK PerceptronTagger is downloading
_FALLBACK_POS: Dict[str, str] = {
    **{w: "DT" for w in _DET_WORDS},
    **{w: "PRP" for w in (_PRON_SUBJ | _PRON_OBJ)},
    **{w: "MD" for w in ("can", "could", "will", "would", "shall", "should", "may", "might", "must")},
    **{w: "CC" for w in ("and", "but", "or", "nor", "yet")},
    **{w: "IN" for w in ("in", "on", "at", "by", "with", "from", "into", "of", "for", "about", "as", "until", "once", "if", "because", "although", "though", "while", "since", "unless", "whereas")},
    "to": "TO",
    "how": "WRB",
    "when": "WRB",
    "where": "WRB",
    "why": "WRB",
    "so": "RB",
    "only": "RB",
    "not": "RB",
    "never": "RB",
    "then": "RB",
    "quickly": "RB",
    "automatically": "RB",
    "create": "VB",
    "walk": "VBP",
    "do": "VBP",
    "is": "VBZ",
    "be": "VB",
    "retract": "VB",
    "retracted": "VBN",
    "pinned": "VBN",
    "moved": "VBN",
    "inputs": "VBZ",
    "translates": "VBZ",
    "makes": "VBZ",
    "made": "VBD",
    "working": "VBG",
}

_TAGGER_LOCK = threading.Lock()
_TAGGER_INSTANCE = None
_TAGGER_DOWNLOAD_STARTED = False


@dataclass
class WordToken:
    index: int
    surface: str
    lead_punct: str
    clean_word: str
    trail_punct: str
    pos: str = "NN"
    role: str = "Other"
    role_zh: str = ""
    clause_type: str = ""
    clause_id: int = 0
    in_phrase: bool = False
    phrase_text: str = ""
    phrase_zh: str = ""


@dataclass
class GrammarChunk:
    role: str
    badge_zh: str
    text: str


@dataclass
class ClauseInfo:
    clause_type: str
    text: str
    note_zh: str = ""


@dataclass
class PhraseInfo:
    text: str
    zh: str


@dataclass
class GrammarAnalysis:
    sentence: str
    tokens: List[WordToken] = field(default_factory=list)
    chunks: List[GrammarChunk] = field(default_factory=list)
    clauses: List[ClauseInfo] = field(default_factory=list)
    phrases: List[PhraseInfo] = field(default_factory=list)


def _has_tagger() -> bool:
    return any((d / TAGGER_REL_PATH).exists() for d in _CANDIDATE_NLTK_DIRS)


def _ensure_tagger_downloaded_sync() -> bool:
    if _has_tagger():
        return True
    target = NLTK_DATA_DIR / TAGGER_REL_PATH
    try:
        NLTK_DATA_DIR.mkdir(parents=True, exist_ok=True)
        taggers_dir = NLTK_DATA_DIR / "taggers"
        taggers_dir.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=10.0, follow_redirects=True, trust_env=True) as client:
            r = client.get(TAGGER_ZIP_URL)
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                zf.extractall(taggers_dir)
        return _has_tagger()
    except Exception:
        return False


def ensure_tagger_async() -> None:
    """Ensure NLTK English perceptron tagger is present in background thread."""
    global _TAGGER_DOWNLOAD_STARTED
    if _has_tagger() or _TAGGER_DOWNLOAD_STARTED:
        return
    _TAGGER_DOWNLOAD_STARTED = True

    def _worker() -> None:
        if _ensure_tagger_downloaded_sync():
            _get_tagger()

    threading.Thread(target=_worker, name="T2E-NLTKTagger", daemon=True).start()


def _get_tagger():
    global _TAGGER_INSTANCE
    if _TAGGER_INSTANCE is not None:
        return _TAGGER_INSTANCE
    with _TAGGER_LOCK:
        if _TAGGER_INSTANCE is not None:
            return _TAGGER_INSTANCE
        if not _has_tagger():
            return None
        try:
            import nltk.data
            from nltk.tag.perceptron import PerceptronTagger

            for np_dir in reversed(_CANDIDATE_NLTK_DIRS):
                np_str = str(np_dir)
                if np_dir.exists() and np_str not in nltk.data.path:
                    nltk.data.path.insert(0, np_str)

            _TAGGER_INSTANCE = PerceptronTagger(lang="eng")
            return _TAGGER_INSTANCE
        except Exception:
            return None


def _pos_tag_tokens(words: List[str]) -> List[str]:
    tagger = _get_tagger()
    if tagger is not None:
        try:
            tagged = tagger.tag(words)
            tags = [t for _, t in tagged]
            # Fix common percentage/quantifier quirk
            for i, w in enumerate(words):
                if w.endswith("%"):
                    tags[i] = "CD"
            return tags
        except Exception:
            pass

    # Deterministic fallback POS tagger
    out: List[str] = []
    for i, w in enumerate(words):
        wl = w.lower()
        if w.endswith("%") or re.fullmatch(r"\d+(?:\.\d+)?%?", w):
            out.append("CD")
        elif wl in _FALLBACK_POS:
            out.append(_FALLBACK_POS[wl])
        elif wl.endswith("ly"):
            out.append("RB")
        elif wl.endswith("ing"):
            out.append("VBG")
        elif wl.endswith("ed"):
            out.append("VBD")
        elif wl.endswith(("ful", "ous", "ive", "able", "ible", "ent", "ant", "less")):
            out.append("JJ")
        elif w[0:1].isupper() and i > 0:
            out.append("NNP")
        elif wl.endswith("s") and len(wl) > 3 and not wl.endswith("ss"):
            out.append("NNS")
        else:
            out.append("NN")
    return out


def _split_surface_tokens(sentence: str) -> List[WordToken]:
    raw_parts = [p for p in sentence.strip().split() if p]
    tokens: List[WordToken] = []
    for idx, surf in enumerate(raw_parts):
        m = re.match(r"^([^A-Za-z0-9%'-]*)([A-Za-z0-9%'-]+)([^A-Za-z0-9%'-]*)$", surf)
        if m:
            lead, clean, trail = m.groups()
        else:
            lead, clean, trail = "", surf, ""
        tokens.append(
            WordToken(
                index=idx,
                surface=surf,
                lead_punct=lead,
                clean_word=clean,
                trail_punct=trail,
            )
        )
    return tokens


def _match_phrases(tokens: List[WordToken]) -> List[PhraseInfo]:
    phrases: List[PhraseInfo] = []
    seen_texts = set()
    n = len(tokens)
    lows = [t.clean_word.lower() for t in tokens]

    i = 0
    while i < n:
        matched_len = 0
        matched_zh = ""
        for length in (4, 3, 2):
            if i + length <= n:
                # Don't cross hard sentence punctuation
                if any(tokens[k].trail_punct in (".", ",", ";", "?", "!") for k in range(i, i + length - 1)):
                    continue
                tup = tuple(lows[i : i + length])
                if tup in _CURATED_PHRASES:
                    matched_len = length
                    matched_zh = _CURATED_PHRASES[tup]
                    break
        if matched_len > 0:
            txt = " ".join(tokens[k].clean_word for k in range(i, i + matched_len))
            for k in range(i, i + matched_len):
                tokens[k].in_phrase = True
                tokens[k].phrase_text = txt
                tokens[k].phrase_zh = matched_zh
            if txt.lower() not in seen_texts:
                seen_texts.add(txt.lower())
                phrases.append(PhraseInfo(text=txt, zh=matched_zh))
            i += matched_len
            continue

        # Dynamic Verb + Particle / Verb + to/into collocation check
        if (
            i + 1 < n
            and tokens[i].pos.startswith("VB")
            and lows[i + 1] in _PHRASAL_PARTICLES
            and tokens[i].trail_punct not in (",", ".", ";")
        ):
            txt = f"{tokens[i].clean_word} {tokens[i + 1].clean_word}"
            tokens[i].in_phrase = True
            tokens[i + 1].in_phrase = True
            tokens[i].phrase_text = txt
            tokens[i + 1].phrase_text = txt
            if txt.lower() not in seen_texts:
                seen_texts.add(txt.lower())
                phrases.append(PhraseInfo(text=txt, zh="动词短语"))
            i += 2
            continue
        i += 1

    return phrases


def _is_finite_verb_start(tokens: List[WordToken], i: int, clause_end: int) -> bool:
    t = tokens[i]
    w = t.clean_word.lower()
    if w in _AUX_WORDS or t.pos == "MD":
        return True
    if t.pos in ("VBP", "VBZ", "VBD"):
        return True
    if t.pos == "VB":
        # Check previous token wasn't 'to' or modal
        if i > 0 and tokens[i - 1].clean_word.lower() in ("to", "a", "an", "the"):
            return False
        return True
    return False


def _has_finite_verb(tokens: List[WordToken], start: int, end: int) -> bool:
    for k in range(start, end):
        w = tokens[k].clean_word.lower()
        if w in _AUX_WORDS or tokens[k].pos in ("MD", "VBP", "VBZ", "VBD"):
            return True
    return False


def _segment_clauses(tokens: List[WordToken]) -> Tuple[List[Tuple[int, int, int, str, str]], List[ClauseInfo]]:
    """
    Segment sentence into non-overlapping linear spans for constituent labeling,
    and extract ClauseInfo objects for subordinate clauses.
    Returns (spans: [(cid, start, end, clause_type, note)], clauses: [ClauseInfo]).
    """
    n = len(tokens)
    if n == 0:
        return [], []

    # 1. Split top-level coordinated sentences on ", but / , and / , or / , so / ;"
    boundaries = [0]
    for i in range(1, n - 2):
        prev_trail = tokens[i - 1].trail_punct
        wl = tokens[i].clean_word.lower()
        if prev_trail == ";":
            boundaries.append(i)
        elif prev_trail == "," and wl in ("but", "and", "or", "so", "yet"):
            # Only split if remaining chunk has its own finite verb
            if _has_finite_verb(tokens, i + 1, n):
                boundaries.append(i)
    boundaries.append(n)

    spans: List[Tuple[int, int, int, str, str]] = []
    clauses: List[ClauseInfo] = []
    cid = 1

    for b_idx in range(len(boundaries) - 1):
        seg_start = boundaries[b_idx]
        seg_end = boundaries[b_idx + 1]

        # Skip leading top-level coordinator into its own mini span
        if b_idx > 0 and tokens[seg_start].clean_word.lower() in ("but", "and", "or", "so", "yet"):
            spans.append((cid, seg_start, seg_start + 1, "", ""))
            cid += 1
            seg_start += 1

        if seg_start >= seg_end:
            continue

        # Scan inside segment for subordinate clause openers
        cuts: List[Tuple[int, str, str]] = []  # (start_idx, clause_type, note_zh)

        k = seg_start
        while k < seg_end:
            wl = tokens[k].clean_word.lower()

            # A. Clause-initial adverbial subordinator
            if wl in _SUBORDINATORS and (k == seg_start or tokens[k - 1].trail_punct in (",", "")):
                sub_note = f"{_SUBORDINATORS[wl]}状语从句"
                cuts.append((k, "状语从句", sub_note))
                if k == seg_start:
                    # Find comma ending initial adverbial clause
                    comma_end = None
                    for c_i in range(k + 1, seg_end - 1):
                        if tokens[c_i].trail_punct == ",":
                            comma_end = c_i + 1
                            break
                    if comma_end and _has_finite_verb(tokens, comma_end, seg_end):
                        cuts.append((comma_end, "", ""))
                        k = comma_end
                        continue
                k += 1
                continue

            # B. Relative clause: noun/pronoun + (that|which|who|whom|whose)
            if k > seg_start and wl in _REL_MARKERS:
                prev = tokens[k - 1]
                prev_low = prev.clean_word.lower()
                if prev_low in _NOUN_CLAUSE_VERBS or (k >= 2 and tokens[k - 2].clean_word.lower() in _NOUN_CLAUSE_VERBS and prev.pos.startswith("PRP")):
                    if _has_finite_verb(tokens, k + 1, seg_end):
                        cuts.append((k, "宾语从句", f"作 {prev.clean_word} 宾语"))
                        k += 1
                        continue
                elif prev_low in _LINKING_VERBS and wl in ("that", "what", "why", "how", "whether"):
                    if _has_finite_verb(tokens, k + 1, seg_end):
                        cuts.append((k, "表语从句", "表语"))
                        k += 1
                        continue
                elif prev.pos.startswith(("NN", "PRP", "CD")) and not prev.trail_punct:
                    if _has_finite_verb(tokens, k + 1, seg_end):
                        cuts.append((k, "定语从句", f"修饰 {prev.clean_word}"))
                        k += 1
                        continue

            # C. Noun clause wh-word after reporting/mental verb
            if k > seg_start and wl in ("what", "whether", "how", "why", "where", "when") and tokens[k - 1].clean_word.lower() in _NOUN_CLAUSE_VERBS:
                if _has_finite_verb(tokens, k + 1, seg_end):
                    cuts.append((k, "宾语从句", f"作 {tokens[k - 1].clean_word} 宾语"))

            k += 1

        if not cuts or cuts[0][0] != seg_start:
            cuts.insert(0, (seg_start, "", ""))

        # Build contiguous spans from cuts
        for c_i, (c_start, c_type, c_note) in enumerate(cuts):
            c_end = cuts[c_i + 1][0] if c_i + 1 < len(cuts) else seg_end
            if c_start >= c_end:
                continue
            spans.append((cid, c_start, c_end, c_type, c_note))
            if c_type:
                clause_txt = " ".join(t.surface for t in tokens[c_start:c_end]).strip(" ,;")
                clauses.append(ClauseInfo(clause_type=c_type, text=clause_txt, note_zh=c_note))
            cid += 1

    return spans, clauses


def _label_np_span(tokens: List[WordToken], start: int, end: int, base_role: str) -> None:
    """
    Label a noun phrase span [start, end) with base_role ('S', 'O', or 'C'),
    splitting pre-nominal descriptive modifiers ('Attr') and post-nominal 'of/for/about' PP ('Attr').
    """
    if start >= end:
        return

    # 1. Split off post-nominal PP starting with 'of'/'for'/'about' if preceded by a noun/CD
    pp_idx: Optional[int] = None
    for k in range(start + 1, end):
        wl = tokens[k].clean_word.lower()
        if wl in _ATTR_PREPS:
            pp_idx = k
            break

    head_end = pp_idx if pp_idx is not None else end
    if pp_idx is not None:
        for k in range(pp_idx, end):
            tokens[k].role = "Attr"

    # Find last core noun/pronoun/CD in [start, head_end)
    head_idx = head_end - 1
    while head_idx > start and tokens[head_idx].pos in ("RB",):
        tokens[head_idx].role = "Adv"
        head_idx -= 1

    tokens[head_idx].role = base_role

    # Check if there are descriptive adjectives (JJ*) before head_idx
    has_jj = any(tokens[k].pos.startswith("JJ") for k in range(start, head_idx))
    has_compound_noun = (head_idx - start) >= 2 and any(
        tokens[k].pos.startswith("NN") for k in range(start, head_idx)
    )

    if has_jj or has_compound_noun:
        # Mark modifiers (JJ, compound noun, and preceding Det) as Attr,
        # while pure adverbs like 'only' before numbers stay with head or Attr
        for k in range(start, head_idx):
            if tokens[k].clean_word.lower() in ("only", "just", "nearly", "about", "almost") and tokens[head_idx].pos == "CD":
                tokens[k].role = base_role
            else:
                tokens[k].role = "Attr"
    else:
        for k in range(start, head_idx):
            tokens[k].role = base_role


def _find_pp_end(tokens: List[WordToken], prep_idx: int, limit: int, stop_before_subject: bool = False) -> int:
    """Find the extent of a prepositional phrase starting at prep_idx up to limit."""
    k = prep_idx + 1
    saw_head_noun = False
    while k < limit:
        t = tokens[k]
        wl = t.clean_word.lower()
        # Stop before another clause boundary or verb or coordinator after a noun
        if k > prep_idx + 1 and tokens[k - 1].trail_punct == ",":
            break
        if _is_finite_verb_start(tokens, k, limit) and t.pos not in ("VBG", "VBN", "JJ"):
            break
        if wl in ("and", "or", "but") and k + 1 < limit and (
            _is_finite_verb_start(tokens, k + 1, limit) or tokens[k + 1].pos.startswith("RB")
        ):
            break
        if stop_before_subject and saw_head_noun and (
            t.pos in ("CD", "PRP", "DT", "EX")
            or (t.pos.startswith(("NNP", "NN", "NNS")) and tokens[k - 1].pos == "NNP" and wl not in ("city", "state", "island", "republic"))
        ):
            # e.g. "in Germany 23% do so" -> stop PP after "Germany" so "23%" stays Subject
            break
        if t.pos.startswith(("NN", "PRP")) or (t.pos == "CD" and k == prep_idx + 1):
            saw_head_noun = True
        k += 1
        if tokens[k - 1].trail_punct == ",":
            break
    return k


def _label_post_verbal_region(
    tokens: List[WordToken],
    start: int,
    end: int,
    is_linking: bool,
    is_passive: bool,
    main_verb_low: str,
) -> None:
    """Label everything after a finite verb complex inside a single clause span."""
    k = start
    placed_primary = False
    obj_end = -1

    while k < end:
        t = tokens[k]
        wl = t.clean_word.lower()

        # Coordinated second predicate sharing the same subject ("and then automatically translates it into English")
        if wl in ("and", "or") and k + 1 < end:
            # Look ahead to see if there is another finite verb after optional adverbs
            look = k + 1
            while look < end and (tokens[look].pos.startswith("RB") or tokens[look].clean_word.lower() in ("then", "also", "still")):
                look += 1
            if look < end and _is_finite_verb_start(tokens, look, end):
                t.role = "Conj"
                k = _label_verb_clause_from(tokens, k + 1, end, allow_imperative=False)
                continue
            elif is_linking and placed_primary:
                t.role = "C"
                k += 1
                continue
            elif placed_primary and obj_end == -1 and tokens[k - 1].role == "Adv":
                t.role = "Conj"
                k += 1
                continue

        # Leading/trailing adverbs
        if t.pos in ("RB", "WRB") and wl != "so":
            t.role = "Adv"
            k += 1
            continue

        # 'do so' idiomatic pro-form object
        if wl == "so" and main_verb_low in ("do", "does", "did"):
            t.role = "O"
            placed_primary = True
            k += 1
            continue

        # Infinitive "to + VB..."
        if wl == "to" and k + 1 < end and tokens[k + 1].pos.startswith("VB") and tokens[k + 1].clean_word.lower() not in ("work",):
            # Look forward until PP or end
            inf_end = k + 2
            while inf_end < end and tokens[inf_end].pos not in ("IN", "CC") and not tokens[inf_end].trail_punct:
                inf_end += 1
            if not placed_primary and main_verb_low in _OBJ_COMP_VERBS:
                role = "C"
            elif not placed_primary and main_verb_low in ("want", "need", "try", "decide", "plan", "hope", "like", "love", "begin", "start"):
                role = "O"
                placed_primary = True
            elif placed_primary and obj_end != -1 and main_verb_low in _OBJ_COMP_VERBS:
                role = "C"
            else:
                role = "Adv"
            for j in range(k, inf_end):
                tokens[j].role = role
            k = inf_end
            continue

        # Prepositional phrase (including destination idioms like "to work", "to school")
        if t.pos == "IN" or (
            wl == "to"
            and k + 1 < end
            and (not tokens[k + 1].pos.startswith("VB") or main_verb_low in _INTRANSITIVE_VERBS)
        ):
            pp_end = _find_pp_end(tokens, k, end)
            # Check if 'of + NP' immediately attaches to a preceding noun (Attr), else Adv (or C after linking verb)
            if wl in _ATTR_PREPS and k > start and tokens[k - 1].role in ("O", "C", "Attr", "Adv"):
                role = "Attr"
            elif is_linking and not placed_primary:
                role = "C"
                placed_primary = True
            else:
                role = "Adv"
            for j in range(k, pp_end):
                tokens[j].role = role
            k = pp_end
            continue

        # Standalone adjective phrase (predicative complement or object complement)
        if t.pos.startswith("JJ"):
            adj_end = k + 1
            while adj_end < end and (
                tokens[adj_end].pos.startswith(("JJ", "RB"))
                or (
                    tokens[adj_end].clean_word.lower() in ("and", "or")
                    and adj_end + 1 < end
                    and tokens[adj_end + 1].pos.startswith(("JJ", "RB"))
                )
            ):
                adj_end += 1
            # Wait: is this an Adj modifying a following noun (NP)?
            if adj_end < end and tokens[adj_end].pos.startswith(("NN", "NNS", "NNP")):
                # Handle as full NP below
                pass
            else:
                role = "C" if (is_linking or (placed_primary and main_verb_low in _OBJ_COMP_VERBS)) else "C"
                for j in range(k, adj_end):
                    tokens[j].role = role
                placed_primary = True
                k = adj_end
                continue

        # Noun Phrase (Object or Predicate Nominal)
        np_end = k
        while np_end < end:
            nt = tokens[np_end]
            nwl = nt.clean_word.lower()
            if np_end > k and (
                nt.pos == "IN"
                or (nwl == "to")
                or (nt.pos in ("RB", "WRB") and nwl not in ("very", "more", "most", "only"))
                or _is_finite_verb_start(tokens, np_end, end)
                or nwl in ("and", "or", "but")
            ):
                if nwl in _ATTR_PREPS:
                    # Include 'of/for...' post-nominal modifier if no verb follows
                    pp_tail = _find_pp_end(tokens, np_end, end)
                    np_end = pp_tail
                    continue
                break
            np_end += 1
            if tokens[np_end - 1].trail_punct == ",":
                break
            # Stop object NP before object complement Adj/Verb if verb is _OBJ_COMP_VERBS
            if (
                main_verb_low in _OBJ_COMP_VERBS
                and np_end < end
                and tokens[np_end - 1].pos.startswith(("NN", "PRP"))
                and tokens[np_end].pos.startswith(("JJ", "VB"))
                and tokens[np_end].clean_word.lower() not in _AUX_WORDS
            ):
                break

        if np_end == k:
            np_end = k + 1

        if is_linking and not placed_primary:
            _label_np_span(tokens, k, np_end, "C")
            placed_primary = True
        elif is_passive or (main_verb_low in _INTRANSITIVE_VERBS and not placed_primary and tokens[k].pos == "IN"):
            for j in range(k, np_end):
                tokens[j].role = "Adv"
        elif not placed_primary:
            _label_np_span(tokens, k, np_end, "O")
            placed_primary = True
            obj_end = np_end
        else:
            for j in range(k, np_end):
                tokens[j].role = "Adv"

        k = np_end


def _label_verb_clause_from(tokens: List[WordToken], start: int, end: int, allow_imperative: bool = True) -> int:
    """
    Label a clause starting at `start` up to `end` (which may start with subject/adverbial or imperative verb).
    Returns `end`.
    """
    if start >= end:
        return end

    k = start

    # 1. Clause-initial connector / subordinator / relative marker
    first_low = tokens[k].clean_word.lower()
    is_rel_subj = False
    if first_low in _SUBORDINATORS or first_low in ("but", "and", "or", "so", "yet", "whether", "if"):
        tokens[k].role = "Conj"
        k += 1
    elif first_low in _REL_MARKERS or first_low in ("what", "where", "when", "why", "how"):
        # WH-word in question ("How can this be...") vs relative pronoun ("that inputs...")
        if first_low in ("how", "when", "where", "why") and (k + 1 < end and _is_finite_verb_start(tokens, k + 1, end)):
            tokens[k].role = "Adv"
            k += 1
        elif first_low in _REL_MARKERS:
            tokens[k].role = "Conj"
            if k + 1 < end and _is_finite_verb_start(tokens, k + 1, end):
                is_rel_subj = True
            k += 1

    if k >= end:
        return end

    # 2. Leading clause adverbials before Subject/Verb ("In Switzerland,", "in Germany 23%", "Yesterday,")
    while k < end:
        t = tokens[k]
        wl = t.clean_word.lower()
        if wl == "in" or (t.pos == "IN" and wl not in _REL_MARKERS):
            pp_end = _find_pp_end(tokens, k, end, stop_before_subject=True)
            # Make sure a finite verb exists after this PP; otherwise this might be a fragment
            if _has_finite_verb(tokens, pp_end, end):
                for j in range(k, pp_end):
                    tokens[j].role = "Adv"
                k = pp_end
                continue
        if t.pos in ("RB", "WRB") and not _is_finite_verb_start(tokens, k, end):
            # Only treat as leading Adv if not 'only 2%' quantifier or if followed by verb/comma/subject
            if wl == "only" and k + 1 < end and tokens[k + 1].pos == "CD":
                break
            if k + 1 < end:
                tokens[k].role = "Adv"
                k += 1
                continue
        break

    if k >= end:
        return end

    # 3. Imperative check (e.g. "Create a permanent pin button...")
    if allow_imperative and not is_rel_subj and tokens[k].pos == "VB" and tokens[k].clean_word.lower() not in _AUX_WORDS:
        v_end = k + 1
        tokens[k].role = "V"
        if v_end < end and tokens[v_end].clean_word.lower() in _PHRASAL_PARTICLES:
            tokens[v_end].role = "V"
            v_end += 1
        _label_post_verbal_region(
            tokens,
            v_end,
            end,
            is_linking=tokens[k].clean_word.lower() in _LINKING_VERBS,
            is_passive=False,
            main_verb_low=tokens[k].clean_word.lower(),
        )
        return end

    # 4. Aux-Subject Inversion check ("How can this be automatically retracted...")
    if k < end and (tokens[k].pos == "MD" or tokens[k].clean_word.lower() in _AUX_WORDS):
        if k + 1 < end and (tokens[k + 1].pos in ("PRP", "DT", "NN", "NNS", "NNP") or tokens[k + 1].clean_word.lower() in _PRON_SUBJ):
            tokens[k].role = "V"
            # Subject between Aux and Main Verb
            s_start = k + 1
            s_end = s_start + 1
            while s_end < end and not _is_finite_verb_start(tokens, s_end, end) and tokens[s_end].pos not in ("VBN", "VBG", "VB", "RB"):
                s_end += 1
            _label_np_span(tokens, s_start, s_end, "S")
            cur = s_end
            # Consume remaining auxiliaries, intervening adverbs, and main participle/verb
            is_passive = False
            is_linking = False
            main_v = tokens[k].clean_word.lower()
            while cur < end:
                ct = tokens[cur]
                cwl = ct.clean_word.lower()
                if cwl in _NEG_WORDS or cwl in _AUX_WORDS or ct.pos in ("VB", "VBN", "VBG", "MD"):
                    ct.role = "V"
                    if cwl in ("be", "been", "is", "are", "was", "were") and cur + 1 < end:
                        # check ahead for VBN
                        pass
                    if ct.pos == "VBN":
                        is_passive = True
                    if ct.pos.startswith("VB"):
                        main_v = cwl
                        is_linking = cwl in _LINKING_VERBS
                    cur += 1
                elif ct.pos == "RB":
                    ct.role = "Adv"
                    cur += 1
                else:
                    break
            _label_post_verbal_region(tokens, cur, end, is_linking=is_linking, is_passive=is_passive, main_verb_low=main_v)
            return end

    # 5. Locate first finite verb complex inside [k, end)
    v_start = k if is_rel_subj else -1
    if v_start == -1:
        for idx in range(k, end):
            # Allow gerund subject ("Working from home makes...") -> 'Working' is VBG before finite 'makes'
            if idx == k and tokens[idx].pos == "VBG" and _has_finite_verb(tokens, idx + 1, end):
                continue
            if _is_finite_verb_start(tokens, idx, end):
                v_start = idx
                break

    if v_start == -1:
        # No finite verb found: label NP fragment cleanly
        _label_np_span(tokens, k, end, "O" if k > 0 else "S")
        return end

    # 6. Label Subject Region [k, v_start) (ignoring trailing adverbs immediately before verb, e.g. "only" or "automatically")
    subj_end = v_start
    pre_verb_adv_start = v_start
    while pre_verb_adv_start > k and tokens[pre_verb_adv_start - 1].pos == "RB" and tokens[pre_verb_adv_start - 1].clean_word.lower() not in ("only",):
        pre_verb_adv_start -= 1
    subj_end = pre_verb_adv_start

    # If subject starts with gerund VBG + PP ("Working from home"), mark Working=S and PP=Adv
    if k < subj_end and tokens[k].pos == "VBG":
        tokens[k].role = "S"
        p_idx = k + 1
        while p_idx < subj_end:
            tokens[p_idx].role = "Adv"
            p_idx += 1
    elif k < subj_end:
        _label_np_span(tokens, k, subj_end, "S")

    for a_i in range(pre_verb_adv_start, v_start):
        tokens[a_i].role = "Adv"

    # 7. Label Verb Complex starting at v_start
    cur = v_start
    has_be = False
    is_passive = False
    main_v_low = tokens[cur].clean_word.lower()
    saw_aux = False

    while cur < end:
        ct = tokens[cur]
        cwl = ct.clean_word.lower()
        if cwl in _NEG_WORDS:
            ct.role = "V"
            cur += 1
            continue
        if ct.pos == "MD" or cwl in _AUX_WORDS:
            ct.role = "V"
            saw_aux = True
            if cwl in ("be", "am", "is", "are", "was", "were", "been", "being"):
                has_be = True
            main_v_low = cwl
            cur += 1
            continue
        if ct.pos == "RB" and cur + 1 < end and (
            tokens[cur + 1].pos.startswith("VB") or tokens[cur + 1].clean_word.lower() in _NEG_WORDS
        ):
            ct.role = "Adv"
            cur += 1
            continue
        if ct.pos.startswith("VB") and (cur == v_start or saw_aux):
            ct.role = "V"
            main_v_low = cwl
            if has_be and ct.pos == "VBN":
                is_passive = True
            cur += 1
            if cur < end and tokens[cur].clean_word.lower() in _PHRASAL_PARTICLES:
                tokens[cur].role = "V"
                cur += 1
            break
        break

    is_linking = (main_v_low in _LINKING_VERBS) and not is_passive
    _label_post_verbal_region(
        tokens, cur, end, is_linking=is_linking, is_passive=is_passive, main_verb_low=main_v_low
    )
    return end


def analyze_sentence(sentence: str) -> GrammarAnalysis:
    """Analyze English sentence into syntax roles (主谓宾定状补连), clauses, and phrases."""
    clean_sent = (sentence or "").strip()
    if not clean_sent or clean_sent == "..." or "开始打字" in clean_sent:
        return GrammarAnalysis(sentence=clean_sent)

    tokens = _split_surface_tokens(clean_sent)
    if not tokens:
        return GrammarAnalysis(sentence=clean_sent)

    pos_tags = _pos_tag_tokens([t.clean_word for t in tokens])
    for tok, tag in zip(tokens, pos_tags):
        tok.pos = tag

    phrases = _match_phrases(tokens)
    spans, clauses = _segment_clauses(tokens)

    for cid, s_idx, e_idx, c_type, _ in spans:
        for i in range(s_idx, e_idx):
            tokens[i].clause_id = cid
            tokens[i].clause_type = c_type
        _label_verb_clause_from(tokens, s_idx, e_idx, allow_imperative=(s_idx == 0))

    # Populate readable Chinese role names
    for tok in tokens:
        if tok.role not in ROLE_COLORS:
            tok.role = "Other"
        tok.role_zh = ROLE_COLORS[tok.role]["zh"]

    # Merge adjacent tokens of the same (role, clause_id) into clean GrammarChunk pills
    chunks: List[GrammarChunk] = []
    for tok in tokens:
        word_text = tok.surface.rstrip(",.;?!")
        if not word_text:
            word_text = tok.surface
        if (
            chunks
            and chunks[-1].role == tok.role
            and getattr(chunks[-1], "_cid", None) == tok.clause_id
        ):
            chunks[-1].text = f"{chunks[-1].text} {word_text}"
        else:
            ch = GrammarChunk(
                role=tok.role,
                badge_zh=ROLE_COLORS[tok.role]["badge"],
                text=word_text,
            )
            setattr(ch, "_cid", tok.clause_id)
            chunks.append(ch)

    return GrammarAnalysis(
        sentence=clean_sent,
        tokens=tokens,
        chunks=chunks,
        clauses=clauses,
        phrases=phrases,
    )
