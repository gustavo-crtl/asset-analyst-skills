"""Price chart of one asset, optionally against another, as one HTML file.

The page is self-contained: the data goes in as JSON and a small script draws
an SVG, so it opens offline with a double click and needs no packages.

The "with dividends" line is a backward-adjusted price: dividends are
reinvested at the close of each ex-date, and the series is scaled so its last
point equals today's price. Over any window, its change is the same total
return the analysis reports (`total_return_*`). It uses the dividend series
completed with the B3 list, not Yahoo's `adjclose`.
"""

from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path
from typing import Any

from . import classify as kinds
from . import indicators
from .analysis import DISCLAIMER
from .net import SourceError

CHART_RANGE = "5y"
PERIODS = (("1m", 30), ("6m", 182), ("1y", 365), ("2y", 730), ("5y", 1826))
START_SLACK_DAYS = 7

LABELS = {
    "pt": {
        "locale": "pt-BR",
        "periods": {"1m": "1m", "6m": "6m", "1y": "1a", "2y": "2a", "5y": "5a"},
        "price": "Preço",
        "adjusted": "Com dividendos",
        "sma200": "Média de 200 dias",
        "dividend": "Dividendo",
        "base100": "Base 100 no início do período",
        "change": "Variação no período",
        "since": "desde",
        "adjusted_note": (
            "Com dividendos: preço ajustado com os proventos reinvestidos no fechamento da data ex; "
            "o último ponto é igual ao preço atual."
        ),
        "source": "Fonte",
        "generated": "Gerado em",
        "disclaimer": (
            "Análise educacional com dados públicos. Não é recomendação de investimento "
            "e não substitui um profissional credenciado (Resolução CVM 20)."
        ),
    },
    "en": {
        "locale": "en-US",
        "periods": {"1m": "1M", "6m": "6M", "1y": "1Y", "2y": "2Y", "5y": "5Y"},
        "price": "Price",
        "adjusted": "With dividends",
        "sma200": "200-day average",
        "dividend": "Dividend",
        "base100": "Base 100 at the start of the period",
        "change": "Change in the period",
        "since": "since",
        "adjusted_note": (
            "With dividends: price adjusted with payouts reinvested at the ex-date close; "
            "the last point equals today's price."
        ),
        "source": "Source",
        "generated": "Generated on",
        "disclaimer": DISCLAIMER,
    },
}


def adjusted_closes(prices: list[dict], dividends: list[dict]) -> list[float]:
    """Closes adjusted for dividends reinvested at the ex-date close.

    A payment dated on a day without trading counts from the next session.
    Payments on or before the first session are already in the starting price.
    """
    if not prices:
        return []
    first = prices[0]["date"]
    pending = sorted((event for event in dividends if event["date"] > first), key=lambda event: event["date"])
    shares, cumulative, cursor = 1.0, [], 0
    for point in prices:
        while cursor < len(pending) and pending[cursor]["date"] <= point["date"]:
            day = indicators._date(pending[cursor]["date"])
            close = indicators.close_on_or_before(prices, day)
            if close:
                shares *= 1 + pending[cursor]["amount"] / close
            cursor += 1
        cumulative.append(shares)
    last = cumulative[-1]
    return [point["close"] * factor / last for point, factor in zip(prices, cumulative)]


def period_returns(prices: list[dict], adjusted: list[float] | None) -> dict[str, dict]:
    """Price change and change with dividends over each chart period.

    A period longer than the history gets None, not the change since listing.
    Yahoo's "5y" answer starts a day or two after five calendar years back,
    so a start up to START_SLACK_DAYS before the first session still counts.
    """
    end = indicators._date(prices[-1]["date"])
    first = indicators._date(prices[0]["date"])
    result = {}
    for key, days in PERIODS:
        start = end - dt.timedelta(days=days)
        if first - dt.timedelta(days=START_SLACK_DAYS) <= start < first:
            start = first
        index = _index_on_or_before(prices, start) if start >= first else None
        if index is None:
            result[key] = {"price": None, "with_dividends": None}
            continue
        price = prices[-1]["close"] / prices[index]["close"] - 1
        with_dividends = adjusted[-1] / adjusted[index] - 1 if adjusted else None
        result[key] = {"price": price, "with_dividends": with_dividends}
    return result


def _index_on_or_before(prices: list[dict], day: dt.date) -> int | None:
    text = day.isoformat()
    found = None
    for index, point in enumerate(prices):
        if point["date"] > text:
            break
        found = index
    return found


def asset_series(ticker: str, sources, warnings: list[str]) -> dict[str, Any]:
    """Five years of closes, the dividend series and the adjusted closes."""
    found = kinds.classify(ticker, sources.yahoo, sources.cvm)
    market = sources.yahoo.chart(found.yahoo_symbol, range_=CHART_RANGE)
    prices = market.get("prices") or []
    if not prices:
        raise SourceError("Yahoo Finance", f"no price history for {found.ticker}")

    b3 = None
    if found.asset_type in (kinds.BR_STOCK, kinds.FII):
        fetch_b3 = sources.b3.fii_dividends if found.asset_type == kinds.FII else sources.b3.stock_dividends
        try:
            b3 = fetch_b3(found.ticker)
        except SourceError as error:
            warnings.append(f"{found.ticker}: {error}")
    events, added = indicators.merge_b3_dividends(market.get("dividends") or [], b3, prices[-1]["date"])
    crypto = found.asset_type == kinds.CRYPTO
    adjusted = None if crypto else adjusted_closes(prices, events)

    name = found.name
    if not name and found.asset_type == kinds.FII:
        try:
            name = (sources.cvm.report(found.ticker) or {}).get("name")
        except SourceError:
            name = None
    sources_used = [{"data": "prices and dividends", "source": market.get("source", "Yahoo Finance"),
                     "date": prices[-1]["date"]}]
    if b3:
        sources_used.append({"data": "missing payments", "source": b3.get("source", "B3"), "date": b3.get("as_of")})
    return {
        "ticker": found.ticker,
        "name": name,
        "asset_type": found.asset_type,
        "currency": market.get("currency"),
        "prices": prices,
        "adjusted": adjusted,
        "dividends": [event for event in events if event["date"] >= prices[0]["date"]],
        "added_from_b3": added,
        "returns": period_returns(prices, adjusted),
        "sources": sources_used,
    }


def _page_series(series: dict) -> dict[str, Any]:
    """The compact form embedded in the page."""
    return {
        "ticker": series["ticker"],
        "name": series["name"],
        "currency": series["currency"],
        "dates": [point["date"] for point in series["prices"]],
        "close": [round(point["close"], 6) for point in series["prices"]],
        "adj": [round(value, 6) for value in series["adjusted"]] if series["adjusted"] else None,
        "divs": [{"date": event["date"], "amount": round(event["amount"], 6)} for event in series["dividends"]],
    }


def render_html(main: dict, versus: dict | None, lang: str = "pt", today: dt.date | None = None) -> str:
    labels = LABELS.get(lang, LABELS["pt"])
    payload = {
        "text": labels,
        "generated": (today or dt.date.today()).isoformat(),
        "a": _page_series(main),
        "b": _page_series(versus) if versus else None,
        "sources": sorted({item["source"] for item in main["sources"] + (versus or {}).get("sources", [])}),
    }
    # "<" never appears raw inside the script tag, so no value can close it.
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    title = main["ticker"] + (f" vs {versus['ticker']}" if versus else "")
    return (
        PAGE.replace("__LANG__", "pt-BR" if lang == "pt" else "en")
        .replace("__TITLE__", html.escape(title))
        .replace("__DATA__", data)
    )


def _summary(series: dict) -> dict[str, Any]:
    prices = series["prices"]
    return {
        "ticker": series["ticker"],
        "name": series["name"],
        "asset_type": series["asset_type"],
        "currency": series["currency"],
        "first_date": prices[0]["date"],
        "last_date": prices[-1]["date"],
        "last_close": prices[-1]["close"],
        "sessions": len(prices),
        "returns": series["returns"],
        "dividends_in_chart": len(series["dividends"]),
        "added_from_b3": len(series["added_from_b3"]),
        "sources": series["sources"],
    }


def default_path(ticker: str, versus: str | None) -> str:
    name = ticker.upper() + (f"-vs-{versus.upper()}" if versus else "")
    return f"asset-reports/{name.replace('/', '-')}-chart.html"


def build(ticker: str, sources, versus: str | None = None, lang: str = "pt",
          out: str | None = None) -> dict[str, Any]:
    """Write the chart page and return a short receipt for the skill."""
    warnings: list[str] = []
    main = asset_series(ticker, sources, warnings)
    other = asset_series(versus, sources, warnings) if versus else None
    page = render_html(main, other, lang)
    path = Path(out or default_path(main["ticker"], other["ticker"] if other else None)).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    if main["added_from_b3"]:
        warnings.append(f"{main['ticker']}: {len(main['added_from_b3'])} payment(s) missing from Yahoo were added from the B3 list")
    if other and other["added_from_b3"]:
        warnings.append(f"{other['ticker']}: {len(other['added_from_b3'])} payment(s) missing from Yahoo were added from the B3 list")
    receipt = {
        "saved_to": str(path),
        "bytes": len(page.encode("utf-8")),
        "lang": lang,
        "asset": _summary(main),
        "vs": _summary(other) if other else None,
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }
    if other and main["currency"] != other["currency"]:
        receipt["warnings"].append(
            f"the two assets trade in different currencies ({main['currency']} and {other['currency']}); "
            "the base-100 lines compare each one in its own currency"
        )
    return receipt


PAGE = """<!DOCTYPE html>
<html lang="__LANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { --bg:#ffffff; --fg:#1f2328; --muted:#656d76; --grid:#e6e8eb; --line-a:#2563eb; --line-b:#d97706; --sma:#8b949e; --div:#16a34a; --panel:#f6f8fa; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#0d1117; --fg:#e6edf3; --muted:#8d96a0; --grid:#21262d; --line-a:#60a5fa; --line-b:#fbbf24; --sma:#6e7681; --div:#4ade80; --panel:#161b22; }
}
* { box-sizing: border-box; }
body { margin:0; padding:24px; background:var(--bg); color:var(--fg); font:15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width:960px; margin:0 auto; }
h1 { font-size:22px; margin:0 0 2px; }
.sub { color:var(--muted); margin:0 0 16px; }
.controls { display:flex; flex-wrap:wrap; gap:12px; align-items:center; margin-bottom:8px; }
.group { display:inline-flex; border:1px solid var(--grid); border-radius:8px; overflow:hidden; }
.group button { background:transparent; color:var(--fg); border:0; padding:6px 12px; font:inherit; cursor:pointer; }
.group button + button { border-left:1px solid var(--grid); }
.group button[aria-pressed="true"] { background:var(--panel); font-weight:600; }
.summary { margin:8px 0; font-variant-numeric:tabular-nums; }
.wrap { position:relative; }
svg { width:100%; height:auto; display:block; }
svg text { fill:var(--muted); font-size:12px; font-variant-numeric:tabular-nums; }
.grid line { stroke:var(--grid); }
.tip { position:absolute; pointer-events:none; background:var(--panel); border:1px solid var(--grid); border-radius:6px; padding:6px 8px; font-size:13px; white-space:nowrap; display:none; font-variant-numeric:tabular-nums; }
.legend { display:flex; flex-wrap:wrap; gap:16px; color:var(--muted); font-size:13px; margin-top:4px; }
.key { display:inline-block; width:18px; height:0; border-top:2px solid; vertical-align:middle; margin-right:6px; }
.note, footer { color:var(--muted); font-size:13px; }
footer { margin-top:16px; border-top:1px solid var(--grid); padding-top:8px; }
</style>
</head>
<body>
<main>
<h1 id="title"></h1>
<p class="sub" id="subtitle"></p>
<div class="controls">
  <div class="group" id="periods" role="group"></div>
  <div class="group" id="modes" role="group"></div>
</div>
<div class="summary" id="summary"></div>
<div class="wrap">
  <svg id="chart" viewBox="0 0 900 420" role="img"></svg>
  <div class="tip" id="tip"></div>
</div>
<div class="legend" id="legend"></div>
<p class="note" id="note"></p>
<footer id="footer"></footer>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
(function () {
  "use strict";
  var D = JSON.parse(document.getElementById("data").textContent);
  var T = D.text, A = D.a, B = D.b;
  var NS = "http://www.w3.org/2000/svg";
  var W = 900, H = 420, M = { l: 64, r: 16, t: 16, b: 36 };
  var DAY = 86400000;
  var PERIOD_DAYS = { "1m": 30, "6m": 182, "1y": 365, "2y": 730, "5y": 1826 };
  var hasAdj = !!A.adj && (!B || !!B.adj);
  var state = { period: "1y", mode: "price" };
  // A link such as chart.html#5y-adj opens on that period and line.
  location.hash.slice(1).split("-").forEach(function (part) {
    if (PERIOD_DAYS[part]) state.period = part;
    if (part === "adj" && hasAdj) state.mode = "adj";
  });
  var svg = document.getElementById("chart"), tip = document.getElementById("tip");

  function prep(s) {
    if (!s) return;
    s.t = s.dates.map(function (d) { return Date.parse(d + "T00:00:00Z"); });
    s.divAt = {};
    s.divs.forEach(function (e) { s.divAt[e.date] = (s.divAt[e.date] || 0) + e.amount; });
  }
  prep(A); prep(B);

  function vals(s) { return state.mode === "adj" && s.adj ? s.adj : s.close; }
  function sma(arr, n) {
    var out = new Array(arr.length).fill(null), sum = 0;
    for (var i = 0; i < arr.length; i++) {
      sum += arr[i];
      if (i >= n) sum -= arr[i - n];
      if (i >= n - 1) out[i] = sum / n;
    }
    return out;
  }
  function firstAtOrAfter(ts, x) {
    var lo = 0, hi = ts.length - 1;
    if (x > ts[hi]) return hi;
    while (lo < hi) { var mid = (lo + hi) >> 1; if (ts[mid] < x) lo = mid + 1; else hi = mid; }
    return lo;
  }
  function nearest(ts, x, i0) {
    var i = firstAtOrAfter(ts, x);
    if (i > i0 && Math.abs(ts[i - 1] - x) < Math.abs(ts[i] - x)) i -= 1;
    return Math.max(i, i0);
  }
  function digits(v) { return Math.abs(v) < 1 ? 4 : 2; }
  function num(v, d) { return v.toLocaleString(T.locale, { minimumFractionDigits: d, maximumFractionDigits: d }); }
  function money(v) { return num(v, digits(v)); }
  function pct(v) { return (v > 0 ? "+" : "") + num(v * 100, 1) + "%"; }
  function dateText(t, opts) { return new Date(t).toLocaleDateString(T.locale, Object.assign({ timeZone: "UTC" }, opts)); }
  function el(name, attrs, parent) {
    var node = document.createElementNS(NS, name);
    for (var k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(node);
    return node;
  }
  function niceTicks(lo, hi, n) {
    var span = hi - lo || Math.abs(hi) || 1, step0 = span / n;
    var mag = Math.pow(10, Math.floor(Math.log10(step0))), err = step0 / mag;
    var step = (err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1) * mag, out = [];
    for (var v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(v);
    return out;
  }

  function firstDay() { return B ? Math.max(A.t[0], B.t[0]) : A.t[0]; }

  function view() {
    var end = Math.max(A.t[A.t.length - 1], B ? B.t[B.t.length - 1] : 0);
    // With two assets both lines start on the same day, or base 100 would
    // compare different windows when one has a shorter history.
    var wanted = end - PERIOD_DAYS[state.period] * DAY, start = Math.max(wanted, firstDay());
    var lines = [];
    [A, B].forEach(function (s, k) {
      if (!s) return;
      var v = vals(s), i0 = firstAtOrAfter(s.t, start), base = v[i0];
      var ys = v.map(function (x) { return B ? x / base * 100 : x; });
      lines.push({ s: s, i0: i0, ys: ys, raw: v, color: k ? "var(--line-b)" : "var(--line-a)" });
    });
    var avg = null;
    if (!B) {
      var full = sma(vals(A), 200);
      if (full[full.length - 1] !== null) avg = full;
    }
    return { start: start, end: end, lines: lines, avg: avg, clipped: start > wanted + 7 * DAY };
  }

  function draw() {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    var v = view(), pw = W - M.l - M.r, ph = H - M.t - M.b;
    var lo = Infinity, hi = -Infinity;
    v.lines.forEach(function (l) {
      for (var i = l.i0; i < l.ys.length; i++) { lo = Math.min(lo, l.ys[i]); hi = Math.max(hi, l.ys[i]); }
    });
    if (v.avg) for (var i = v.lines[0].i0; i < v.avg.length; i++) if (v.avg[i] !== null) { lo = Math.min(lo, v.avg[i]); hi = Math.max(hi, v.avg[i]); }
    var pad = (hi - lo || Math.abs(hi) || 1) * 0.06; lo -= pad; hi += pad;
    function x(t) { return M.l + (t - v.start) / (v.end - v.start || 1) * pw; }
    function y(val) { return M.t + (hi - val) / (hi - lo) * ph; }

    var grid = el("g", { "class": "grid" }, svg);
    niceTicks(lo, hi, 5).forEach(function (val) {
      el("line", { x1: M.l, x2: W - M.r, y1: y(val), y2: y(val) }, grid);
      el("text", { x: M.l - 8, y: y(val) + 4, "text-anchor": "end" }, svg).textContent = B ? num(val, 0) : money(val);
    });
    var span = v.end - v.start, short = span <= 62 * DAY;
    for (var k = 0; k <= 5; k++) {
      var t = v.start + span * k / 5;
      var label = short ? dateText(t, { day: "2-digit", month: "short" }) : dateText(t, { month: "short", year: "2-digit" });
      el("text", { x: x(t), y: H - 12, "text-anchor": k === 0 ? "start" : k === 5 ? "end" : "middle" }, svg).textContent = label;
    }

    function path(s, ys, i0, color, dash) {
      var d = "";
      for (var i = i0; i < ys.length; i++) {
        if (ys[i] === null) continue;
        d += (d ? "L" : "M") + x(s.t[i]).toFixed(1) + " " + y(ys[i]).toFixed(1);
      }
      var attrs = { d: d, fill: "none", stroke: color, "stroke-width": dash ? 1.5 : 2, "stroke-linejoin": "round" };
      if (dash) attrs["stroke-dasharray"] = "5 4";
      el("path", attrs, svg);
    }
    if (v.avg) path(A, v.avg, v.lines[0].i0, "var(--sma)", true);
    v.lines.forEach(function (l) { path(l.s, l.ys, l.i0, l.color, false); });
    if (!B) A.divs.forEach(function (e) {
      var t = Date.parse(e.date + "T00:00:00Z");
      if (t < v.start) return;
      el("path", { d: "M" + x(t).toFixed(1) + " " + (M.t + ph) + " l-4 -7 h8 z", fill: "var(--div)" }, svg);
    });

    var cursor = el("line", { y1: M.t, y2: M.t + ph, stroke: "var(--sma)", visibility: "hidden" }, svg);
    var dots = v.lines.map(function (l) { return el("circle", { r: 4, fill: l.color, visibility: "hidden" }, svg); });
    var overlay = el("rect", { x: M.l, y: M.t, width: pw, height: ph, fill: "transparent" }, svg);
    overlay.addEventListener("pointermove", function (ev) {
      var pt = svg.createSVGPoint(); pt.x = ev.clientX; pt.y = ev.clientY;
      var p = pt.matrixTransform(svg.getScreenCTM().inverse());
      var t = v.start + (p.x - M.l) / pw * (v.end - v.start), rows = [];
      v.lines.forEach(function (l, n) {
        var i = nearest(l.s.t, t, l.i0);
        dots[n].setAttribute("cx", x(l.s.t[i])); dots[n].setAttribute("cy", y(l.ys[i])); dots[n].setAttribute("visibility", "visible");
        if (n === 0) {
          cursor.setAttribute("x1", x(l.s.t[i])); cursor.setAttribute("x2", x(l.s.t[i])); cursor.setAttribute("visibility", "visible");
          rows.push("<strong>" + dateText(l.s.t[i], { day: "2-digit", month: "short", year: "numeric" }) + "</strong>");
        }
        var label = B ? l.s.ticker : (state.mode === "adj" ? T.adjusted : T.price);
        var text = money(l.raw[i]) + " " + (l.s.currency || "");
        if (B) text += " (" + num(l.ys[i], 1) + ")";
        rows.push(label + ": " + text);
        if (!B && v.avg && v.avg[i] !== null) rows.push(T.sma200 + ": " + money(v.avg[i]));
        var div = l.s.divAt[l.s.dates[i]];
        if (!B && div) rows.push(T.dividend + ": " + money(div));
      });
      tip.innerHTML = rows.join("<br>");
      var box = svg.getBoundingClientRect(), left = ev.clientX - box.left + 14;
      tip.style.display = "block";
      if (left + tip.offsetWidth > box.width) left = ev.clientX - box.left - tip.offsetWidth - 14;
      tip.style.left = left + "px"; tip.style.top = Math.max(0, ev.clientY - box.top - 20) + "px";
    });
    overlay.addEventListener("pointerleave", function () {
      tip.style.display = "none"; cursor.setAttribute("visibility", "hidden");
      dots.forEach(function (d) { d.setAttribute("visibility", "hidden"); });
    });

    var parts = v.lines.map(function (l) {
      var change = l.raw[l.raw.length - 1] / l.raw[l.i0] - 1;
      return (B ? l.s.ticker + " " : "") + pct(change);
    });
    var since = v.clipped ? ", " + T.since + " " + dateText(v.start, { day: "2-digit", month: "short", year: "numeric" }) : "";
    document.getElementById("summary").textContent =
      T.change + " (" + (state.mode === "adj" ? T.adjusted : T.price).toLowerCase() + since + "): " + parts.join(" · ");
    legend(v);
  }

  function legend(v) {
    var box = document.getElementById("legend");
    box.textContent = "";
    function item(color, text, dashed) {
      var span = document.createElement("span"), key = document.createElement("span");
      key.className = "key"; key.style.borderTopColor = color;
      if (dashed) key.style.borderTopStyle = "dashed";
      span.appendChild(key); span.appendChild(document.createTextNode(text)); box.appendChild(span);
    }
    if (B) {
      v.lines.forEach(function (l) { item(l.color, l.s.ticker); });
    } else {
      item("var(--line-a)", state.mode === "adj" ? T.adjusted : T.price);
      if (v.avg) item("var(--sma)", T.sma200, true);
      if (A.divs.length) item("var(--div)", T.dividend);
    }
  }

  function buttons(id, options, key) {
    var box = document.getElementById(id);
    options.forEach(function (o) {
      var b = document.createElement("button");
      b.type = "button"; b.textContent = o[1];
      b.setAttribute("aria-pressed", String(state[key] === o[0]));
      b.addEventListener("click", function () {
        state[key] = o[0];
        Array.prototype.forEach.call(box.children, function (c) { c.setAttribute("aria-pressed", String(c === b)); });
        draw();
      });
      box.appendChild(b);
    });
  }

  var last = A.close[A.close.length - 1];
  document.getElementById("title").textContent = A.ticker + (B ? " vs " + B.ticker : "") + (A.name && !B ? " · " + A.name : "");
  document.getElementById("subtitle").textContent = B
    ? T.base100
    : money(last) + " " + (A.currency || "") + " · " + dateText(A.t[A.t.length - 1], { day: "2-digit", month: "short", year: "numeric" });
  var periodOptions = Object.keys(PERIOD_DAYS).filter(function (p) {
    return p === "1m" || A.t[A.t.length - 1] - firstDay() >= PERIOD_DAYS[p] * DAY * 0.5;
  }).map(function (p) { return [p, T.periods[p]]; });
  if (!periodOptions.some(function (o) { return o[0] === state.period; })) state.period = periodOptions[periodOptions.length - 1][0];
  buttons("periods", periodOptions, "period");
  if (hasAdj) buttons("modes", [["price", T.price], ["adj", T.adjusted]], "mode");
  else document.getElementById("modes").style.display = "none";
  document.getElementById("note").textContent = hasAdj ? T.adjusted_note : "";
  document.getElementById("footer").textContent =
    T.source + ": " + D.sources.join(", ") + " · " + T.generated + " " + D.generated + ". " + T.disclaimer;
  draw();
})();
</script>
</body>
</html>
"""
