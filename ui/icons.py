"""Small line pictograms. No emoji anywhere in the UI.

st.html sanitises inline <svg>, so each pictogram is an SVG served as a data-URI <img>.
"""

from __future__ import annotations

import base64

TEXT_2 = "#C9C2B6"
AMBER = "#F5A524"
GREEN = "#3ECF8E"


def _img(svg: str, size: int, cls: str = "") -> str:
    b64 = base64.b64encode(svg.encode()).decode()
    return (f'<img class="rp-ico {cls}" width="{size}" height="{size}" alt="" aria-hidden="true" '
            f'src="data:image/svg+xml;base64,{b64}">')


def _svg(body: str, size: int = 20, cls: str = "", color: str = TEXT_2) -> str:
    return _img(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
                f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>', size, cls)


def mark(size: int = 26) -> str:
    return _img('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                '<rect x="0.5" y="0.5" width="31" height="31" rx="8" fill="#0C1631" stroke="#EFE9DF" '
                'stroke-opacity=".12"/><path d="M9 16.5l4.5 4.5L23 11.5" fill="none" stroke="#EFE9DF" '
                'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>', size, "rp-mark")


def washer(size: int = 22) -> str:
    return _svg('<rect x="4" y="3" width="16" height="18" rx="2.5"/><circle cx="12" cy="13.5" r="4.5"/>'
                '<path d="M7 6.5h1.5M11 6.5h6"/>', size)


def dishwasher(size: int = 22) -> str:
    return _svg('<rect x="4" y="3" width="16" height="18" rx="2.5"/><path d="M4 8h16"/><path d="M10 5.5h4"/>'
                '<path d="M7.5 12.5v4M10.5 12.5v4M13.5 12.5v4M16.5 12.5v4"/>', size)


def fridge(size: int = 22) -> str:
    return _svg('<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M6 9.5h12"/>'
                '<path d="M9 5v2M9 12v3.5"/>', size)


def appliance(model: str, size: int = 22) -> str:
    return {"WM": washer, "DW": dishwasher, "RF": fridge}.get(model[:2].upper(), washer)(size)


def check(size: int = 18, cls: str = "", color: str = GREEN) -> str:
    return _svg('<path d="M5 12.5l4.5 4.5L19 7.5" stroke-width="2.2"/>', size, cls, color)


def alert(size: int = 22, color: str = AMBER) -> str:
    return _svg('<path d="M12 3.5L2.8 19.5h18.4z"/><path d="M12 10v4.5"/><path d="M12 17.2v.1"/>', size, "", color)


def wrench(size: int = 20) -> str:
    return _svg('<path d="M14.5 6.5a4 4 0 0 0 5 5L13 18a2.1 2.1 0 0 1-3-3l6.5-6.5"/>'
                '<path d="M14.5 6.5L17 4l3 3-2.5 2.5"/><path d="M4 20l5-5"/>', size)


def headset(size: int = 20) -> str:
    return _svg('<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="3" y="14" width="4" height="6" rx="1.5"/>'
                '<rect x="17" y="14" width="4" height="6" rx="1.5"/>', size)

