"""Saved window layout and hand-made item order. No Tk here, so it can be tested."""
import json
import os
import re


def load(path, decrypt):
    """The saved layout, or {} when there is none or it cannot be read."""
    try:
        with open(path, "rb") as f:
            data = json.loads(decrypt(f.read()).decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(path, data, encrypt):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        f.write(encrypt(json.dumps(data).encode("utf-8")))
    os.replace(path + ".tmp", path)


def arrange(rows, saved, key):
    """Rows in the saved order. Rows without a saved place keep their order, at the end."""
    place = {name: number for number, name in enumerate(saved or ())}
    return sorted(rows, key=lambda row: place.get(key(row), len(place)))


def moved(names, dragged, target, after):
    """names with the dragged ones placed before or after target."""
    if target in dragged:
        return list(names)
    block = [n for n in names if n in dragged]
    rest = [n for n in names if n not in dragged]
    at = rest.index(target) + (1 if after else 0)
    return rest[:at] + block + rest[at:]


def fit(geometry, screen_width, screen_height):
    """A saved "WxH+X+Y", pulled back onto the screen. None when it is not usable."""
    match = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$", str(geometry))
    if not match:
        return None
    width, height, x, y = map(int, match.groups())
    if width < 200 or height < 200:
        return None
    if not -width + 100 < x < screen_width - 100:
        x = 0
    if not -20 < y < screen_height - 100:
        y = 0
    return "%dx%d+%d+%d" % (width, height, x, y)
