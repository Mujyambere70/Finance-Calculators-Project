"""
words.py - an amount of money written in words, the way it is written on a cheque (version 1.6).

Four styles:
    en      international English: 1,234,567.50 -> "one million two hundred thirty-four thousand five hundred
            sixty-seven US dollars and fifty cents only"
    en-IN   Indian English with lakh and crore: 12,34,567 -> "twelve lakh thirty-four thousand five hundred
            sixty-seven rupees only"
    ru      Russian, with the right endings: "Сто двадцать три тысячи рублей 50 копеек"
            (accountants write the kopecks in figures, so this does too)
    fr      French, used in Rwanda next to English: "cent vingt-trois mille francs rwandais"

Only whole numbers up to 999,999,999,999 (and two decimals) are written; bigger amounts give an error.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX = 999_999_999_999

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]

# currency: (English one, English many, cents one, cents many, has cents)
CURRENCIES = {
    "USD": ("US dollar", "US dollars", "cent", "cents", True),
    "EUR": ("euro", "euros", "cent", "cents", True),
    "GBP": ("pound sterling", "pounds sterling", "penny", "pence", True),
    "INR": ("rupee", "rupees", "paisa", "paise", True),
    "RUB": ("rouble", "roubles", "kopeck", "kopecks", True),
    "RWF": ("Rwandan franc", "Rwandan francs", "", "", False),
    "KES": ("Kenyan shilling", "Kenyan shillings", "cent", "cents", True),
    "UGX": ("Ugandan shilling", "Ugandan shillings", "", "", False),
    "TZS": ("Tanzanian shilling", "Tanzanian shillings", "cent", "cents", True),
    "NGN": ("naira", "naira", "kobo", "kobo", True),
}
STYLES = {"en": "English (international)", "en-IN": "English (India: lakh, crore)", "ru": "Русский", "fr": "Français"}


class WordsError(ValueError):
    pass


def split_amount(amount):
    try:
        value = Decimal(str(amount).replace(",", "").replace(" ", "").replace(" ", ""))
    except InvalidOperation:
        raise WordsError("The amount must be a number.")
    if not value.is_finite() or value < 0:
        raise WordsError("The amount must be a number of 0 or more.")
    value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    whole = int(value)
    if whole > MAX:
        raise WordsError("The amount is too big (the limit is 999,999,999,999).")
    return whole, int((value - whole) * 100)


# ------------------------------------------------------------------ English

def _en_below_1000(n):
    words = []
    if n >= 100:
        words += [ONES[n // 100], "hundred"]
        n %= 100
    if n >= 20:
        words.append(TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else ""))
    elif n or not words:
        words.append(ONES[n])
    return " ".join(words)


def english(n):
    """Whole number in international English (billion = 1,000,000,000)."""
    if n == 0:
        return "zero"
    parts = []
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"), (1, "")):
        if n >= size:
            parts.append((_en_below_1000(n // size) + " " + name).strip())
            n %= size
    return " ".join(parts)


def indian(n):
    """Whole number in Indian English: crore (10,000,000), lakh (100,000), thousand, hundred."""
    if n == 0:
        return "zero"
    parts = []
    crore = n // 10 ** 7
    if crore:
        parts.append(indian(crore) + " crore")   # 1,000 crore and more: the crore count is itself written in lakh
        n %= 10 ** 7
    for size, name in ((10 ** 5, "lakh"), (1000, "thousand"), (1, "")):
        if n >= size:
            parts.append((_en_below_1000(n // size) + " " + name).strip())
            n %= size
    return " ".join(parts)


def indian_digits(n):
    """12345678 -> '1,23,45,678' (the Indian way of putting commas)."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def english_amount(amount, currency, indian_style=False):
    whole, cents = split_amount(amount)
    one, many, c_one, c_many, has_cents = CURRENCIES.get(currency, (currency, currency, "cent", "cents", True))
    text = (indian if indian_style else english)(whole) + " " + (one if whole == 1 else many)
    if cents and has_cents:
        text += " and " + english(cents) + " " + (c_one if cents == 1 else c_many)
    elif cents:
        text += f" and {cents:02d}/100"
    return text[0].upper() + text[1:] + " only"


# ------------------------------------------------------------------ Russian

RU_ONES_M = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
RU_ONES_F = ["", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
RU_TEENS = ["десять", "одиннадцать", "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать",
            "семнадцать", "восемнадцать", "девятнадцать"]
RU_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"]
RU_HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"]
RU_UNITS = {"RUB": (("рубль", "рубля", "рублей"), ("копейка", "копейки", "копеек")),
            "USD": (("доллар США", "доллара США", "долларов США"), ("цент", "цента", "центов")),
            "EUR": (("евро", "евро", "евро"), ("цент", "цента", "центов")),
            "RWF": (("руандийский франк", "руандийских франка", "руандийских франков"), None),
            "INR": (("индийская рупия", "индийские рупии", "индийских рупий"), ("пайса", "пайсы", "пайс"))}
RU_FEMININE = {"INR"}


def ru_form(n, forms):
    """The right Russian ending after a number: 1 рубль, 2 рубля, 5 рублей, 11 рублей, 21 рубль."""
    n = abs(n) % 100
    if 11 <= n <= 19:
        return forms[2]
    n %= 10
    return forms[0] if n == 1 else forms[1] if 2 <= n <= 4 else forms[2]


def _ru_below_1000(n, feminine):
    words = [RU_HUNDREDS[n // 100]]
    n %= 100
    if 10 <= n <= 19:
        words.append(RU_TEENS[n - 10])
    else:
        words += [RU_TENS[n // 10], (RU_ONES_F if feminine else RU_ONES_M)[n % 10]]
    return " ".join(w for w in words if w)


def russian(n, feminine=False):
    if n == 0:
        return "ноль"
    parts = []
    for size, forms, fem in ((10 ** 9, ("миллиард", "миллиарда", "миллиардов"), False),
                             (10 ** 6, ("миллион", "миллиона", "миллионов"), False),
                             (1000, ("тысяча", "тысячи", "тысяч"), True)):
        if n >= size:
            k = n // size
            parts.append(_ru_below_1000(k, fem) + " " + ru_form(k, forms))
            n %= size
    if n:
        parts.append(_ru_below_1000(n, feminine))
    return " ".join(parts)


def russian_amount(amount, currency):
    whole, cents = split_amount(amount)
    units, sub = RU_UNITS.get(currency, ((currency,) * 3, None))
    text = russian(whole, currency in RU_FEMININE) + " " + ru_form(whole, units)
    if sub:
        text += f" {cents:02d} " + ru_form(cents, sub)
    elif cents:
        text += f" {cents:02d}/100"
    return text[0].upper() + text[1:]


# ------------------------------------------------------------------ French

FR_ONES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze",
           "treize", "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
FR_TENS = ["", "", "vingt", "trente", "quarante", "cinquante", "soixante"]
FR_UNITS = {"RWF": ("franc rwandais", "francs rwandais", None), "EUR": ("euro", "euros", ("centime", "centimes")),
            "USD": ("dollar américain", "dollars américains", ("cent", "cents")),
            "INR": ("roupie indienne", "roupies indiennes", ("paisa", "paise"))}


def _fr_below_100(n):
    if n < 20:
        return FR_ONES[n]
    if n < 70:
        t, u = divmod(n, 10)
        return FR_TENS[t] + ("" if u == 0 else " et un" if u == 1 else "-" + FR_ONES[u])
    if n < 80:                                   # 70-79: soixante-dix, soixante et onze, soixante-douze ...
        return "soixante" + (" et onze" if n == 71 else "-" + FR_ONES[n - 60])
    if n == 80:
        return "quatre-vingts"
    return "quatre-vingt-" + FR_ONES[n - 80]     # 81-99: quatre-vingt-un ... quatre-vingt-dix-neuf


def _fr_below_1000(n, last=True):
    """`last`: the number ends here (cents and quatre-vingts take an s only at the very end)."""
    h, rest = divmod(n, 100)
    words = []
    if h:
        words.append("cent" if h == 1 else FR_ONES[h] + " cent" + ("s" if rest == 0 and last else ""))
    if rest:
        w = _fr_below_100(rest)
        if not last and w == "quatre-vingts":
            w = "quatre-vingt"
        words.append(w)
    return " ".join(words)


def french(n):
    if n == 0:
        return "zéro"
    parts = []
    for size, one, many in ((10 ** 9, "milliard", "milliards"), (10 ** 6, "million", "millions")):
        if n >= size:
            k = n // size
            parts.append(_fr_below_1000(k) + " " + (one if k == 1 else many))
            n %= size
    if n >= 1000:
        k = n // 1000
        parts.append("mille" if k == 1 else _fr_below_1000(k, last=False) + " mille")
        n %= 1000
    if n:
        parts.append(_fr_below_1000(n))
    return " ".join(parts)


def french_amount(amount, currency):
    whole, cents = split_amount(amount)
    one, many, sub = FR_UNITS.get(currency, (currency, currency, None))
    millions = whole and whole % 10 ** 6 == 0          # "un million d'euros"
    text = french(whole) + (" d'" if millions and many[0] in "aeiou" else " de " if millions else " ") + \
        (one if whole <= 1 else many)
    if cents and sub:
        text += " et " + french(cents) + " " + (sub[0] if cents == 1 else sub[1])
    elif cents:
        text += f" et {cents:02d}/100"
    return text[0].upper() + text[1:]


# ------------------------------------------------------------------ one entry point

def amount_in_words(amount, currency="USD", style="en"):
    """{'words', 'figures', 'style', 'currency'} - figures are written the local way (Indian commas for en-IN)."""
    whole, cents = split_amount(amount)
    if style == "en-IN":
        words, figures = english_amount(amount, currency, indian_style=True), indian_digits(whole)
    elif style == "ru":
        words, figures = russian_amount(amount, currency), f"{whole:,}".replace(",", " ")
    elif style == "fr":
        words, figures = french_amount(amount, currency), f"{whole:,}".replace(",", " ")
    elif style == "en":
        words, figures = english_amount(amount, currency), f"{whole:,}"
    else:
        raise WordsError("Unknown style.")
    sep = "," if style in ("ru", "fr") else "."
    return {"words": words, "figures": figures + (f"{sep}{cents:02d}" if cents else ""), "style": style,
            "currency": currency}
