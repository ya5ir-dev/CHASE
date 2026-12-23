"""Notes and lists the user keeps by voice."""
from core.undo import push_undo
from memory import store


def _list_name(raw) -> str:
    name = " ".join(str(raw or "").lower().split())
    for extra in ("my ", "the "):
        name = name.removeprefix(extra)
    return name.removesuffix(" list").strip() or "notes"


def _texts(raw) -> list[str]:
    raw = raw if isinstance(raw, list) else [raw]
    return [t for t in (" ".join(str(x or "").split()) for x in raw) if t]


def notes(parameters: dict, player=None) -> str:
    action = str(parameters.get("action") or "show").lower().strip()
    asked  = parameters.get("list")
    name   = _list_name(asked)
    texts  = _texts(parameters.get("items"))

    if action == "add":
        if not texts:
            return "Nothing was given to add."
        ids = store.add_items(name, texts)
        push_undo(f"added {len(ids)} to the {name} list",
                  lambda: store.remove_items(ids) or f"Took them off the {name} list again.")
        return f"Added to {name}: {', '.join(texts)}."

    if action in ("remove", "clear"):
        rows = store.get_items(name if asked or action == "clear" else "")
        if action == "remove":
            if not texts:
                return "Say which item to remove."
            wanted = [t.lower() for t in texts]
            exact  = [r for r in rows if r[2].lower() in wanted]
            rows   = exact or [r for r in rows if any(w in r[2].lower() for w in wanted)]
        if not rows:
            return "Nothing matching is on the list."
        store.remove_items([r[0] for r in rows])
        push_undo(f"removed {len(rows)} from the {name} list",
                  lambda: store.restore_items(rows) or "Put them back on the list.")
        return "Removed: " + ", ".join(r[2] for r in rows) + "."

    lists: dict[str, list[str]] = {}
    for _id, lst, text in store.get_items(name if asked else ""):
        lists.setdefault(lst, []).append(text)
    if not lists:
        return f"The {name} list is empty." if asked else "There are no notes or lists yet."
    out = "\n".join(f"{lst}: {'; '.join(items)}" for lst, items in lists.items())
    if player:
        player.show_content("NOTES", "\n\n".join(
            f"{lst.upper()}\n" + "\n".join(f"• {i}" for i in items) for lst, items in lists.items()))
    return out


TOOL = {
    "name": "notes",
    "description": (
        "The user's own notes and lists: shopping, to-do, ideas, anything they ask to write down "
        "or put on a list. Use for 'add milk to my shopping list', 'make a note that…', "
        "'what's on my to-do list', 'take eggs off the list'. "
        "Not for facts about the user (save_memory) or anything with a time (reminder)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "add | show | remove | clear (empties one list)"},
            "list":   {"type": "STRING", "description": "List name, e.g. shopping, to-do. Leave out for plain notes, or to show every list."},
            "items":  {"type": "ARRAY", "items": {"type": "STRING"},
                       "description": "One entry per item to add or remove"},
        },
        "required": ["action"],
    },
    "handler": notes,
}
