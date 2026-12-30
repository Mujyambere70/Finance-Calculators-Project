"""
api.py - the public API of CalcWise, API version 1 (/api/v1, new in CalcWise 1.2).

Other programs (a bank website, a spreadsheet, a mobile app) can use the same maths as the website:

    GET  /api/v1/calculators            every calculator and its fields
    POST /api/v1/calc/<kind>            JSON body with the fields  ->  the full result
    GET  /api/v1/tax/<RW|RU|KE|UG|IN|TZ|NG>?amount=    income tax in one line
    GET  /api/v1/rates                  today's exchange rates (base USD)
    GET  /api/openapi.json              the description of all this (OpenAPI 3.0) - see /developers

No key is needed. Every network may make 120 calls a minute; after that the answer is 429.
Version 1.4 (CalcWise 1.4): with a free developer key from "My account" (header X-API-Key: cw_...) a program may make
600 calls a minute (the administrator can change both numbers); the calls of each key are counted.
The API keeps nothing: calculations sent here are not saved.
"""

from flask import jsonify, request

import i18n
from forms import SUMMARY

from i18n import T
from rates import RatesUnavailable

VERSION = "1.1"


def register(app, store, calcs, run, fx):

    def cors(resp):
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        return resp

    def lang_arg():
        """Version 1.5: ?lang=ru or fr translates titles, labels, sentences and messages (for widget.js)."""
        lang = request.args.get("lang", "en")
        return lang if lang in ("en", "ru", "fr") else "en"

    def public(c, lang="en"):
        tr = lambda t: i18n.translate_text(t, lang) if isinstance(t, str) else t
        return {"kind": c["kind"], "title": tr(c["title"]), "short": tr(c["short"]), "color": c.get("color"),
                "fields": [{k: (tr(f.get(k)) if k in ("label", "help") else f.get(k))
                            for k in ("name", "label", "type", "default", "min", "max", "help") if f.get(k) is not None}
                           | ({"options": [o[0] for o in f["options"]], "option_labels": [tr(o[1]) for o in f["options"]]}
                              if f.get("options") else {})
                           for f in c["fields"]]}

    @app.route("/api/v1/calculators")
    def api_v1_list():
        lang = lang_arg()
        out = [public(dict(c, kind=k), lang) for k, c in calcs().items() if not c["hidden"]]
        labels = {k: [i18n.translate_text(v[0], lang), v[1]] for k, v in SUMMARY.items()}
        return cors(jsonify(version=VERSION, calculators=out, labels=labels))

    @app.route("/api/v1/calc/<kind>", methods=["POST", "OPTIONS"])
    def api_v1_calc(kind):
        if request.method == "OPTIONS":
            return cors(app.response_class(status=204))
        all_c = calcs()
        if kind not in all_c or all_c[kind]["hidden"]:
            return cors(jsonify(error=T("Unknown calculator."))), 404
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return cors(jsonify(error=T("Please send the fields as a JSON object."))), 400
        result, errors = run(kind, data)
        lang = lang_arg()
        if errors:
            return cors(jsonify(errors={k: i18n.translate_text(v, lang) for k, v in errors.items()})), 400
        store.count_use("api")
        if lang != "en" and isinstance(result.get("sentence"), str):
            result = dict(result, sentence=i18n.translate_text(result["sentence"], lang))
        return cors(jsonify(result))

    @app.route("/api/v1/tax/<country>")
    def api_v1_tax(country):
        kind = "tax-" + country.lower()
        if kind not in calcs() or calcs()[kind]["hidden"]:
            return cors(jsonify(error=T("Unknown tax table."))), 404
        result, errors = run(kind, {k: request.args[k] for k in ("amount", "amount_type", "period", "allowances", "benefits",
                                                                  "rent", "own_deductions", "regime", "payroll_year") if request.args.get(k)})
        if errors:
            return cors(jsonify(errors=errors)), 400
        store.count_use("api")
        return cors(jsonify(summary=result["summary"], schedule=result["schedule"],
                            contributions=result["contributions"], table=result["table"]))

    @app.route("/api/v1/rates")
    def api_v1_rates():
        try:
            data = fx.latest()
        except RatesUnavailable:
            return cors(jsonify(error=T("Live rates are not available right now."))), 503
        return cors(jsonify(base=data.get("base", "USD"), rates=data["rates"], updated=data.get("updated_at"),
                            sources=[s["name"] for s in data.get("sources", [])], stale=data.get("stale", False)))

    @app.route("/api/openapi.json")
    def openapi():
        kinds = [k for k, c in calcs().items() if not c["hidden"]]
        err = {"description": "Wrong input", "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Errors"}}}}
        spec = {
            "openapi": "3.0.3",
            "info": {"title": "CalcWise API", "version": VERSION,
                     "description": "The maths of CalcWise for other programs. Without a key: 120 calls a minute per network. "
                                    "With a free developer key (header X-API-Key, from My account): 600 calls a minute. "
                                    "Results are estimates for planning - not financial advice."},
            "servers": [{"url": request.host_url.rstrip("/")}],
            "paths": {
                "/api/v1/calculators": {"get": {"summary": "List the calculators and their fields",
                                                "responses": {"200": {"description": "The calculators"}}}},
                "/api/v1/calc/{kind}": {"post": {
                    "summary": "Run one calculator",
                    "parameters": [{"name": "kind", "in": "path", "required": True, "schema": {"type": "string", "enum": kinds}}],
                    "requestBody": {"required": True, "content": {"application/json": {
                        "schema": {"type": "object", "additionalProperties": True},
                        "example": {"amount": 5000000, "rate": 16, "months": 36, "fee": 1.5}}}},
                    "responses": {"200": {"description": "summary, sentence, schedule and chart data"}, "400": err,
                                  "429": {"description": "Too many requests"}}}},
                "/api/v1/tax/{country}": {"get": {
                    "summary": "Income tax for Rwanda (RW), Russia (RU), Kenya (KE), Uganda (UG), India (IN), Tanzania (TZ) or Nigeria (NG)",
                    "parameters": [
                        {"name": "country", "in": "path", "required": True, "schema": {"type": "string", "enum": sorted(k[4:].upper() for k in kinds if k.startswith("tax-"))}},
                        {"name": "amount", "in": "query", "required": True, "schema": {"type": "number"}},
                        {"name": "amount_type", "in": "query", "schema": {"type": "string", "enum": ["gross", "net"]}},
                        {"name": "period", "in": "query", "schema": {"type": "string", "enum": ["month", "year"]}},
                        {"name": "payroll_year", "in": "query", "schema": {"type": "string", "enum": ["current", "2025", "2026", "2027", "2028", "2029", "2030"]}, "description": "Rwanda only; default is the current year in Rwanda."},
                        {"name": "allowances", "in": "query", "schema": {"type": "number"}},
                        {"name": "benefits", "in": "query", "schema": {"type": "number"}},
                        {"name": "rent", "in": "query", "schema": {"type": "number"}, "description": "Nigeria: rent paid"},
                        {"name": "regime", "in": "query", "schema": {"type": "string", "enum": ["new", "old"]}, "description": "India"},
                        {"name": "own_deductions", "in": "query", "schema": {"type": "number"}, "description": "India old regime"}],
                    "responses": {"200": {"description": "Tax, net salary and the band schedule"}, "400": err}}},
                "/api/v1/rates": {"get": {"summary": "Exchange rates of today, base USD",
                                          "responses": {"200": {"description": "rates"}, "503": {"description": "No source answered"}}}},
            },
            "components": {"schemas": {"Errors": {"type": "object", "properties": {
                "errors": {"type": "object", "additionalProperties": {"type": "string"}}}}},
                "securitySchemes": {"ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}},
            "security": [{}, {"ApiKey": []}],
        }
        return cors(jsonify(spec))
