"""Reparo: AI after-sales assistant for home-appliance brands (proof of concept).

Run locally:  streamlit run app.py
Secrets:      OPENROUTER_API_KEY or ANTHROPIC_API_KEY (and optionally REPARO_MODEL) in .streamlit/secrets.toml
Replay mode:  streamlit run app.py, then open http://localhost:8501/?replay=1 (or set REPARO_REPLAY=1).
              Plays a recorded conversation without any API call (fallback for the live demo).
"""

from __future__ import annotations

import base64
import io
import os
from datetime import date
from types import SimpleNamespace as NS

import streamlit as st

import agent
from ui import components as ui
from ui import replay

st.set_page_config(page_title="Reparo · AI after-sales assistant", page_icon=ui.FAVICON, layout="wide",
                   initial_sidebar_state="expanded")
ui.inject_css()


def get_secret(name: str, default: str | None = None) -> str | None:
    try:
        if name in st.secrets:
            return st.secrets[name]
    except Exception:
        pass
    return os.environ.get(name, default)


@st.cache_resource
def get_client(provider: str, api_key: str):
    if provider == "openrouter":
        from openai import OpenAI
        return OpenAI(base_url=agent.OPENROUTER_BASE_URL, api_key=api_key,
                      default_headers={"X-Title": "Reparo PoC"})
    import anthropic
    return anthropic.Anthropic(api_key=api_key)


# Provider: OpenRouter if its key is set, otherwise Anthropic directly.
if get_secret("OPENROUTER_API_KEY"):
    PROVIDER, API_KEY = "openrouter", get_secret("OPENROUTER_API_KEY")
    MODELS = {"Claude Sonnet 5.5 (default)": "anthropic/claude-sonnet-5.5",
              "Claude Haiku 5.5 (cheapest)": "anthropic/claude-haiku-5.5"}
else:
    PROVIDER, API_KEY = "anthropic", get_secret("ANTHROPIC_API_KEY")
    MODELS = {"Claude Sonnet 5.5 (default)": "claude-sonnet-5-5",
              "Claude Haiku 5.5 (cheapest)": "claude-haiku-5-5"}

# Replay mode (off by default): recorded conversation, no API call. The recorded model responses
# are in Anthropic format and go through agent.run_turn with a fake client.
REPLAY = replay.is_enabled(st.query_params, get_secret)


def reset():
    st.session_state.messages = []
    st.session_state.display = []
    st.session_state.state = agent.new_state()
    st.session_state.replay_cursor = 0
    st.session_state.kpi_shown = {"visits": 0, "saved": 0}


if "messages" not in st.session_state:
    reset()


def queue(text, files=None):
    st.session_state.pending = (text, list(files or []))


def on_chat_submit():
    value = st.session_state.get("chat")
    if value is None:
        return
    if isinstance(value, str):
        queue(value)
    else:
        queue(value.text, value.files)


def on_example(text: str):
    if REPLAY and text in replay.FIRST_MESSAGES:
        st.session_state.replay_cursor = replay.SCENARIO_START[replay.FIRST_MESSAGES[text]]
    queue(text)


# ----------------------------------------------------------------------- turn

def to_jpeg(uploaded) -> bytes:
    from PIL import Image
    if hasattr(uploaded, "seek"):  # the photo is read twice: preview while waiting, then the turn
        uploaded.seek(0)
    img = Image.open(uploaded)
    img = img.convert("RGB")
    img.thumbnail((1024, 1024))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


class StepReporter:
    """Wraps the model client to show which step the agent is on while it works.

    It only observes the responses (which tools the model asks for); requests and responses are passed
    through unchanged, so the agent's behaviour is the same with or without it.
    """

    def __init__(self, client, provider: str, show):
        self._create = client.chat.completions.create if provider == "openrouter" else client.messages.create
        self._provider, self._show = provider, show
        self.done: list[str] = []
        if provider == "openrouter":
            self.chat = NS(completions=NS(create=self.create))
        else:
            self.messages = NS(create=self.create)

    def create(self, **kw):
        response = self._create(**kw)
        if self._provider == "openrouter":
            names = [tc.function.name for tc in (response.choices[0].message.tool_calls or [])]
        else:
            names = [b.name for b in response.content if getattr(b, "type", "") == "tool_use"]
        if names:
            self.done += [ui.TOOL_LABELS.get(n, n) for n in names]
            self._show(self.done, ui.NEXT_STEP.get(names[-1], "Writing the answer"))
        return response


def handle(text: str, files, client, provider: str, model: str, today: date, show_step):
    """One customer turn. Same message handling as before the redesign; `client` may be the replay client."""
    jpegs = [to_jpeg(f) for f in files or []]
    shown_image = jpegs[-1] if jpegs else None
    new = agent.user_message(provider, text or "Here is a photo of my appliance.",
                             [base64.b64encode(j).decode() for j in jpegs])
    msgs = st.session_state.messages
    if provider == "anthropic" and msgs and msgs[-1]["role"] == "user":  # previous turn ended on tool results
        msgs[-1]["content"].extend(new["content"])
    else:
        msgs.append(new)
    st.session_state.display.append({"role": "user", "text": text, "image": shown_image})
    start = len(msgs)
    traced = StepReporter(client, provider, show_step)
    try:
        if provider == "openrouter":
            events = agent.run_turn_openrouter(traced, model, msgs, st.session_state.state, today)
        else:
            events = agent.run_turn(traced, model, msgs, st.session_state.state, today)
    except Exception as exc:
        st.session_state.display.append({"role": "assistant", "text": f"Sorry, the assistant is unavailable right now ({type(exc).__name__}: {str(exc)[:160]}). Please try again.", "events": []})
        return
    texts = agent.assistant_texts(provider, msgs[start:])
    st.session_state.display.append({"role": "assistant", "text": "\n\n".join(texts) or "…", "events": events})


def next_replay_turn():
    cur = st.session_state.replay_cursor
    return replay.TURNS[cur] if cur < len(replay.TURNS) else None


def replay_turn(model: str, show_step):
    turn = next_replay_turn()
    if turn is None:
        return
    st.session_state.replay_cursor += 1
    client = replay.ReplayClient(turn["responses"])
    handle(turn["user"], [], client, "anthropic", model, replay.REPLAY_TODAY, show_step)


# -------------------------------------------------------------------- sidebar
register = agent.load_register()
today = date.today()
with st.sidebar:
    st.html('<div class="rp-side-head">Demo appliances</div>'
            '<p class="rp-side-sub">Fictional brand Arvel. Give one of these serial numbers to the assistant.</p>')
    for k, a in enumerate(register["appliances"]):
        end = agent.warranty_end(date.fromisoformat(a["purchase_date"]), register["legal_warranty_years"])
        with st.container(key=f"appl-{k}"):
            st.html(ui.appliance_card_html(a, end, today <= end))
            st.code(a["serial"], language=None)
    st.divider()
    default_model = get_secret("REPARO_MODEL", list(MODELS.values())[0])
    labels = list(MODELS)
    idx = list(MODELS.values()).index(default_model) if default_model in MODELS.values() else 0
    model_label = st.selectbox("Model", labels, index=idx)
    model = MODELS[model_label]
    if st.button("New conversation", width="stretch"):
        reset()
        st.rerun()
    st.html(ui.sidebar_note_html())

# --------------------------------------------------------------------- header
st.html(ui.header_html(REPLAY))

if not API_KEY and not REPLAY:
    st.html('<div class="rp-alert" role="alert"><div><div class="rp-alert-title">No API key found</div>'
            '<div class="rp-alert-line">Add OPENROUTER_API_KEY (or ANTHROPIC_API_KEY) to the app secrets (see README).</div>'
            '<div class="rp-alert-sum">To run the recorded demo without a key, open the app with ?replay=1 in the URL.</div>'
            '</div></div>')
    st.stop()
client = None if REPLAY else get_client(PROVIDER, API_KEY)

# Test hook for the replay: ?replay=1&autoplay=N plays the first N recorded messages on load.
if REPLAY and not st.session_state.display and not st.session_state.get("autoplayed"):
    st.session_state.autoplayed = True
    try:
        n = int(st.query_params.get("autoplay", 0))
    except ValueError:
        n = 0
    for _ in range(min(n, len(replay.TURNS))):
        replay_turn(model, lambda *_: None)
    if n:
        st.session_state.fresh = len(st.session_state.display) - 1

pending = st.session_state.pop("pending", None)

left, right = st.columns([1.8, 1], gap="large")

# ------------------------------------------------------------------ ops panel
s = st.session_state.state
with right:
    saved = s["brand_cost_avoided_eur"] + s["customer_fees_avoided_eur"]
    st.html(ui.ops_html(s, st.session_state.kpi_shown, model))
    st.session_state.kpi_shown = {"visits": s["visits_avoided"], "saved": saved}

# ----------------------------------------------------------------------- chat
with left:
    with st.container(key="chat-panel"):
        chat = st.container(height=600, key="chat-scroll", autoscroll=True)
        with chat:
            if not st.session_state.display and not pending:
                st.html(ui.welcome_html(REPLAY))
                examples = [e for e in ui.EXAMPLES if not REPLAY or e[1] in replay.FIRST_MESSAGES]
                cols = st.columns(2)
                for j, (kicker, text, mdl) in enumerate(examples):
                    with cols[j % 2], st.container(key=f"ex-{j}"):
                        st.html(ui.example_card_html(kicker, text, mdl))
                        st.button(text, key=f"exbtn-{j}", on_click=on_example, args=(text,))
            fresh = st.session_state.pop("fresh", None)
            for i, item in enumerate(st.session_state.display):
                if item["role"] == "user":
                    ui.render_user(item.get("text"), item.get("image"))
                else:
                    ui.render_assistant(i, item.get("text"), item.get("events"), fresh == i)

        if REPLAY:
            nxt = next_replay_turn()
            bar, btn = st.columns([3, 1], vertical_alignment="center")
            bar.html(ui.replay_bar_html(nxt["user"] if nxt else None, st.session_state.replay_cursor + 1,
                                        len(replay.TURNS)))
            if nxt:
                btn.button("Play next", width="stretch",
                           on_click=lambda: queue(next_replay_turn()["user"]))
        st.chat_input("Replay mode: any message plays the next recorded one" if REPLAY
                      else "Describe the problem, or attach a photo of the display",
                      key="chat", on_submit=on_chat_submit, accept_file=True,
                      file_type=["png", "jpg", "jpeg", "webp"])

# ------------------------------------------------------------- process a turn
if pending and not (REPLAY and next_replay_turn() is None):
    text, files = pending
    if REPLAY:  # whatever was typed, the next recorded message is played
        text, files = next_replay_turn()["user"], []
    with chat:
        ui.render_user(text, to_jpeg(files[-1]) if files else None)
        slot = st.empty()

        def show_step(done, current):
            slot.html(ui.thinking_html(done, current))

        show_step([], "Reading your message")
        if REPLAY:
            replay_turn(model, show_step)
        else:
            handle(text, files, client, PROVIDER, model, today, show_step)
    st.session_state.fresh = len(st.session_state.display) - 1
    st.rerun()
