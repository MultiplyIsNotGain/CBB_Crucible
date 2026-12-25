"""The matte part of Crucible: finds the mattes in a comp, measures them and judges them.

Works on a live comp made with CBB Mattes, or on a finished render that holds the mattes as layers.
"""
import nuke

# Layers Nuke and renderers make themselves. Never shown as mattes.
ORDINARY = ("rgb", "rgba", "alpha", "depth", "motion", "forward", "backward", "mask", "rotopaint_mask",
            "mask_splinewarp", "disparity", "disparityL", "disparityR", "deep")
SLACK = 0.001       # rounding allowed below 0 and above 1
SUM_LIMIT = 1.02    # the mattes together
AREA = 0.0002       # how much of the frame may be wrong before it is reported


def find_mattes(channels):
    """[(channel, name)] for every extra layer. The name is the layer's, unless it holds more than one matte."""
    extra = [c for c in channels if c.partition(".")[0] not in ORDINARY]
    layers = [c.partition(".")[0] for c in extra]
    return [(c, layer if layers.count(layer) == 1 else c) for c, layer in zip(extra, layers)]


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


def judge(rows, mattes, add, states, view, percent):
    """Adds the matte results. rows are measured frames that have a 'mattes' entry."""
    review, ok = states
    rows = [r for r in rows if "mattes" in r]
    if not rows or not mattes:
        return
    n = len(mattes)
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
