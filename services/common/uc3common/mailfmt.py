"""HTML emails that read well in Outlook and Gmail: a title, short paragraphs, tables, one button.

Every email is built as blocks, and each block renders twice: as HTML (inline styles only, because mail
clients drop <style>) and as plain text for clients that do not show HTML.

    html, text = render("Payment run B-2026-W52 v2 is ready for approval", [
        para("Two different accountants must approve it."),
        facts([("Total to pay", "AED 1,279.43"), ("Suppliers", "1")]),
        table(["Supplier", "Invoices", "Amount (AED)"], [["Alfa Trading", "1", "1,279.43"]], numeric={2}),
        button("Open the payment run", "http://localhost:5173/payments"),
    ])
"""
from __future__ import annotations

from html import escape

BRAND = "Al Bahar · Accounts Payable"
INK, MUTED, LINE, HEAD, ACCENT = "#1f2937", "#6b7280", "#e5e7eb", "#f3f0ff", "#5b3fd1"


def para(text: str, muted: bool = False) -> dict:
    return {"kind": "para", "text": text, "muted": muted}


def heading(text: str) -> dict:
    return {"kind": "heading", "text": text}


def facts(pairs: list[tuple[str, str]]) -> dict:
    return {"kind": "facts", "pairs": pairs}


def table(headers: list[str], rows: list[list], numeric: set[int] | None = None, empty: str = "None") -> dict:
    return {"kind": "table", "headers": headers, "rows": rows, "numeric": numeric or set(), "empty": empty}


def button(label: str, url: str) -> dict:
    return {"kind": "button", "label": label, "url": url}


def code(value: str) -> dict:
    return {"kind": "code", "value": value}


def _html_block(b: dict) -> str:
    k = b["kind"]
    if k == "para":
        return (f'<p style="margin:0 0 12px;color:{MUTED if b["muted"] else INK};font-size:14px;line-height:1.5">'
                f'{escape(b["text"])}</p>')
    if k == "heading":
        return f'<h3 style="margin:20px 0 8px;color:{INK};font-size:15px">{escape(b["text"])}</h3>'
    if k == "facts":
        rows = "".join(f'<tr><td style="padding:6px 12px 6px 0;color:{MUTED};font-size:13px;white-space:nowrap">'
                       f'{escape(str(a))}</td><td style="padding:6px 0;color:{INK};font-size:14px;font-weight:600">'
                       f'{escape(str(v))}</td></tr>' for a, v in b["pairs"])
        return f'<table role="presentation" style="border-collapse:collapse;margin:0 0 12px">{rows}</table>'
    if k == "table":
        if not b["rows"]:
            return f'<p style="margin:0 0 12px;color:{MUTED};font-size:13px">{escape(b["empty"])}</p>'
        th = "".join(f'<th style="text-align:{"right" if i in b["numeric"] else "left"};padding:8px 10px;'
                     f'background:{HEAD};color:{INK};font-size:12px;border:1px solid {LINE}">{escape(h)}</th>'
                     for i, h in enumerate(b["headers"]))
        trs = "".join("<tr>" + "".join(
            f'<td style="text-align:{"right" if i in b["numeric"] else "left"};padding:7px 10px;font-size:13px;'
            f'color:{INK};border:1px solid {LINE};vertical-align:top">{escape("" if c is None else str(c))}</td>'
            for i, c in enumerate(r)) + "</tr>" for r in b["rows"])
        return (f'<table style="border-collapse:collapse;width:100%;margin:0 0 14px"><thead><tr>{th}</tr></thead>'
                f'<tbody>{trs}</tbody></table>')
    if k == "button":
        return (f'<p style="margin:18px 0"><a href="{escape(b["url"], quote=True)}" style="background:{ACCENT};'
                f'color:#ffffff;text-decoration:none;padding:10px 18px;border-radius:6px;font-size:14px;'
                f'font-weight:600;display:inline-block">{escape(b["label"])}</a></p>')
    if k == "code":
        return (f'<p style="margin:8px 0 16px;font-size:28px;letter-spacing:6px;font-weight:700;color:{INK}">'
                f'{escape(b["value"])}</p>')
    return ""


def _text_block(b: dict) -> str:
    k = b["kind"]
    if k in ("para", "heading"):
        return b["text"] + ("\n" + "-" * min(len(b["text"]), 60) if k == "heading" else "")
    if k == "facts":
        w = max((len(str(a)) for a, _ in b["pairs"]), default=0)
        return "\n".join(f"{str(a).ljust(w)}  {v}" for a, v in b["pairs"])
    if k == "table":
        if not b["rows"]:
            return b["empty"]
        cols = list(zip(*([b["headers"]] + [["" if c is None else str(c) for c in r] for r in b["rows"]])))
        widths = [min(max(len(c) for c in col), 40) for col in cols]
        fmt = lambda r: "  ".join((str(c)[:40].rjust(w) if i in b["numeric"] else str(c)[:40].ljust(w))
                                  for i, (c, w) in enumerate(zip(r, widths)))
        return "\n".join([fmt(b["headers"]), "  ".join("-" * w for w in widths)]
                         + [fmt(["" if c is None else c for c in r]) for r in b["rows"]])
    if k == "button":
        return f"{b['label']}: {b['url']}"
    if k == "code":
        return b["value"]
    return ""


def render(title: str, blocks: list[dict], footer: str = "This email was sent automatically by Al Bahar Accounts Payable.") -> tuple[str, str]:
    """(html, text) for one email."""
    body = "".join(_html_block(b) for b in blocks)
    html = (f'<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f6f7fb">'
            f'<table role="presentation" width="100%" style="border-collapse:collapse;background:#f6f7fb"><tr><td align="center" style="padding:24px 12px">'
            f'<table role="presentation" style="border-collapse:collapse;max-width:680px;width:100%;background:#ffffff;'
            f'border:1px solid {LINE};border-radius:10px"><tr><td style="padding:18px 24px;border-bottom:3px solid {ACCENT};'
            f'font-family:Segoe UI,Arial,sans-serif;font-size:13px;font-weight:700;color:{ACCENT}">{escape(BRAND)}</td></tr>'
            f'<tr><td style="padding:22px 24px;font-family:Segoe UI,Arial,sans-serif">'
            f'<h2 style="margin:0 0 14px;color:{INK};font-size:19px">{escape(title)}</h2>{body}</td></tr>'
            f'<tr><td style="padding:14px 24px;border-top:1px solid {LINE};font-family:Segoe UI,Arial,sans-serif;'
            f'font-size:12px;color:{MUTED}">{escape(footer)}</td></tr></table></td></tr></table></body></html>')
    text = title + "\n" + "=" * min(len(title), 70) + "\n\n" + "\n\n".join(_text_block(b) for b in blocks) + "\n\n" + footer + "\n"
    return html, text


def aed(v) -> str:
    try:
        return f"{float(v):,.2f}"
    except (TypeError, ValueError):
        return str(v)
