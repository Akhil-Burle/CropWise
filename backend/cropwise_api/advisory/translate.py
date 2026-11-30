"""Optional translation of a finished advisory into the farmer's language, with Gemini.

The advice itself is never written by a model: engine.py produces it in English from the knowledge
base. A language model is only used to translate those sentences, and every translated sentence is
checked in code before it is shown:

  * every number in the English sentence must appear, unchanged, in the translation (and no new ones),
  * product, chemical and abbreviation names from the glossary must be kept,
  * the translation must really be in the target script, not English echoed back.

A sentence that fails a check keeps its English text. If too many fail, or the service is not
configured or not reachable, the whole advisory is served in English and says so (contentLang).
Only advisory text is sent. No photos, no names, no phone numbers and no soil card leave the machine.
Translations are cached on disk per sentence, so the common sentences are translated once.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import threading
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("cropwise.translate")

LANG_NAMES = {
    "hi": "Hindi", "kn": "Kannada", "ta": "Tamil", "te": "Telugu", "mr": "Marathi",
    "bn": "Bengali", "gu": "Gujarati", "ml": "Malayalam", "pa": "Punjabi", "or": "Odia",
}
SCRIPT_RANGES = {
    "hi": (0x0900, 0x097F), "mr": (0x0900, 0x097F), "kn": (0x0C80, 0x0CFF), "ta": (0x0B80, 0x0BFF),
    "te": (0x0C00, 0x0C7F), "bn": (0x0980, 0x09FF), "gu": (0x0A80, 0x0AFF), "ml": (0x0D00, 0x0D7F),
    "pa": (0x0A00, 0x0A7F), "or": (0x0B00, 0x0B7F),
}
#: Keys whose string value is farmer-facing text. Everything else (ids, enums, units, dates, active
#: ingredients, formulations, source titles) is left exactly as the engine wrote it.
TEXT_KEYS = {
    "headline", "summary", "howItSpreads", "recommendationText", "chemicalNote", "disclaimer", "diseaseName",
    "cropName", "note", "title", "detail", "label", "description", "name", "method", "timing", "frequency",
    "product", "sprayTiming", "complianceNote", "rotationNote", "why", "shelfLife", "caution", "yields",
    "prepTime", "quantity", "benefit", "usage", "message",
}
#: Keys whose value is a list of farmer-facing strings.
TEXT_LIST_KEYS = {"culturalPractices", "watchFor", "callExpertIf", "storage", "disposal", "firstAid", "warnings", "steps", "planNotes", "nearbyWarnings"}
#: Parent keys under which a 'name'/'title' is NOT farmer text (official source names).
SKIP_PARENTS = {"sources", "knowledge"}
MIN_SHARE_TRANSLATED = 0.8
BATCH_ITEMS = 30
BATCH_CHARS = 6000

_NUM = re.compile(r"\d+(?:\.\d+)?")


# ----------------------------------------------------------------------------- walking the advisory


def collect(node: Any, path: tuple = (), parent: str | None = None) -> list[tuple[tuple, str]]:
    """Every farmer-facing string in the advisory, with its path."""
    found: list[tuple[tuple, str]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key in SKIP_PARENTS:
                continue
            if isinstance(value, str):
                if key in TEXT_KEYS and value.strip():
                    found.append((path + (key,), value))
            elif isinstance(value, (dict, list)):
                found.extend(collect(value, path + (key,), key))
    elif isinstance(node, list):
        for i, item in enumerate(node):
            if isinstance(item, str):
                if parent in TEXT_LIST_KEYS and item.strip():
                    found.append((path + (i,), item))
            elif isinstance(item, (dict, list)):
                found.extend(collect(item, path + (i,), parent))
    return found


def _set(root: Any, path: tuple, value: str) -> None:
    for key in path[:-1]:
        root = root[key]
    root[path[-1]] = value


# ----------------------------------------------------------------------------- checks


def normalise_digits(s: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFKC", s):
        if not ch.isascii() and ch.isdigit():
            try:
                out.append(str(unicodedata.decimal(ch)))
                continue
            except ValueError:
                pass
        out.append(ch)
    return re.sub(r"(?<=\d),(?=\d)", "", "".join(out))


def numbers(s: str) -> Counter:
    return Counter(_NUM.findall(normalise_digits(s)))


def script_share(s: str, lang: str) -> float:
    lo, hi = SCRIPT_RANGES[lang]
    letters = [c for c in s if c.isalpha()]
    return (sum(1 for c in letters if lo <= ord(c) <= hi) / len(letters)) if letters else 1.0


def check(source: str, out: Any, lang: str, keep_terms: list[str]) -> str | None:
    """None when the translation is acceptable, else the reason it was rejected."""
    if not isinstance(out, str) or not out.strip():
        return "empty"
    if numbers(source) != numbers(out):
        return "numbers changed"
    low = out.lower()
    for term in keep_terms:
        if term.lower() in source.lower() and term.lower() not in low:
            return f"name not kept: {term}"
    latin = [c for c in source if c.isalpha()]
    if len(latin) >= 12 and script_share(out, lang) < 0.3:
        return "not in the target script"
    if not (0.25 <= len(out) / max(len(source), 1) <= 4.5):
        return "length"
    return None


# ----------------------------------------------------------------------------- Gemini


Post = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


def _urllib_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https endpoint
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


class GeminiClient:
    """Minimal REST client for generateContent. The key goes in a header and is never logged."""

    ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, api_key: str, model: str, *, timeout: float = 40.0, post: Post | None = None) -> None:
        self._key, self.model, self._timeout = api_key, model, timeout
        self._post = post or _urllib_post

    def generate_json(self, prompt: str) -> dict[str, Any]:
        url = self.ENDPOINT.format(model=self.model)
        headers = {"Content-Type": "application/json", "x-goog-api-key": self._key}
        config: dict[str, Any] = {"temperature": 0, "responseMimeType": "application/json"}
        for attempt in range(2):
            body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": config}).encode()
            status, raw = self._post(url, headers, body, self._timeout)
            if status == 400 and attempt == 0:
                config = {"temperature": 0}  # a model that does not take responseMimeType: ask in the prompt only
                continue
            break
        if status != 200:
            raise RuntimeError(f"Gemini request failed with HTTP {status}")
        data = json.loads(raw)
        parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")).strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError("Gemini did not return a JSON object")
        return result


# ----------------------------------------------------------------------------- cache


class TranslationCache:
    """One JSON file per language: sha256(source sentence) -> translation."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory
        self._lock = threading.Lock()
        self._mem: dict[str, dict[str, str]] = {}

    @staticmethod
    def key(source: str) -> str:
        return hashlib.sha256(source.encode()).hexdigest()[:24]

    def _load(self, lang: str) -> dict[str, str]:
        if lang not in self._mem:
            path = self._dir / f"{lang}.json"
            try:
                self._mem[lang] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            except (OSError, json.JSONDecodeError):
                self._mem[lang] = {}
        return self._mem[lang]

    def get(self, lang: str, source: str) -> str | None:
        with self._lock:
            return self._load(lang).get(self.key(source))

    def put_many(self, lang: str, pairs: dict[str, str]) -> None:
        if not pairs:
            return
        with self._lock:
            table = self._load(lang)
            table.update({self.key(s): t for s, t in pairs.items()})
            try:
                self._dir.mkdir(parents=True, exist_ok=True)
                tmp = self._dir / f"{lang}.json.tmp"
                tmp.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self._dir / f"{lang}.json")
            except OSError as exc:  # a read-only disk must not break the advice
                log.warning("could not save translations: %s", exc)


# ----------------------------------------------------------------------------- translator


class AdvisoryTranslator:
    def __init__(self, client: GeminiClient | None, cache: TranslationCache, glossary: dict[str, Any] | None = None) -> None:
        self._client = client
        self._cache = cache
        glossary = glossary or {}
        self._keep: list[str] = [k for k in glossary.get("keep", []) if len(k) >= 4]
        self._preferred: dict[str, dict[str, str]] = glossary.get("preferred", {})

    @property
    def available(self) -> bool:
        return self._client is not None

    def supports(self, lang: str) -> bool:
        return lang in LANG_NAMES

    def translate(self, advisory: dict[str, Any], lang: str) -> dict[str, Any]:
        """Returns the advisory in ``lang`` (camelCase wire dict), or unchanged English if that is not possible."""
        if lang == "en" or not self.supports(lang):
            return advisory
        items = collect(advisory)
        sources = sorted({s for _, s in items})
        done: dict[str, str] = {}
        todo: list[str] = []
        for s in sources:
            cached = self._cache.get(lang, s)
            if cached is not None:
                done[s] = cached
            else:
                todo.append(s)
        if todo and self._client is not None:
            done.update(self._translate_batches(todo, lang))
        translated = sum(1 for s in sources if s in done)
        if not sources or translated / len(sources) < MIN_SHARE_TRANSLATED:
            return advisory  # served in English, contentLang stays 'en'
        out = copy.deepcopy(advisory)
        for path, s in items:
            if s in done:
                _set(out, path, done[s])
        out["contentLang"] = lang
        out["machineTranslated"] = True
        return out

    def translate_texts(self, lines: list[str], lang: str) -> list[str]:
        """Translate loose sentences (for the WhatsApp message). Sentences that fail a check stay English."""
        if lang == "en" or not self.supports(lang) or not lines:
            return lines
        fixed = {"steps": [{"detail": line} for line in lines]}
        done = self.translate(fixed, lang)
        return [s["detail"] for s in done["steps"]]

    # -- internals

    def _keep_terms(self, source_texts: list[str]) -> list[str]:
        joined = " ".join(source_texts).lower()
        return [k for k in self._keep if k.lower() in joined]

    def _prompt(self, batch: dict[str, str], lang: str) -> str:
        joined = " ".join(batch.values()).lower()
        prefer = {en: tr[lang] for en, tr in self._preferred.items() if lang in tr and en.lower() in joined}
        glossary = ""
        if prefer:
            glossary = "Use these words that farmers use: " + json.dumps(prefer, ensure_ascii=False) + "\n"
        return (
            f"You translate farm advice for Indian farmers from English into {LANG_NAMES[lang]}.\n"
            "Translate every value of the JSON object below. Rules:\n"
            "- Keep every number exactly as written, with the same digits (0-9), and keep units such as g, kg, ml, L, %, °C and the rupee sign.\n"
            "- Keep chemical, product and brand names and abbreviations (for example Mancozeb, Trichoderma, NSKE, PHI, pH, EC, KVK, WP) in English letters.\n"
            "- Do not add, remove, soften or change any advice, warning, quantity or number of days.\n"
            "- Use short, simple, spoken words that a village farmer understands, not formal or literary words.\n"
            f"{glossary}"
            "- Return only a JSON object with exactly the same keys and the translated values.\n\n"
            + json.dumps(batch, ensure_ascii=False)
        )

    def _translate_batches(self, todo: list[str], lang: str) -> dict[str, str]:
        good: dict[str, str] = {}
        batches: list[list[str]] = [[]]
        size = 0
        for s in todo:
            if batches[-1] and (len(batches[-1]) >= BATCH_ITEMS or size + len(s) > BATCH_CHARS):
                batches.append([])
                size = 0
            batches[-1].append(s)
            size += len(s)
        def run(batch: list[str]) -> dict[str, str]:
            keyed = {str(i): s for i, s in enumerate(batch)}
            try:
                result = self._client.generate_json(self._prompt(keyed, lang))  # type: ignore[union-attr]
            except Exception as exc:  # network, quota, bad JSON: serve English, never break the advice
                log.warning("translation to %s failed: %s", lang, type(exc).__name__)
                return {}
            accepted: dict[str, str] = {}
            terms = self._keep_terms(batch)
            for i, source in keyed.items():
                reason = check(source, result.get(i), lang, terms)
                if reason is None:
                    accepted[source] = result[i].strip()
                else:
                    log.info("translation rejected (%s): %.60s", reason, source)
            return accepted

        with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
            for accepted in pool.map(run, batches):
                good.update(accepted)
        self._cache.put_many(lang, good)
        return good


def build_translator(settings: Any) -> AdvisoryTranslator:
    """The translator the API uses. Without a key (or with CROPWISE_TRANSLATE=off) it only serves the cache."""
    glossary: dict[str, Any] = {}
    path = Path(__file__).resolve().parents[3] / "tools" / "i18n" / "glossary.json"
    try:
        glossary = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("glossary not found at %s; names are not protected", path)
    client = None
    if settings.translate != "off" and settings.gemini_api_key:
        client = GeminiClient(settings.gemini_api_key, settings.gemini_model)
    return AdvisoryTranslator(client, TranslationCache(settings.translations_dir), glossary)
