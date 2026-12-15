"""
sections.py - how CalcWise is organised (version 1.6, redesign)

CalcWise is one website. Every service belongs to exactly one section, so nothing is listed in two places:

    Save & invest · Loans & home · Budget & spending · Tax · Markets & currency · QR codes & scanning
    Events & tickets · Tools & learning

The same list makes the main menu, the home page, the section pages (/services/<slug>), the page of all services
(/services, with search), the bar of the current section on every page, the footer and the sitemap.
A service is shown only when it is switched on (visible calculator, part switched on in the settings, QR kinds left).
"""

# a service: key, icon, title, short text, endpoint, url values, needs, group (only inside Tools & learning), words for search
#   needs: ("calc", kind) | ("part", code) | ("qr",) | None
SECTIONS = [
    {"slug": "save", "icon": "💰", "title": "Save & invest", "color": "#10b981", "menu": "money",
     "intro": "Watch your money grow: investments with the real ups and downs, savings goals, retirement and inflation.",
     "items": [
         ("investment", "📈", "Investment", "How much your money can grow, with the range of what could happen.", "calculator", {"kind": "investment"}, ("calc", "investment"), None, "compound interest grow invest monte carlo"),
         ("savings-goal", "🎯", "Savings goal", "How much to put aside each month to reach a goal, and track it.", "calculator", {"kind": "savings-goal"}, ("calc", "savings-goal"), None, "goal save target"),
         ("retirement", "🏖️", "Retirement", "How much you will have when you stop working, and for how long.", "calculator", {"kind": "retirement"}, ("calc", "retirement"), None, "pension retire"),
         ("inflation", "🎈", "Inflation", "What money will be worth in the future, or was worth in the past.", "calculator", {"kind": "inflation"}, ("calc", "inflation"), None, "prices value"),
         ("compare", "⚖️", "Compare two plans", "Two loans, savings plans or investments side by side.", "compare_page", {}, None, None, "compare two side by side"),
         ("what-if", "🔀", "What if?", "Change one value step by step and see what moves.", "what_if", {}, None, None, "what if change one value"),
     ]},
    {"slug": "loans", "icon": "🏠", "title": "Loans & home", "color": "#0ea5e9", "menu": "money",
     "intro": "Borrow with open eyes: monthly payments, the real cost of a loan, paying debts off faster and buying or renting a home.",
     "items": [
         ("bond", "🏠", "Home loan", "Monthly repayment and total interest of a mortgage (bond).", "calculator", {"kind": "bond"}, ("calc", "bond"), None, "mortgage bond house"),
         ("loan", "🚗", "Personal & car loan", "EMI, fees and the real yearly cost (APR) of a loan.", "calculator", {"kind": "loan"}, ("calc", "loan"), None, "emi car personal apr"),
         ("debt-payoff", "⛓️", "Debt payoff", "Snowball or avalanche: which debt first, and when you are free.", "calculator", {"kind": "debt-payoff"}, ("calc", "debt-payoff"), None, "debt snowball avalanche card"),
         ("rent-vs-buy", "🔑", "Rent or buy", "Are you richer buying a home or renting and investing the rest?", "calculator", {"kind": "rent-vs-buy"}, ("calc", "rent-vs-buy"), None, "rent buy house"),
         ("home-price", "🏡", "Home price from nearby sales", "A fair price from real sales of similar homes, for rent or buy.", "tool", {"slug": "home-price"}, ("part", "tools"), None, "house price value sales estimate"),
     ]},
    {"slug": "budget", "icon": "👛", "title": "Budget & spending", "color": "#16a34a", "menu": "money",
     "intro": "Plan your month with the 50/30/20 rule, then follow what you really spend, also from photos of receipts.",
     "items": [
         ("money", "👛", "Money tracker", "Write down what you spend or scan the receipt; each month against your plan.", "money_page", {}, ("part", "money"), None, "expense spending tracker receipt month"),
         ("budget", "🧮", "Budget planner (50/30/20)", "Needs, wants and savings: does your month work?", "calculator", {"kind": "budget"}, ("calc", "budget"), None, "budget 50 30 20 needs wants"),
         ("split-bill", "🍽️", "Split a bill", "A shared bill with a tip, equally or by shares, to the cent.", "tool", {"slug": "split-bill"}, ("part", "tools"), None, "bill tip restaurant split share"),
         ("break-even", "🏪", "Break-even for a small shop", "How many units you must sell to cover your costs.", "tool", {"slug": "break-even"}, ("part", "tools"), None, "business shop profit units"),
     ]},
    {"slug": "tax", "icon": "🧾", "title": "Tax", "color": "#f97316", "menu": "money",
     "intro": "Salary tax for seven countries, from gross to net and back, and VAT or GST in any price.",
     "items": [
         ("tax-rw", "🇷🇼", "Rwanda salary tax", "PAYE, pension, maternity and CBHI.", "calculator", {"kind": "tax-rw"}, ("calc", "tax-rw"), None, "paye rwanda rra salary"),
         ("tax-ru", "🇷🇺", "Russia income tax", "NDFL with the progressive scale.", "calculator", {"kind": "tax-ru"}, ("calc", "tax-ru"), None, "ndfl russia ндфл salary"),
         ("tax-ke", "🇰🇪", "Kenya salary tax", "PAYE, NSSF, SHIF and the housing levy.", "calculator", {"kind": "tax-ke"}, ("calc", "tax-ke"), None, "paye kenya kra salary"),
         ("tax-ug", "🇺🇬", "Uganda salary tax", "PAYE and NSSF.", "calculator", {"kind": "tax-ug"}, ("calc", "tax-ug"), None, "paye uganda ura salary"),
         ("tax-tz", "🇹🇿", "Tanzania salary tax", "PAYE with NSSF, SDL and WCF.", "calculator", {"kind": "tax-tz"}, ("calc", "tax-tz"), None, "paye tanzania tra salary"),
         ("tax-ng", "🇳🇬", "Nigeria salary tax", "Nigeria Tax Act 2025 with pension and rent relief.", "calculator", {"kind": "tax-ng"}, ("calc", "tax-ng"), None, "paye nigeria salary"),
         ("tax-in", "🇮🇳", "India income tax", "New and old regime, surcharge and cess.", "calculator", {"kind": "tax-in"}, ("calc", "tax-in"), None, "india income tax regime"),
         ("vat", "🧾", "VAT / GST", "Add or take out VAT or GST from any price.", "calculator", {"kind": "vat"}, ("calc", "vat"), None, "vat gst sales tax"),
     ]},
    {"slug": "markets", "icon": "📈", "title": "Markets & currency", "color": "#2563eb", "menu": "markets",
     "intro": "Exchange rates for every currency, crypto and share prices with simple learning models, and official money news.",
     "items": [
         ("converter", "💱", "Currency converter", "Near-live rates for every currency, with history charts.", "converter", {}, None, None, "currency exchange rate convert"),
         ("markets", "📊", "Prices & watch list", "Crypto and share prices, charts and four learning models.", "markets_page", {}, ("part", "markets"), None, "crypto bitcoin shares stock price chart"),
         ("news", "📰", "Money news", "Headlines of the Federal Reserve and the ECB with a mood score.", "markets_news", {}, ("part", "markets"), None, "news fed ecb central bank"),
     ]},
    {"slug": "qr", "icon": "🔳", "title": "QR codes & scanning", "color": "#8b5cf6", "menu": "qr",
     "intro": "Make QR codes of 37 kinds, read any QR code or barcode with the camera, and scan documents and receipts into a PDF.",
     "items": [
         ("qr", "🔳", "Make a QR code", "Links, contacts, Wi-Fi, payments ... with colours and a logo.", "qr_page", {}, ("qr",), None, "qr code maker create"),
         ("qr-read", "📷", "Read a QR code or barcode", "With the live camera or a photo, inside your browser.", "qr_read", {}, ("part", "scan"), None, "qr read scan barcode camera"),
         ("scan", "📄", "Document & receipt scanner", "Straighten pages, read the text, make one PDF.", "scan", {}, ("part", "scan"), None, "scan document receipt pdf ocr text"),
     ]},
    {"slug": "events", "icon": "🎟️", "title": "Events & tickets", "color": "#db2777", "menu": "events",
     "intro": "Invite guests with QR tickets, give tables and seats, chat with them, and check them in at the door with any phone.",
     "points": ["A ticket with a QR code for every guest", "Answers, tables and seats", "Invitations and table cards as PDF",
                "Chat with the guests", "Door scanner on any phone"],
     "items": [
         ("events", "🎟️", "My events", "Guests, QR tickets, answers, seats, cards and a live count.", "events_page", {}, ("part", "events"), None, "event party wedding tickets guests invitation"),
     ]},
    {"slug": "tools", "icon": "🧰", "title": "Tools & learning", "color": "#6366f1", "menu": "tools",
     "intro": "Maths with every step, everyday calculators, safe passwords and test data, and a computer vision lab to learn with.",
     "items": [
         ("scientific", "🧮", "Scientific calculator", "sin, cos, logs, powers, n!, memory and history.", "scientific", {}, None, "Maths", "scientific calculator sin cos log"),
         ("equations", "🧮", "Linear equations", "Up to 6 equations, every row operation shown.", "tool", {"slug": "equations"}, ("part", "tools"), "Maths", "equations system gauss linear"),
         ("matrix", "🔢", "Matrix inverse", "Inverse and determinant with exact fractions.", "tool", {"slug": "matrix"}, ("part", "tools"), "Maths", "matrix inverse determinant"),
         ("quadratic", "📐", "Quadratic equation", "Real or complex roots and the vertex.", "tool", {"slug": "quadratic"}, ("part", "tools"), "Maths", "quadratic roots parabola"),
         ("words", "✍️", "Amount in words", "For cheques: English, Indian (lakh, crore), Russian, French.", "tool", {"slug": "words"}, ("part", "tools"), "Everyday", "words cheque lakh crore"),
         ("gpa", "🎓", "GPA", "US, Nigerian, Indian and Russian grading.", "tool", {"slug": "gpa"}, ("part", "tools"), "Everyday", "gpa grades university"),
         ("bmi", "⚖️", "BMI", "Body mass index and a healthy weight range.", "tool", {"slug": "bmi"}, ("part", "tools"), "Everyday", "bmi weight health"),
         ("age", "🎂", "Exact age", "Years, months, days and the next birthday.", "tool", {"slug": "age"}, ("part", "tools"), "Everyday", "age birthday date"),
         ("subnet", "🌐", "IPv4 subnets", "Network, broadcast, hosts and smaller subnets.", "tool", {"slug": "subnet"}, ("part", "tools"), "Everyday", "ip subnet network mask"),
         ("generators", "🔐", "Passwords, OTP & test data", "Strong passwords, authenticator codes, test e-mails and numbers.", "generators", {}, None, "Security & test data", "password otp authenticator email phone passport"),
         ("vision", "👁️", "Computer vision lab", "Colours, shapes, faces and measuring with OpenCV.js.", "vision", {}, ("part", "vision"), "Learning", "opencv vision camera image"),
     ]},
]

MENU = [  # top menu: label, the sections inside it
    ("money", "Money"), ("markets", "Markets & currency"), ("qr", "QR & scan"), ("events", "Events"), ("tools", "Tools"),
]

# services that work together: shown as "Works with" links on the page of the first one
RELATED = {
    "budget": [("money", "Follow what you really spend each month in the money tracker")],
    "rent-vs-buy": [("home-price", "Not sure of the price? Estimate it from nearby sales")],
    "converter": [("markets", "Crypto and share prices with charts")],
    "bond": [("compare", "Compare two home loans side by side"), ("rent-vs-buy", "Is buying better than renting?")],
    "loan": [("compare", "Compare two loans side by side"), ("debt-payoff", "Pay several debts off faster")],
    "savings-goal": [("money", "See what you can save from your real spending")],
    "split-bill": [("money", "Write your part in the money tracker")],
    "tax-rw": [("budget", "Plan your net pay with 50/30/20")], "tax-ke": [("budget", "Plan your net pay with 50/30/20")],
    "tax-ug": [("budget", "Plan your net pay with 50/30/20")], "tax-tz": [("budget", "Plan your net pay with 50/30/20")],
    "tax-ng": [("budget", "Plan your net pay with 50/30/20")], "tax-in": [("budget", "Plan your net pay with 50/30/20")],
    "tax-ru": [("budget", "Plan your net pay with 50/30/20")],
    "qr": [("qr-read", "Read a QR code with the camera")],
    "scan": [("money", "Receipts go into the money tracker"), ("qr-read", "To read a QR code, open the QR reader")],
    "scientific": [("equations", "Solve linear equations step by step")],
}

# pages that belong to a service without being its main page
EXTRA = {
    "market_symbol": "markets", "event_admin": "events", "event_public": "events", "ticket": "events", "checkin": "events",
    "compare_page": "compare", "what_if": "what-if", "qr_page": "qr", "qr_read": "qr-read", "generators": "generators",
}


def build(available, url_for):
    """The sections with only the services that are switched on. available(needs) -> bool."""
    out = []
    for s in SECTIONS:
        items = []
        for key, icon, title, text, endpoint, values, needs, group, words in s["items"]:
            if needs and not available(needs):
                continue
            items.append({"key": key, "icon": icon, "title": title, "text": text, "url": url_for(endpoint, **values),
                          "group": group, "words": words, "section": s["slug"]})
        if items:
            groups = []                                   # in the order of the list (Maths first), not sorted
            for it in items:
                if not groups or groups[-1][0] != it["group"]:
                    groups.append((it["group"], []))
                groups[-1][1].append(it)
            out.append({**{k: v for k, v in s.items() if k != "items"}, "items": items, "groups": groups,
                        "url": url_for("section_page", slug=s["slug"])})
    return out


def current(endpoint, view_args, args):
    """(section slug, service key) of the page that is open, or (None, None)."""
    view_args = view_args or {}
    key = None
    if endpoint == "calculator":
        key = view_args.get("kind")
    elif endpoint == "tool":
        key = view_args.get("slug")
    elif endpoint == "scan":
        key = "scan"
    elif endpoint in ("money_page", "markets_page", "vision", "converter", "scientific"):
        key = {"money_page": "money", "markets_page": "markets"}.get(endpoint, endpoint)
    elif endpoint == "markets_news":
        key = "news"
    elif endpoint == "events_page":
        key = "events"
    elif endpoint in EXTRA:
        key = EXTRA[endpoint]
    elif endpoint == "section_page":
        return view_args.get("slug"), None
    if not key:
        return None, None
    for s in SECTIONS:
        if any(it[0] == key for it in s["items"]):
            return s["slug"], key
    return None, None
