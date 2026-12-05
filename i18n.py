"""
i18n.py - the interface of CalcWise in English, Russian and French (version 1.2).

The pages are written in English. After a page is made, every piece of visible text (and the
placeholder / title / alt texts) is looked up in translations/<lang>.json and replaced.
Text that is not in the catalog (names, amounts, account numbers) stays as it is.

A catalog entry is either exact            "Fund Transfer": "Перевод средств"
or a pattern with numbered gaps            "Request {0} for {1} was sent ...": "Заявка {0} на {1} отправлена ..."
The text that fills a gap is translated too when the catalog knows it (e.g. "{0} · CalcWise").

The pages are translated on the server. The JavaScript of the calculators gets the same catalog
(window.I18N) and translates its labels with T("...").
"""

import html
import json
import os
import re
from functools import lru_cache

from flask import g, has_request_context

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG_DIR = os.path.join(HERE, "translations")
SKIP_TAGS = {"script", "style", "textarea", "code", "pre"}
TEXT_ATTRS = ("placeholder", "title", "alt", "aria-label", "data-tr")
_TOKEN = re.compile(r"(<!--.*?-->|<[^>]+>)", re.S)
_CODE = re.compile(r"(<script\b.*?</script>|<style\b.*?</style>)", re.S | re.I)
_ATTR = re.compile(r'\b(placeholder|title|alt|aria-label|data-tr)="([^"]*)"')
_BUTTON_VALUE = re.compile(r'(<input\b[^>]*\btype="(?:submit|button)"[^>]*\bvalue=")([^"]*)(")', re.I)


LANGS = ("en", "ru", "fr")


def current_lang():
    return getattr(g, "lang", "en") if has_request_context() else "en"


def T(text, *args):
    """Translate one text of the code; {0}, {1} ... are filled with args after the translation."""
    out = translate_text(text)
    for i, a in enumerate(args):
        out = out.replace("{%d}" % i, str(a))
    return out


@lru_cache(maxsize=None)
def catalog(lang):
    """(exact translations, [(regex, translation)]) of one language."""
    path = os.path.join(CATALOG_DIR, f"{lang}.json")
    if lang == "en" or not os.path.exists(path):
        return {}, []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    exact, patterns = {}, []
    for key, value in data.items():
        if not value:
            continue
        if re.search(r"\{\d\}", key):
            seen = set()

            def hole(m, seen=seen):                       # the same {1} twice: the second must be the same text
                n = m.group(1)
                if n in seen:
                    return f"(?P=g{n})"
                seen.add(n)
                return f"(?P<g{n}>.+?)"
            rx = "^" + re.sub(r"\\\{(\d)\\\}", hole, re.escape(key)) + "$"
            patterns.append((re.compile(rx, re.S), value))
        else:
            exact[key] = value
    patterns.sort(key=lambda p: -len(p[0].pattern))          # longest (most specific) first
    return exact, patterns


_overrides = lambda lang: {}                    # set by the app: translations changed by the staff (version 1.3)


def set_overrides(source):
    global _overrides
    _overrides = source


def translate_text(text, lang=None):
    """Translate one piece of plain text (also used for alerts, emails and PDF statements)."""
    lang = lang or current_lang()
    if lang == "en" or not text or not text.strip():
        return text
    exact, patterns = catalog(lang)
    lead = text[:len(text) - len(text.lstrip())]
    tail = text[len(text.rstrip()):]
    key = " ".join(text.split())
    own = _overrides(lang)
    if key in own:
        return lead + own[key] + tail
    if key in exact:
        return lead + exact[key] + tail
    for rx, value in patterns:
        m = rx.match(key)
        if m:
            out = value
            for name, part in m.groupdict().items():      # a part is shorter than the text: it may be a pattern too
                out = out.replace("{" + name[1:] + "}", own.get(part) or exact.get(part) or translate_text(part, lang))
            return lead + out + tail
    m = _ICON.match(key)                                   # "🇰🇪 Kenya salary tax" -> the icon stays, the words are translated
    if m:
        rest = translate_text(m.group(2), lang)
        if rest != m.group(2):
            return lead + m.group(1) + rest + tail
    return text


_ICON = re.compile(r"^([^\w\s(\[\"'«]+\s+)(.*\w.*)$", re.S)


def _translate_attr(m, lang):
    value = html.unescape(m.group(2))
    return f'{m.group(1)}="{html.escape(translate_text(value, lang), quote=True)}"'


def translate_html(page, lang):
    """Translate the visible text of a whole HTML page."""
    if lang == "en":
        return page
    exact, patterns = catalog(lang)
    if not exact and not patterns and not _overrides(lang):
        return page
    # scripts and styles are copied as they are (a "<" inside JavaScript must not look like a tag)
    pieces = _CODE.split(page)
    return "".join(p if _CODE.fullmatch(p) else _translate_markup(p, lang) for p in pieces)


def _translate_markup(page, lang):
    out, skip = [], None
    for part in _TOKEN.split(page):
        if not part:
            continue
        if part.startswith("<"):
            if part.startswith("<!--"):
                out.append(part)
                continue
            tag = re.match(r"</?\s*([a-zA-Z0-9]+)", part)
            name = tag.group(1).lower() if tag else ""
            if skip:
                if part.startswith("</") and name == skip:
                    skip = None
                out.append(part)
                continue
            if name in SKIP_TAGS and not part.startswith("</") and not part.endswith("/>"):
                skip = name
            if 'translate="no"' in part and not part.startswith("</") and name not in ("input", "img", "br"):
                skip = name                                         # e.g. <span translate="no">
            part = _ATTR.sub(lambda m: _translate_attr(m, lang), part)
            part = _BUTTON_VALUE.sub(lambda m: m.group(1) + html.escape(
                translate_text(html.unescape(m.group(2)), lang), quote=True) + m.group(3), part)
            out.append(part)
        elif skip:
            out.append(part)
        else:
            plain = html.unescape(part)
            done = translate_text(plain, lang)
            out.append(part if done == plain else html.escape(done, quote=False))
    return "".join(out)


@lru_cache(maxsize=None)
def js_catalog(lang):
    """The exact texts for the JavaScript (as one JSON string, cached)."""
    path = os.path.join(CATALOG_DIR, f"{lang}.json")             # exact texts and {0} patterns - T() in app.js fills the gaps
    if lang == "en" or not os.path.exists(path):
        return "{}"
    with open(path, encoding="utf-8") as f:
        data = {k: v for k, v in json.load(f).items() if v}
    data.update(_overrides(lang))
    return json.dumps(data, ensure_ascii=False)


# ------------------------------------------------------------------ names of currencies and countries (version 1.3)
@lru_cache(maxsize=4096)
def currency_name(code, lang="en"):
    """'Rwandan franc' -> 'руандийский франк' / 'franc rwandais' (Unicode CLDR data of Babel)."""
    from currencies import CURRENCY_LIST
    english = next((c["name"] for c in CURRENCY_LIST if c["code"] == code), code)
    if lang == "en":
        return english
    try:
        from babel.numbers import get_currency_name
        name = get_currency_name(code, locale=lang)
    except Exception:
        return english
    return name if name and name != code else english


@lru_cache(maxsize=4096)
def country_name(iso2, english, lang="en"):
    if lang == "en":
        return english
    try:
        from babel import Locale
        return Locale.parse(lang).territories.get(iso2.upper(), english)
    except Exception:
        return english
