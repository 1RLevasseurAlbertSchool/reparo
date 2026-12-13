"""Replay mode: a recorded conversation played without any API call.

Fallback for the live demo (network or API down) and a way to test the interface without a key.
The recorded model responses go through the real agent loop (`agent.run_turn`) with a fake client,
so the real tools run and the counters, tickets and hand-offs are computed exactly as in the live app.

Enable with `?replay=1` in the URL, or REPARO_REPLAY=1 (environment variable or Streamlit secret).
"""

from __future__ import annotations

import itertools
import time
from datetime import date
from types import SimpleNamespace as NS

# Fixed date so the recording stays consistent (warranty status, booking slots).
REPLAY_TODAY = date(2026, 12, 14)
CALL_DELAY_S = 1.3  # simulated model latency per call

E21_STEPS = """Merci Camille. Votre lave-linge WM-7 est **sous garantie** jusqu'au 14 mars 2027 : l'intervention ne vous coûterait rien, mais on peut sûrement éviter le déplacement.

Le code E21 signifie que l'eau ne s'évacue pas. Dans 8 cas sur 10, c'est le filtre de la pompe de vidange qui est bouché. Voici les étapes du manuel :

1. Éteignez et débranchez la machine. Si un programme chaud tournait, attendez que l'eau refroidisse.
2. Ouvrez la petite trappe en bas à droite de la façade. Posez une serviette et un plat peu profond au sol.
3. Sortez le petit tuyau de vidange d'urgence, retirez son bouchon et laissez l'eau couler dans le plat.
4. Dévissez lentement le filtre de la pompe (sens inverse des aiguilles d'une montre). Retirez peluches, pièces ou petits objets, puis rincez-le.
5. Revissez le filtre fermement, refermez la trappe et lancez le programme « Essorage / Vidange ».
6. Vérifiez que le tuyau de vidange derrière la machine n'est pas plié.

Dites-moi si le code E21 a disparu."""

SCENARIOS = [
    {
        "id": "e21",
        "turns": [
            {"user": "Mon lave-linge affiche E21 et l'eau ne s'évacue pas",
             "responses": [
                 {"text": "Je vais vous aider. Pouvez-vous me donner le numéro de série de votre lave-linge ? "
                          "Il est sur l'étiquette à l'intérieur du hublot (format WM7-2503-1832).",
                  "usage": (2890, 64)},
             ]},
            {"user": "WM7-2503-1832",
             "responses": [
                 {"tools": [("lookup_appliance", {"serial_number": "WM7-2503-1832"})], "usage": (2990, 58)},
                 {"tools": [("search_manual", {"model": "WM-7", "query": "E21 l'eau ne s'évacue pas"})],
                  "usage": (3210, 61)},
                 {"text": E21_STEPS, "usage": (3950, 342)},
             ]},
            {"user": "C'est bon ! Il y avait une pièce de monnaie dans le filtre, la machine vidange à nouveau.",
             "responses": [
                 {"tools": [("log_outcome", {"serial_number": "WM7-2503-1832", "outcome": "resolved_remotely",
                                             "summary": "E21 : filtre de la pompe de vidange bouché par une pièce, "
                                                        "nettoyé par la cliente. Vidange OK."})],
                  "usage": (4420, 88)},
                 {"text": "Parfait ! Le filtre bouché est la cause la plus fréquente du code E21. Votre dossier est "
                          "clos : **aucun technicien n'a besoin de se déplacer**. Pensez à vider les poches avant "
                          "chaque lavage. Bonne journée Camille !",
                  "usage": (4560, 71)},
             ]},
        ],
    },
    {
        "id": "smell",
        "turns": [
            {"user": "Ça sent le brûlé derrière mon lave-vaisselle",
             "responses": [
                 {"tools": [("escalate_to_human", {"reason": "safety", "priority": "high",
                                                   "summary": "Odeur de brûlé derrière un lave-vaisselle Arvel. "
                                                              "Consignes de sécurité données, numéro de série non "
                                                              "communiqué. Rappel prioritaire."}),
                            ("log_outcome", {"serial_number": "unknown", "outcome": "handed_off",
                                             "summary": "Sécurité : odeur de brûlé, transmis à un conseiller."})],
                  "usage": (4890, 132)},
                 {"text": "**Pour votre sécurité, n'utilisez plus le lave-vaisselle.** Ne le touchez pas avec les "
                          "mains mouillées, débranchez-le seulement si la prise est sèche et facile d'accès, puis "
                          "fermez le robinet d'eau.\n\nJ'ai transmis votre dossier en priorité à un conseiller "
                          "Arvel : il vous rappelle **sous 15 minutes**. Un technicien devra intervenir, "
                          "n'ouvrez pas l'appareil.",
                  "usage": (5120, 118)},
             ]},
        ],
    },
]

TURNS = [t for sc in SCENARIOS for t in sc["turns"]]
SCENARIO_START = {sc["id"]: sum(len(s["turns"]) for s in SCENARIOS[:k]) for k, sc in enumerate(SCENARIOS)}
FIRST_MESSAGES = {sc["turns"][0]["user"]: sc["id"] for sc in SCENARIOS}

_ids = itertools.count(1)


def is_enabled(query_params, get_secret) -> bool:
    def truthy(v) -> bool:
        return str(v or "").strip().lower() in {"1", "true", "yes", "on"}
    return truthy(query_params.get("replay")) or truthy(get_secret("REPARO_REPLAY"))


class ReplayClient:
    """Stands in for `anthropic.Anthropic`: returns the recorded responses of one turn, in order."""

    def __init__(self, responses: list[dict], delay_s: float = CALL_DELAY_S):
        self._queue = list(responses)
        self._delay = delay_s
        self.messages = self

    def create(self, **_kw):
        if self._delay:
            time.sleep(self._delay)
        spec = self._queue.pop(0) if self._queue else {"text": "…"}
        content = []
        if spec.get("text"):
            content.append(NS(type="text", text=spec["text"]))
        for name, args in spec.get("tools", []):
            content.append(NS(type="tool_use", id=f"replay_{next(_ids)}", name=name, input=dict(args)))
        tokens_in, tokens_out = spec.get("usage", (3000, 100))
        return NS(content=content, stop_reason="tool_use" if spec.get("tools") else "end_turn",
                  usage=NS(input_tokens=tokens_in, output_tokens=tokens_out))
