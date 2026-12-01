from __future__ import annotations

import html as _html
import json
import re
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

import httpx

from core.config import AppConfig

SYSTEM_INSTRUCTION = (
    "Translate the user's Chinese or mixed Chinese/English input into natural, idiomatic modern English. "
    "Return ONLY the translated English sentence with no quotes, no explanation, and no markdown."
)

_IRREGULAR_PAST: Dict[str, Tuple[str, str]] = {
    "go": ("went", "gone"),
    "make": ("made", "made"),
    "take": ("took", "taken"),
    "keep": ("kept", "kept"),
    "build": ("built", "built"),
    "send": ("sent", "sent"),
    "spend": ("spent", "spent"),
    "find": ("found", "found"),
    "run": ("ran", "run"),
    "begin": ("began", "begun"),
    "write": ("wrote", "written"),
    "speak": ("spoke", "spoken"),
    "choose": ("chose", "chosen"),
    "come": ("came", "come"),
    "give": ("gave", "given"),
    "see": ("saw", "seen"),
    "do": ("did", "done"),
    "get": ("got", "gotten"),
    "hold": ("held", "held"),
    "leave": ("left", "left"),
    "put": ("put", "put"),
    "set": ("set", "set"),
    "cut": ("cut", "cut"),
    "read": ("read", "read"),
    "think": ("thought", "thought"),
    "bring": ("brought", "brought"),
    "buy": ("bought", "bought"),
    "teach": ("taught", "taught"),
    "catch": ("caught", "caught"),
    "tell": ("told", "told"),
    "sell": ("sold", "sold"),
    "grow": ("grew", "grown"),
    "know": ("knew", "known"),
    "show": ("showed", "shown"),
}


def inflect_replacement(original_surface: str, new_word: str, pos_tag: str = "") -> str:
    """
    Replace an English token while preserving surrounding punctuation,
    capitalization style, and regular/common irregular verb/noun inflections.
    """
    clean_new = (new_word or "").strip()
    if not clean_new:
        return original_surface

    m = re.match(r"^([^A-Za-z0-9'-]*)([A-Za-z0-9'-]+)([^A-Za-z0-9'-]*)$", original_surface or "")
    if not m:
        return clean_new
    lead_punct, core_word, trail_punct = m.groups()
    core_lower = core_word.lower()

    # Only inflect single-word lemmas
    inflected = clean_new
    if " " not in clean_new:
        w_low = clean_new.lower()

        if pos_tag == "VBG" or (
            not pos_tag and core_lower.endswith("ing") and len(core_lower) > 4 and not w_low.endswith("ing")
        ):
            if w_low.endswith("ie"):
                inflected = w_low[:-2] + "ying"
            elif w_low.endswith("e") and not w_low.endswith(("ee", "ye", "oe")):
                inflected = w_low[:-1] + "ing"
            else:
                inflected = w_low + "ing"

        elif pos_tag in ("VBD", "VBN") or (
            not pos_tag and core_lower.endswith("ed") and len(core_lower) > 3 and not w_low.endswith("ed")
        ):
            if w_low in _IRREGULAR_PAST:
                inflected = _IRREGULAR_PAST[w_low][1 if pos_tag == "VBN" else 0]
            elif w_low.endswith("e"):
                inflected = w_low + "d"
            elif len(w_low) >= 2 and w_low.endswith("y") and w_low[-2] not in "aeiou":
                inflected = w_low[:-1] + "ied"
            else:
                inflected = w_low + "ed"

        elif pos_tag in ("VBZ", "NNS") or (
            not pos_tag
            and core_lower.endswith("s")
            and len(core_lower) > 3
            and not core_lower.endswith(("ss", "us", "is"))
            and not w_low.endswith("s")
        ):
            if w_low.endswith(("s", "x", "z", "ch", "sh")):
                inflected = w_low + "es"
            elif len(w_low) >= 2 and w_low.endswith("y") and w_low[-2] not in "aeiou":
                inflected = w_low[:-1] + "ies"
            else:
                inflected = w_low + "s"

    # Match capitalization
    if len(core_word) > 1 and core_word.isupper():
        inflected = inflected.upper()
    elif core_word and core_word[0].isupper():
        inflected = inflected[0].upper() + inflected[1:]

    return f"{lead_punct}{inflected}{trail_punct}"


class Translator:
    """
    Fast persistent HTTP translator + online dictionary/synonym lookup:
    - Resilient multi-endpoint Google Translate waterfall (tw-ob -> clients5 -> dict-chrome-ex -> gtx)
      with sticky endpoint memory, 120s 429 cooldown, and proxy-free Youdao mobile fallback
    - Optional Google Cloud Translation v2 API
    - Optional Gemini / Vertex Express / DeepSeek / OpenAI-compatible LLMs with 401/403 circuit breaker
    - Direct domestic Youdao jsonapi dictionary + synonyms (~190ms warm) with Datamuse fallback
    """

    _GT_ENDPOINTS: Tuple[str, ...] = (
        "googleapis_tw_ob",
        "clients5_chrome_ex",
        "googleapis_chrome_ex",
        "googleapis_gtx",
        "youdao_mobile",
    )

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._cache: "OrderedDict[str, Tuple[str, str]]" = OrderedDict()
        self._word_cache: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self._lock = threading.Lock()
        self._llm_disabled_for_key: Optional[str] = None
        self._endpoint_cooldown_until: Dict[str, float] = {}
        self._active_gt_ep: int = 0

        self._http = httpx.Client(
            timeout=3.8,
            trust_env=True,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            limits=httpx.Limits(max_keepalive_connections=6, max_connections=12, keepalive_expiry=180.0),
        )
        self._direct_http = httpx.Client(
            timeout=3.5,
            trust_env=False,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=8, keepalive_expiry=180.0),
        )

    def close(self) -> None:
        for client in (self._http, self._direct_http):
            try:
                client.close()
            except Exception:
                pass

    def warmup_async(self) -> None:
        """Pre-warm persistent TLS/keep-alive pools on startup so first translation is fast."""
        def _run() -> None:
            try:
                r = self._http.get(
                    "https://translate.googleapis.com/translate_a/single",
                    params={"client": "tw-ob", "sl": "zh-CN", "tl": "en", "dt": "t", "q": "你好"},
                )
                if r.status_code != 200:
                    self._endpoint_cooldown_until["googleapis_tw_ob"] = time.monotonic() + 120.0
                    self._active_gt_ep = 1
            except Exception:
                pass
            try:
                self._direct_http.get(
                    "https://dict.youdao.com/jsonapi",
                    params={"q": "hi", "dicts": json.dumps({"count": 1, "dicts": [["ec"]]})},
                )
            except Exception:
                pass

        threading.Thread(target=_run, name="T2E-Warmup", daemon=True).start()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
            self._llm_disabled_for_key = None
            self._endpoint_cooldown_until.clear()

    def resolve_provider(self) -> str:
        prov = (self.config.api_provider or "google_gtx").strip().lower()
        key = (self.config.api_key or "").strip()
        if prov != "auto":
            return prov
        if key.startswith("AQ."):
            return "vertex_express"
        if key.startswith("AIza"):
            return "gemini_aistudio"
        if "deepseek" in (self.config.api_base_url or "").lower():
            return "deepseek"
        return "google_gtx"

    def translate(self, text: str) -> Tuple[str, str]:
        """Return (english_text, engine_tag) where engine_tag is 'google' or 'ai'."""
        clean = text.strip()
        if not clean:
            return "", "google"

        prov = self.resolve_provider()
        cache_key = f"{prov}::{self.config.api_model}::{clean}"
        with self._lock:
            if cache_key in self._cache:
                self._cache.move_to_end(cache_key)
                return self._cache[cache_key]

        english = ""
        engine = "google"
        key = (self.config.api_key or "").strip()

        if prov == "google_gtx":
            english = self._google_gtx_translate(clean)
            engine = "google"
        elif prov == "google_cloud_v2":
            if key:
                try:
                    english = self._google_cloud_v2_translate(clean, key)
                    engine = "google"
                except Exception:
                    if not self.config.enable_fallback:
                        raise
            if not english and self.config.enable_fallback:
                english = self._google_gtx_translate(clean)
                engine = "google"
        else:
            cred_sig = f"{prov}::{key}::{self.config.api_base_url}"
            if (key or self._is_local_url()) and self._llm_disabled_for_key != cred_sig:
                try:
                    english = self._call_llm(clean)
                    engine = "ai"
                except httpx.HTTPStatusError as http_err:
                    if http_err.response.status_code in (401, 403):
                        self._llm_disabled_for_key = cred_sig
                    if not self.config.enable_fallback:
                        raise
                except Exception:
                    if not self.config.enable_fallback:
                        raise
            if not english and self.config.enable_fallback:
                english = self._google_gtx_translate(clean)
                engine = "google"

        if english:
            with self._lock:
                self._cache[cache_key] = (english, engine)
                if len(self._cache) > 160:
                    self._cache.popitem(last=False)

        return english, engine

    def test_api(self) -> Tuple[bool, str, Optional[str]]:
        """Directly test the configured translation backend and measure latency."""
        prov = self.resolve_provider()
        key = (self.config.api_key or "").strip()
        sample = "在瑞士，只有2%的人走路上班"
        t0 = time.perf_counter()

        try:
            if prov == "google_gtx":
                out = self._google_gtx_translate(sample)
                ms = int((time.perf_counter() - t0) * 1000)
                if out:
                    return True, f"连接成功 ({ms}ms)：{out}", None
                return False, "谷歌翻译返回空结果，请检查网络或代理设置", None

            if prov == "google_cloud_v2":
                if not key:
                    return False, "请先填写 Google Cloud Translation API Key", None
                out = self._google_cloud_v2_translate(sample, key)
                ms = int((time.perf_counter() - t0) * 1000)
                return True, f"连接成功 ({ms}ms)：{out}", None

            if not key and not self._is_local_url():
                return False, "请先填写 API Key", None
            out = self._call_llm(sample)
            ms = int((time.perf_counter() - t0) * 1000)
            return True, f"连接成功 ({ms}ms)：{out}", None
        except httpx.HTTPStatusError as http_err:
            body = ""
            try:
                body = http_err.response.text
            except Exception:
                pass
            url_match = re.search(r"https://console\.developers\.google\.com/[^\s\"'\\]+", body)
            if http_err.response.status_code == 403 and url_match:
                act_url = url_match.group(0)
                return (
                    False,
                    "Google Cloud 尚未开启该 API，请点击下方链接一键启用（建议默认用谷歌翻译免密钥直连，速度更快）：",
                    act_url,
                )
            return False, f"HTTP {http_err.response.status_code}：{body[:160] or str(http_err)}", None
        except Exception as exc:
            return False, f"请求失败：{exc}", None

    def _is_local_url(self) -> bool:
        url = (self.config.api_base_url or "").lower()
        return "127.0.0.1" in url or "localhost" in url

    def _query_gt_endpoint(self, ep_name: str, text: str, sl: str = "auto", tl: str = "en") -> Tuple[str, int]:
        """Query a single free translation endpoint. Returns (translated_text, http_status)."""
        if ep_name == "googleapis_tw_ob":
            r = self._http.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "tw-ob", "sl": sl, "tl": tl, "dt": "t", "q": text},
            )
            if r.status_code != 200:
                return "", r.status_code
            arr = r.json()
            res = "".join(seg[0] for seg in (arr[0] or []) if seg and seg[0]).strip()
            return res, 200

        if ep_name == "clients5_chrome_ex":
            r = self._http.get(
                "https://clients5.google.com/translate_a/t",
                params={"client": "dict-chrome-ex", "sl": sl, "tl": tl, "q": text},
            )
            if r.status_code != 200:
                return "", r.status_code
            arr = r.json()
            res = ""
            if isinstance(arr, list) and arr:
                first = arr[0]
                if isinstance(first, list):
                    res = "".join(str(seg[0]) for seg in arr if isinstance(seg, list) and seg and seg[0]).strip()
                elif isinstance(first, str):
                    res = first.strip()
            elif isinstance(arr, dict):
                sents = arr.get("sentences") or []
                res = "".join(str(s.get("trans", "")) for s in sents if isinstance(s, dict)).strip()
            return res, 200

        if ep_name == "googleapis_chrome_ex":
            r = self._http.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "dict-chrome-ex", "sl": sl, "tl": tl, "dt": "t", "q": text},
            )
            if r.status_code != 200:
                return "", r.status_code
            arr = r.json()
            res = "".join(seg[0] for seg in (arr[0] or []) if seg and seg[0]).strip()
            return res, 200

        if ep_name == "googleapis_gtx":
            r = self._http.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": sl, "tl": tl, "dt": "t", "q": text},
            )
            if r.status_code != 200:
                return "", r.status_code
            arr = r.json()
            res = "".join(seg[0] for seg in (arr[0] or []) if seg and seg[0]).strip()
            return res, 200

        if ep_name == "youdao_mobile":
            yd_type = "AUTO" if tl == "en" else "EN2ZH_CN"
            r = self._direct_http.post(
                "https://m.youdao.com/translate",
                data={"inputtext": text, "type": yd_type},
                headers={"Referer": "https://m.youdao.com/translate"},
            )
            if r.status_code != 200:
                return "", r.status_code
            m = re.search(r'<ul id="translateResult">\s*<li>(.*?)</li>', r.text, re.S)
            if not m:
                return "", 200
            raw = re.sub(r"<[^>]+>", "", m.group(1))
            return _html.unescape(raw).strip(), 200

        return "", 0

    def _google_gtx_translate(self, text: str, sl: str = "auto", tl: str = "en") -> str:
        """
        Resilient multi-endpoint translator: tries healthy sticky Google endpoints first,
        automatically handles 429/rate-limits with 120s per-endpoint cooldown,
        and falls back to proxy-free domestic Youdao mobile translate.
        """
        n_eps = len(self._GT_ENDPOINTS)
        with self._lock:
            start_idx = self._active_gt_ep % n_eps
            cooldowns = dict(self._endpoint_cooldown_until)

        order = [(start_idx + offset) % n_eps for offset in range(n_eps)]
        now = time.monotonic()

        # Pass 1: respect active cooldowns; Pass 2: retry everything in case network recovered
        for ignore_cooldown in (False, True):
            for idx in order:
                ep_name = self._GT_ENDPOINTS[idx]
                if not ignore_cooldown and cooldowns.get(ep_name, 0.0) > now:
                    continue
                if ignore_cooldown and cooldowns.get(ep_name, 0.0) <= now:
                    continue
                try:
                    out, status = self._query_gt_endpoint(ep_name, text, sl=sl, tl=tl)
                    if out:
                        with self._lock:
                            self._active_gt_ep = idx
                            self._endpoint_cooldown_until.pop(ep_name, None)
                        return out
                    cd_sec = 120.0 if status in (403, 429, 503) else 45.0
                    with self._lock:
                        self._endpoint_cooldown_until[ep_name] = time.monotonic() + cd_sec
                except Exception:
                    with self._lock:
                        self._endpoint_cooldown_until[ep_name] = time.monotonic() + 60.0
        return ""

    def _google_cloud_v2_translate(self, text: str, key: str) -> str:
        base = (self.config.api_base_url or "https://translation.googleapis.com/language/translate/v2").rstrip("/")
        if "translation.googleapis.com" not in base:
            base = "https://translation.googleapis.com/language/translate/v2"
        r = self._http.post(
            base,
            params={"key": key},
            json={"q": text, "target": "en", "format": "text"},
        )
        r.raise_for_status()
        data = r.json()
        translations = data.get("data", {}).get("translations") or []
        if not translations:
            raise ValueError("Empty Cloud Translation response")
        import html as _html
        return _html.unescape(str(translations[0].get("translatedText", ""))).strip()

    def _call_llm(self, text: str) -> str:
        prov = self.resolve_provider()
        key = (self.config.api_key or "").strip()
        model = (self.config.api_model or "gemini-2.5-flash").strip()

        if prov == "vertex_express":
            base = (self.config.api_base_url or "https://aiplatform.googleapis.com/v1").rstrip("/")
            if "aiplatform.googleapis.com" not in base:
                base = "https://aiplatform.googleapis.com/v1"
            url = f"{base}/publishers/google/models/{model}:generateContent"
            gen_cfg: Dict[str, Any] = {"temperature": 0.2, "maxOutputTokens": 96}
            if "2.5" in model:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
            payload = {
                "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": [{"role": "user", "parts": [{"text": text}]}],
                "generationConfig": gen_cfg,
            }
            r = self._http.post(
                url,
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json=payload,
            )
            r.raise_for_status()
            return self._extract_gemini_text(r.json())

        if prov == "gemini_aistudio":
            base = (self.config.api_base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            if "generativelanguage.googleapis.com" not in base:
                base = "https://generativelanguage.googleapis.com/v1beta"
            url = f"{base}/models/{model}:generateContent"
            gen_cfg = {"temperature": 0.2, "maxOutputTokens": 96}
            if "2.5" in model:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
            payload = {
                "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
                "contents": [{"role": "user", "parts": [{"text": text}]}],
                "generationConfig": gen_cfg,
            }
            r = self._http.post(
                url,
                params={"key": key},
                headers={"Content-Type": "application/json"},
                json=payload,
            )
            r.raise_for_status()
            return self._extract_gemini_text(r.json())

        # OpenAI-compatible (DeepSeek, OpenAI, SiliconFlow, Ollama, etc.)
        base = (self.config.api_base_url or "https://api.openai.com/v1").rstrip("/")
        url = f"{base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": text},
            ],
            "temperature": 0.2,
            "max_tokens": 96,
        }
        r = self._http.post(url, headers=headers, json=payload)
        r.raise_for_status()
        out = str(r.json()["choices"][0]["message"]["content"]).strip()
        return out.strip('"').strip("'").strip()

    @staticmethod
    def _extract_gemini_text(data: dict) -> str:
        cands = data.get("candidates") or []
        if not cands:
            raise ValueError("Empty Gemini candidates")
        parts = cands[0].get("content", {}).get("parts", [])
        text = "".join(str(p.get("text", "")) for p in parts).strip()
        if not text:
            raise ValueError("Empty Gemini text")
        return text.strip('"').strip("'").strip()

    # ------------------------------------------------------------------
    # Word Dictionary & Synonym Lookup
    # ------------------------------------------------------------------
    def lookup_word(self, word: str) -> Dict[str, Any]:
        """
        Look up IPA phonetics, POS Chinese definitions, inflections, phrases,
        and clickable synonyms for a single English word.
        """
        clean = re.sub(r"^[^A-Za-z0-9'-]+|[^A-Za-z0-9'-]+$", "", (word or "").strip())
        if not clean:
            return {"word": word, "phonetic": "", "defs": [], "forms": [], "phrases": [], "synonyms": []}

        cache_k = clean.lower()
        with self._lock:
            if cache_k in self._word_cache:
                self._word_cache.move_to_end(cache_k)
                return self._word_cache[cache_k]

        result: Dict[str, Any] = {
            "word": clean,
            "phonetic": "",
            "defs": [],
            "forms": [],
            "phrases": [],
            "synonyms": [],
        }

        data: Optional[dict] = None
        params = {
            "q": cache_k,
            "dicts": json.dumps({"count": 3, "dicts": [["ec", "syno", "phrs"]]}),
        }
        for client in (self._direct_http, self._http):
            try:
                r = client.get("https://dict.youdao.com/jsonapi", params=params)
                if r.status_code == 200:
                    data = r.json()
                    break
            except Exception:
                continue

        seen_syns = {cache_k}
        synonyms: List[Dict[str, str]] = []

        if isinstance(data, dict):
            # 1. EC dictionary: phonetic + Chinese definitions + inflections
            ec_words = (data.get("ec") or {}).get("word") or []
            if ec_words:
                entry = ec_words[0]
                usph = str(entry.get("usphone") or "").strip()
                ukph = str(entry.get("ukphone") or "").strip()
                ph = usph or ukph
                if ph:
                    result["phonetic"] = f"/{ph}/"

                defs: List[str] = []
                for tr in entry.get("trs") or []:
                    tr_list = tr.get("tr") or []
                    if tr_list:
                        l_item = (tr_list[0].get("l") or {}).get("i") or []
                        line = " ".join(str(x).strip() for x in l_item if str(x).strip())
                        if line:
                            if len(line) > 62:
                                line = line[:60].rstrip("；;，, ") + "…"
                            defs.append(line)
                    if len(defs) >= 4:
                        break
                result["defs"] = defs

                forms: List[str] = []
                for wf_wrap in entry.get("wfs") or []:
                    wf = wf_wrap.get("wf") or {}
                    nm = str(wf.get("name") or "").strip()
                    vl = str(wf.get("value") or "").strip()
                    if nm and vl:
                        forms.append(f"{nm} {vl}")
                    if len(forms) >= 4:
                        break
                result["forms"] = forms

            # 2. Synonyms (syno)
            syno_groups = (data.get("syno") or {}).get("synos") or []
            for grp in syno_groups:
                syno_obj = grp.get("syno") or {}
                pos = str(syno_obj.get("pos") or "").strip()
                tran = str(syno_obj.get("tran") or "").strip()
                if len(tran) > 16:
                    tran = re.split(r"[；;，,]", tran)[0].strip()
                for w_obj in syno_obj.get("ws") or []:
                    w = str(w_obj.get("w") or "").strip()
                    if not w:
                        continue
                    w_low = w.lower()
                    if w_low in seen_syns or len(w.split()) > 2:
                        continue
                    seen_syns.add(w_low)
                    synonyms.append({"word": w, "zh": tran, "pos": pos})
                    if len(synonyms) >= 6:
                        break
                if len(synonyms) >= 6:
                    break

            # 3. Common phrases (phrs)
            phrs_list = (data.get("phrs") or {}).get("phrs") or []
            phrases: List[str] = []
            for p_wrap in phrs_list[:3]:
                p_obj = p_wrap.get("phr") or {}
                hw = str(((p_obj.get("headword") or {}).get("l") or {}).get("i") or "").strip()
                trs = p_obj.get("trs") or []
                zh_tr = ""
                if trs:
                    zh_tr = str(((trs[0].get("tr") or {}).get("l") or {}).get("i") or "").strip()
                if hw and zh_tr:
                    phrases.append(f"{hw} ({zh_tr})")
                elif hw:
                    phrases.append(hw)
            result["phrases"] = phrases

        # 4. Datamuse synonym supplement if < 3 synonyms
        if len(synonyms) < 3 and clean.isalpha():
            try:
                r = self._http.get(
                    "https://api.datamuse.com/words",
                    params={"rel_syn": cache_k, "max": 8},
                    timeout=2.0,
                )
                if r.status_code == 200:
                    for item in r.json():
                        w = str(item.get("word") or "").strip()
                        w_low = w.lower()
                        if w and w_low not in seen_syns and " " not in w and w.isalpha():
                            seen_syns.add(w_low)
                            synonyms.append({"word": w, "zh": "近义词", "pos": ""})
                            if len(synonyms) >= 6:
                                break
            except Exception:
                pass

        # 5. Last resort if defs empty (e.g. inflected word form): translate single word via resilient endpoints
        if not result["defs"]:
            zh_single = self._google_gtx_translate(clean, sl="en", tl="zh-CN")
            if zh_single:
                result["defs"] = [zh_single]

        result["synonyms"] = synonyms

        with self._lock:
            self._word_cache[cache_k] = result
            if len(self._word_cache) > 256:
                self._word_cache.popitem(last=False)

        return result
