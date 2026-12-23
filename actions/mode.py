"""Switching between Jarvis, Friday and Ultron by voice."""
from core import modes


def mode(parameters: dict, player=None) -> str:
    name = modes.find(parameters.get("mode"))
    if not name:
        return "There are three modes: Jarvis, Friday and Ultron."
    if player:
        player.set_mode(name)
    new = modes.MODES[name]
    return (f"{new['label']} mode is on: new colour, voice and manner. Confirm it in one short sentence, "
            f"in the new manner: {new['manner']}.")


TOOL = {
    "name": "mode",
    "description": ("Switch the assistant's look, voice and manner between Jarvis, Friday and Ultron. "
                    "Use for 'switch to Ultron mode', 'Friday mode', 'go back to Jarvis'."),
    "parameters": {
        "type": "OBJECT",
        "properties": {"mode": {"type": "STRING", "description": "jarvis | friday | ultron"}},
        "required": ["mode"],
    },
    "handler": mode,
}
