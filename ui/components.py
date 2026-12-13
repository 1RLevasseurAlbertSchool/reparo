"""Display components of the Reparo interface.

Pure functions build HTML strings (escaped); the `render_*` helpers write them with Streamlit.
The live app and the replay mode use exactly the same functions.
"""

from __future__ import annotations

import base64
import html
import re
from datetime import date
from pathlib import Path

import streamlit as st

from ui import icons

CSS_PATH = Path(__file__).with_name("style.css")
FAVICON = str(Path(__file__).with_name("favicon.svg"))

TOOL_LABELS = {
    "lookup_appliance": "Warranty checked",
    "search_manual": "Service manual read",
    "book_technician": "Technician booked",
    "log_outcome": "Case outcome logged",
    "escalate_to_human": "Handed to a human advisor",
}

# What the assistant is doing after a tool has returned (shown while the model works).
NEXT_STEP = {
    "lookup_appliance": "Looking up the service manual",
    "search_manual": "Writing the repair steps",
    "book_technician": "Confirming the technician visit",
    "log_outcome": "Writing the answer",
    "escalate_to_human": "Writing the safety instructions",
}

REASONS = {"safety": "Safety", "out_of_scope": "Out of scope", "customer_request": "Customer request",
           "unresolved": "Unresolved"}

EXAMPLES = [
    ("Washing machine · error code", "Mon lave-linge affiche E21 et l'eau ne s'évacue pas", "WM"),
    ("Fridge-freezer · symptom", "My fridge is not cold enough", "RF"),
    ("Dishwasher · safety", "Ça sent le brûlé derrière mon lave-vaisselle", "DW"),
    ("Dishwasher · refund request", "Je veux être remboursé, mon lave-vaisselle tombe encore en panne", "DW"),
]


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""))


def inject_css() -> None:
    """Inject ui/style.css (one line: markdown would split it on blank lines)."""
    css = re.sub(r"/\*.*?\*/", "", CSS_PATH.read_text(encoding="utf-8"), flags=re.DOTALL)
    css = re.sub(r"\s+", " ", css).strip()
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------- header

def header_html(replay: bool) -> str:
    replay_pill = ('<span class="rp-pill rp-pill-replay" title="Recorded conversation, no API call">'
                   'Replay</span>') if replay else ""
    return f"""
<header class="rp-header">
  <div class="rp-brand">{icons.mark(30)}<span class="rp-wordmark">Reparo</span></div>
  <p class="rp-promise">Fixes the fault before the technician travels</p>
  <div class="rp-header-pills"><span class="rp-pill">Demo · Arvel (fictional brand)</span>{replay_pill}</div>
</header>
<div class="rp-rule"></div>"""


# ------------------------------------------------------------- chat pieces

def user_bubble_html(text: str, image: bytes | None = None) -> str:
    img = ""
    if image:
        b64 = base64.b64encode(image).decode()
        img = f'<img class="rp-photo" src="data:image/jpeg;base64,{b64}" alt="Photo sent by the customer">'
    body = f'<div class="rp-user-text">{esc(text)}</div>' if text else ""
    return f'<div class="rp-user-row"><div class="rp-user-bubble">{img}{body}</div></div>'


_STEP_RE = re.compile(r"^\s*(\d{1,2})[.)]\s+(.+)$")


def split_steps(text: str) -> list[tuple[str, object]]:
    """Split an assistant message into markdown paragraphs and numbered step lists."""
    segs: list[tuple[str, object]] = []
    buf: list[str] = []
    steps: list[str] = []

    def flush_steps():
        nonlocal steps
        if len(steps) >= 2:
            segs.append(("steps", steps))
        elif steps:
            segs.append(("md", "1. " + steps[0]))
        steps = []

    for line in text.splitlines():
        m = _STEP_RE.match(line)
        if m:
            if buf and any(b.strip() for b in buf):
                segs.append(("md", "\n".join(buf)))
            buf = []
            steps.append(m.group(2).strip())
        elif steps and not line.strip():
            continue
        elif steps and line[:1] in (" ", "\t"):
            steps[-1] += " " + line.strip().lstrip("-*• ").strip()
        else:
            flush_steps()
            buf.append(line)
    flush_steps()
    if buf and any(b.strip() for b in buf):
        segs.append(("md", "\n".join(buf)))
    return segs


def _inline(text: str) -> str:
    t = esc(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    return t


def steps_html(steps: list[str]) -> str:
    items = "".join(f'<li><span class="rp-step-n">{i}</span><div class="rp-step-t">{_inline(s)}</div></li>'
                    for i, s in enumerate(steps, 1))
    return (f'<div class="rp-steps"><div class="rp-steps-head">Repair steps'
            f'<span class="rp-steps-count">{len(steps)}</span></div><ol>{items}</ol></div>')


def md_safe(text: str) -> str:
    """Markdown for st.markdown: `$` would otherwise start LaTeX."""
    return text.replace("$", r"\$")


def event_detail(e: dict) -> str:
    inp, out = e.get("input") or {}, e.get("output") or {}
    tool = e.get("tool")
    if out.get("error"):
        return "error"
    if tool == "lookup_appliance":
        if not out.get("found"):
            return "serial number not found"
        w = f"under warranty until {out['warranty_end']}" if out["under_warranty"] else "out of warranty"
        return f"{out['model']} · {w}"
    if tool == "search_manual":
        titles = [s["title"] for s in out.get("sections", [])][1:]
        return f"{inp.get('model', '')} · {', '.join(titles)}" if titles else str(inp.get("model", ""))
    if tool == "book_technician" and out.get("booked"):
        return f"{out['ticket_id']} · {out['slot']}"
    if tool == "log_outcome":
        if out.get("logged") is False:
            return "already logged"
        return {"resolved_remotely": "resolved remotely", "technician_booked": "technician booked",
                "handed_off": "handed off"}.get(inp.get("outcome"), inp.get("outcome", ""))
    if tool == "escalate_to_human":
        return f"{out.get('handoff_id', '')} · {REASONS.get(inp.get('reason'), inp.get('reason', ''))}"
    return ""


def _event_tone(e: dict) -> str:
    inp, out = e.get("input") or {}, e.get("output") or {}
    if e.get("tool") == "log_outcome" and inp.get("outcome") == "resolved_remotely" and out.get("logged"):
        return "ok"
    if e.get("tool") == "escalate_to_human" and (inp.get("reason") == "safety" or inp.get("priority") == "high"):
        return "warn"
    return ""


def timeline_html(events: list[dict]) -> str:
    if not events:
        return ""
    rows = []
    for e in events:
        label = TOOL_LABELS.get(e.get("tool"), e.get("tool"))
        detail = event_detail(e)
        det = f'<span class="rp-trace-det">{esc(detail)}</span>' if detail else ""
        rows.append(f'<li class="{_event_tone(e)}"><span class="rp-trace-dot"></span>'
                    f'<span class="rp-trace-lbl">{esc(label)}</span>{det}</li>')
    return f'<ol class="rp-trace" aria-label="Steps taken by the assistant">{"".join(rows)}</ol>'


def thinking_html(done: list[str], current: str) -> str:
    rows = "".join(f'<li class="done"><span class="rp-trace-dot"></span>'
                   f'<span class="rp-trace-lbl">{esc(d)}</span></li>' for d in done)
    return f"""
<div class="rp-arow-static">
  <div class="rp-avatar" aria-hidden="true">R</div>
  <div class="rp-thinking" role="status" aria-live="polite">
    <div class="rp-thinking-now"><span class="rp-dots"><i></i><i></i><i></i></span>{esc(current)}</div>
    <div class="rp-progress"><span></span></div>
    {f'<ol class="rp-trace">{rows}</ol>' if rows else ''}
  </div>
</div>"""


def safety_card_html(h: dict) -> str:
    urgent = h.get("reason") == "safety" or h.get("priority") == "high"
    title = "Safety hand-off · urgent" if h.get("reason") == "safety" else (
        "Urgent hand-off to a human advisor" if urgent else "Handed to a human advisor")
    cls = "rp-alert" if urgent else "rp-note-card"
    return f"""
<div class="{cls}" role="{'alert' if urgent else 'note'}">
  <div class="rp-alert-ico">{icons.alert(24) if urgent else icons.headset(22)}</div>
  <div>
    <div class="rp-alert-title">{esc(title)}</div>
    <div class="rp-alert-line">{esc(h.get('handoff_id'))} · advisor callback {esc(h.get('expected_callback'))}</div>
    <div class="rp-alert-sum">{esc(h.get('summary'))}</div>
  </div>
</div>"""


def booking_card_html(t: dict) -> str:
    fee = ('<span class="rp-legend-inline">Covered by warranty</span>' if t.get("covered_by_warranty")
           else f'<span class="rp-amber">Diagnostic fee €{esc(t.get("customer_fee_eur"))}</span>')
    urgent = '<span class="rp-badge amber">Urgent</span>' if t.get("urgency") == "urgent" else ""
    return f"""
<div class="rp-note-card">
  <div class="rp-alert-ico">{icons.wrench(22)}</div>
  <div>
    <div class="rp-alert-title">Technician booked · {esc(t.get('ticket_id'))} {urgent}</div>
    <div class="rp-alert-line">{esc(t.get('slot'))} · probable part: <strong>{esc(t.get('probable_part'))}</strong></div>
    <div class="rp-alert-line">{fee}</div>
  </div>
</div>"""


def moment_html(value_eur: int, who: str, fresh: bool) -> str:
    return f"""
<div class="rp-moment{' fresh' if fresh else ''}" role="status">
  <span class="rp-moment-ico">{icons.check(20)}</span>
  <span class="rp-moment-body">
    <span class="rp-moment-text"><strong>Technician visit avoided</strong> · €{esc(value_eur)} saved</span>
    <span class="rp-moment-who">{esc(who)}</span>
  </span>
</div>"""


def turn_outcomes(events: list[dict]) -> dict:
    """What to highlight under an assistant message, read from the tool events of the turn."""
    res = {"moment": None, "handoffs": [], "tickets": []}
    for e in events or []:
        out, inp = e.get("output") or {}, e.get("input") or {}
        if e.get("tool") == "log_outcome" and out.get("logged") and inp.get("outcome") == "resolved_remotely":
            value = out.get("value", "")
            m = re.match(r"(\d+)", value)
            res["moment"] = (int(m.group(1)) if m else 0,
                             "warranty visit cost for the brand" if "brand" in value else "diagnostic fee for the customer")
        elif e.get("tool") == "escalate_to_human" and out.get("escalated"):
            res["handoffs"].append(out)
        elif e.get("tool") == "book_technician" and out.get("booked"):
            res["tickets"].append(out)
    return res


def render_assistant(i: int, text: str, events: list[dict], fresh: bool) -> None:
    with st.container(key=f"arow-{i}"):
        with st.container(key=f"abub-{i}"):
            for kind, val in split_steps(text or "…"):
                if kind == "steps":
                    st.html(steps_html(val))
                else:
                    st.markdown(md_safe(val))
        o = turn_outcomes(events)
        extra = "".join(safety_card_html(h) for h in o["handoffs"])
        extra += "".join(booking_card_html(t) for t in o["tickets"])
        if o["moment"]:
            extra += moment_html(o["moment"][0], o["moment"][1], fresh)
        extra += timeline_html(events)
        if extra:
            st.html(extra)


def render_user(text: str, image: bytes | None) -> None:
    st.html(user_bubble_html(text, image))


def welcome_html(replay: bool) -> str:
    sub = ("Recorded conversation: pick a case, then press “Play next” to replay it, no API call."
           if replay else
           "Describe a problem with an Arvel washing machine, dishwasher or fridge, "
           "or attach a photo of the display. Reparo checks the warranty and the service manual.")
    return f"""
<div class="rp-welcome">
  <div class="rp-avatar lg" aria-hidden="true">R</div>
  <h2>How can Reparo help?</h2>
  <p>{esc(sub)}</p>
</div>"""


def example_card_html(kicker: str, text: str, model: str) -> str:
    return (f'<div class="rp-ex"><div class="rp-ex-top">{icons.appliance(model, 20)}<span>{esc(kicker)}</span></div>'
            f'<div class="rp-ex-text">{esc(text)}</div></div>')


# ---------------------------------------------------------------- ops panel

def _count(value: int, prev: int, prefix: str = "") -> str:
    anim = " anim" if prev != value else ""
    return (f'{esc(prefix)}<span class="rp-count{anim}" style="--rp-from:{int(prev)};--rp-to:{int(value)}" '
            f'aria-label="{esc(prefix)}{int(value)}"></span>')


def ops_html(s: dict, prev: dict, model: str) -> str:
    u = s["usage"]
    saved = s["brand_cost_avoided_eur"] + s["customer_fees_avoided_eur"]
    last = s["turn_latencies_s"][-1] if s["turn_latencies_s"] else None
    bump_v = " bump" if prev.get("visits", 0) != s["visits_avoided"] else ""
    bump_e = " bump" if prev.get("saved", 0) != saved else ""

    tickets = "".join(_ticket_card(t) for t in s["tickets"]) or '<p class="rp-empty">No technician booked yet.</p>'
    handoffs = "".join(_handoff_card(h) for h in s["handoffs"]) or '<p class="rp-empty">No hand-off yet.</p>'
    return f"""
<section class="rp-ops" aria-label="Live operations">
  <div class="rp-ops-head"><h3>Live operations</h3><span>This conversation</span></div>
  <div class="rp-kpi-hero">
    <div class="rp-kpi hero{bump_v}"><div class="rp-kpi-lbl">Technician visits avoided</div>
      <div class="rp-kpi-val{' green' if s['visits_avoided'] else ''}">{_count(s['visits_avoided'], prev.get('visits', 0))}</div></div>
    <div class="rp-kpi hero{bump_e}"><div class="rp-kpi-lbl">Saved</div>
      <div class="rp-kpi-val{' green' if saved else ''}">{_count(saved, prev.get('saved', 0), '€')}</div></div>
  </div>
  <p class="rp-legend">€{s['brand_cost_avoided_eur']} warranty visits (brand) · €{s['customer_fees_avoided_eur']} diagnostic fees (customer)</p>
  <div class="rp-kpi-row">
    <div class="rp-kpi"><div class="rp-kpi-lbl">AI cost</div><div class="rp-kpi-val sm{' amber' if u['cost_usd'] else ''}">${u['cost_usd']:.4f}</div></div>
    <div class="rp-kpi"><div class="rp-kpi-lbl">Last answer</div><div class="rp-kpi-val sm">{f'{last:.1f} s' if last is not None else '–'}</div></div>
    <div class="rp-kpi"><div class="rp-kpi-lbl">Model calls</div><div class="rp-kpi-val sm">{u['calls']}</div></div>
  </div>
  <p class="rp-legend">{u['input_tokens']:,} input · {u['output_tokens']:,} output tokens · <span class="rp-nowrap">{esc(model)}</span></p>
  <h4 class="rp-ops-sub">Technician tickets <span>{len(s['tickets'])}</span></h4>
  {tickets}
  <h4 class="rp-ops-sub">Human hand-offs <span>{len(s['handoffs'])}</span></h4>
  {handoffs}
</section>"""


def _ticket_card(t: dict) -> str:
    urgent = t.get("urgency") == "urgent"
    badge = '<span class="rp-badge amber">Urgent</span>' if urgent else '<span class="rp-badge">Booked</span>'
    fee = ('Covered by warranty' if t.get("covered_by_warranty")
           else f'<span class="rp-amber">Diagnostic fee €{esc(t.get("customer_fee_eur"))}</span>')
    return f"""
<div class="rp-card">
  <div class="rp-card-top"><span class="rp-card-id">{esc(t['ticket_id'])}</span>{badge}</div>
  <div class="rp-card-main">{esc(t['model'])} · {esc(t['city'])} · {esc(t['slot'])}</div>
  <div class="rp-card-line">Probable part: <strong>{esc(t['probable_part'])}</strong> · {fee}</div>
  <div class="rp-card-legend">{esc(t.get('pre_diagnosis'))}</div>
</div>"""


def _handoff_card(h: dict) -> str:
    urgent = h.get("reason") == "safety" or h.get("priority") == "high"
    reason = REASONS.get(h.get("reason"), h.get("reason") or "")
    badge = (f'<span class="rp-badge amber">{esc(reason)} · urgent</span>' if urgent
             else f'<span class="rp-badge">{esc(reason)}</span>')
    return f"""
<div class="rp-card{' urgent' if urgent else ''}">
  <div class="rp-card-top"><span class="rp-card-id">{esc(h['handoff_id'])}</span>{badge}</div>
  <div class="rp-card-main">Advisor callback {esc(h.get('expected_callback'))}</div>
  <div class="rp-card-legend">{esc(h.get('summary'))}</div>
</div>"""


# ------------------------------------------------------------------ sidebar

def appliance_card_html(a: dict, end: date, under: bool) -> str:
    kind, _, spec = a["type"].partition(" (")
    badge = (f'<span class="rp-badge green">Warranty until {end.strftime("%b %Y")}</span>' if under
             else '<span class="rp-badge">Warranty expired</span>')
    return f"""
<div class="rp-appl">
  <div class="rp-appl-ico">{icons.appliance(a['model'], 24)}</div>
  <div class="rp-appl-body">
    <div class="rp-appl-type">{esc(kind)}</div>
    <div class="rp-appl-spec">{esc(a['model'])} · {esc(spec.rstrip(')'))}</div>
  </div>
</div>
<div class="rp-appl-foot">{badge}<span class="rp-appl-city">{esc(a['city'])}</span></div>"""


def sidebar_note_html() -> str:
    return ('<p class="rp-side-note">Proof of concept. Fictional brand, products and customers. '
            'Answers are generated live by the model from the Arvel manuals.</p>')


def replay_bar_html(next_text: str | None, step: int, total: int) -> str:
    if next_text is None:
        return ('<div class="rp-replay-bar"><span>Replay · end of the recording. '
                'Start a new conversation to play it again.</span></div>')
    return (f'<div class="rp-replay-bar"><span>Replay · message {step} of {total} · next: '
            f'<q>{esc(next_text)}</q></span></div>')
