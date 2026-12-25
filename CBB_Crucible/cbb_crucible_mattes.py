"""The matte part of Crucible: finds the mattes in a comp, measures them and judges them.

Works on a live comp made with CBB Mattes, or on a finished render that holds the mattes as layers.
"""
import json
import os
import nuke

# Layers Nuke and renderers make themselves. Never reported as unknown mattes.
ORDINARY = ("rgb", "rgba", "alpha", "depth", "motion", "forward", "backward", "mask", "rotopaint_mask",
            "mask_splinewarp", "disparity", "disparityL", "disparityR", "deep")
LIST_FILE = "/supervisor/cbb_mattes.json"
SLACK = 0.001       # rounding allowed below 0 and above 1
SUM_LIMIT = 1.02    # the mattes together
AREA = 0.0002       # how much of the frame may be wrong before it is reported


def find_show(path, limit=2000):
    """The show folder used by the CBB Mattes nodes above this one, or nothing."""
    above = path.rpartition(".")[0]
    todo, seen = [path], set()
    while todo and len(seen) < limit:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        try:
            kind = nuke.tcl("class " + p).replace("\\", "/")
            if kind.endswith(("/CBB_Matte.gizmo", "/CBB_Merge.gizmo")):
                return kind.rsplit("/", 2)[0]
            for i in range(int(nuke.tcl("inputs " + p))):
                if str(nuke.tcl("exists %s.input%d" % (p, i))) == "1":
                    todo.append("%s.%s" % (above, nuke.tcl("value %s.input%d.name" % (p, i))))
        except Exception:
            continue
    return ""


def load_list(show):
    """{channel: matte name} from the show's list, or None if there isn't one to read."""
    try:
        with open(show.rstrip("/\\") + LIST_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {"%s.%s" % (row["layer"], ch): name for row in data["layers"] for ch, name in row["mattes"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def find_mattes(channels, listed):
    """Returns (mattes, unknown). Each is a list of (channel, name). Without a list, every extra layer counts."""
    extra = [c for c in channels if c.partition(".")[0] not in ORDINARY]
    if listed is None:
        layers = [c.partition(".")[0] for c in extra]
        return [(c, c.partition(".")[0] if layers.count(c.partition(".")[0]) == 1 else c) for c in extra], []
    here = set(extra)
    return [(c, name) for c, name in listed.items() if c in here], [(c, c) for c in extra if c not in listed]


def measure(path, exprs, frame):
    """Average up to four expressions over the frame."""
    for i in range(4):
        nuke.tcl("knob %s.MatteTest.expr%d {%s}" % (path, i, exprs[i] if i < len(exprs) else "0"))
    data = path + ".ScanMattes.intensitydata"
    nuke.tcl("knob %s {-1 -1 -1 -1}" % data)
    nuke.execute(path + ".ScanMattes", frame, frame)
    values = [float(nuke.tcl("value %s.%d %s" % (data, i, frame))) for i in range(4)]
    nuke.tcl("knob %s {0 0 0 0}" % data)
    if -1.0 in values:
        raise RuntimeError("Nuke did not measure the mattes")
    return values[:len(exprs)]


def scan(path, mattes, frame):
    """{'used': {channel: average}, 'bad': {channel: part of frame outside 0 to 1}, 'over': part of frame above 1}"""
    names = [c for c, _ in mattes]
    out = {"used": {}, "bad": {}, "over": 0.0}
    if not names:
        return out
    try:
        for i in range(0, len(names), 4):
            some = names[i:i + 4]
            # squared, so values below 0 can't cancel out the ones above
            out["used"].update(zip(some, measure(path, ["%s * %s" % (c, c) for c in some], frame)))
            out["bad"].update(zip(some, measure(
                path, ["%s < %s || %s > %s ? 1 : 0" % (c, -SLACK, c, 1 + SLACK) for c in some], frame)))
        out["over"] = measure(path, ["%s > %s ? 1 : 0" % (" + ".join(names), SUM_LIMIT)], frame)[0]
    finally:
        for i in range(4):
            nuke.tcl("knob %s.MatteTest.expr%d 0" % (path, i))
    return out


def judge(rows, mattes, unknown, listed, add, states, view, percent):
    """Adds the matte results. rows are measured frames that have a 'mattes' entry."""
    fail, review, ok, skip = states
    rows = [r for r in rows if "mattes" in r]
    if not rows or not (mattes or unknown):
        return
    n = len(mattes)
    if listed is None:
        add(skip, "Mattes on the show's list (choose the show folder)", view)
    elif unknown:
        add(review, "Layers that aren't on the show's list: " + ", ".join(c for c, _ in unknown), view)
    else:
        add(ok, "Every matte is on the show's list (%d of %d used in this shot)" % (n, len(listed)), view)
    if not mattes:
        return
    empty = [m for m in mattes if all(r["mattes"]["used"][m[0]] <= 1e-9 for r in rows)]
    for c, name in empty:
        add(review, "%s matte is empty in every frame scanned" % name, view, [r["frame"] for r in rows], rows[0]["frame"], c)
    if not empty:
        add(ok, "No empty mattes", view)
    clean = True
    for c, name in mattes:
        part = lambda r: r["mattes"]["bad"][c]
        hits = [r for r in rows if part(r) > AREA]
        if hits:
            clean = False
            worst = max(hits, key=part)
            add(review, "%s matte goes below 0 or above 1, in %s of frame" % (name, percent(part(worst))), view,
                [r["frame"] for r in hits], worst["frame"], c)
    if clean:
        add(ok, "Mattes stay between 0 and 1", view)
    part = lambda r: r["mattes"]["over"]
    hits = [r for r in rows if part(r) > AREA]
    if hits:
        worst = max(hits, key=part)
        add(review, "Mattes overlap in %s of frame. Look for a regular Merge in the B pipe, or a matte set to add only"
            % percent(part(worst)), view, [r["frame"] for r in hits], worst["frame"])
    elif n > 1:
        add(ok, "Mattes don't overlap", view)
