"""The Crucible QC panel: scans frames and lists what passed and what failed.

How it works: three CurveTool nodes inside the Crucible node average the same
masks you see in the views. An average of a black and white mask is the
fraction of the frame that is marked. This file reads those numbers and turns
them into Pass, Review or Fail.
"""
import os
import time
import nuke
import cbb_crucible_mattes as mattes

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

FAIL, REVIEW, PASS, SKIP = "Fail", "Review", "Pass", "Skipped"
VIEWS = ["Comp", "Grain", "Clamped", "Darks", "Brights", "Saturation", "Difference", "Format", "Mattes"]
MATTES = len(VIEWS) - 1
NO_WIPE = (VIEWS.index("Difference"), VIEWS.index("Format"), MATTES)
MARKED = (VIEWS.index("Grain"), VIEWS.index("Darks"), VIEWS.index("Brights"))
LOOKS = ["Matte", "Overlay", "Grade"]
COLOURS = {FAIL: ("#ff8a80", "#4a1f21"), REVIEW: ("#f0a030", "#3a2c16"),
           PASS: ("#5fd068", "#17301b"), SKIP: ("#a0a0a0", "#333333")}

# name, how much of the frame is allowed before Review, and before Fail (None = never fails)
LIMITS = {"nan": (0, 0), "clamp": (0, 0.0001), "neg": (0.0001, 0.0025), "clip": (0, 0.0005),
          "lost": (0.0005, None), "grain": (0.01, None), "hot": (0, None)}


# ---------------------------------------------------------------- scanning

# Nuke Indie and Non-commercial let Python hold only 10 node objects per session, and a scan
# needs 11 nodes inside the group. Reading them by name doesn't use up that allowance.

def path_of(node):
    return "root." + node.fullName()


def exists(path):
    return str(nuke.tcl("exists " + path)) == "1"


def read(path, frame):
    return float(nuke.tcl("value %s %s" % (path, frame)))


class StaleError(Exception):
    """Nuke ran the measurement but handed back no new number."""


SETTINGS = ("tcRef", "tcNew", "tcClampMin", "tcLost", "tcGrainTol", "tcNegFloor", "tcTolerance",
            "tcDiffThresh", "tcBand1", "tcBBoxAllow")


def fingerprint(node):
    """Everything a result depends on: (settings and connections, picture). Changes when they do."""
    setup, picture = [], []
    path = path_of(node)
    for k in SETTINGS:
        try:
            setup.append(node[k].value())
        except Exception:
            setup.append(None)
    for i in range(3):
        try:
            linked = exists("%s.input%d" % (path, i))
            setup.append(nuke.tcl("value %s.input%d.name" % (path, i)) if linked else None)
            source = node.input(i) if linked else None
            if source:
                picture.append(tuple(source.opHashes()))
        except Exception:
            picture.append(None)
    return tuple(setup), tuple(picture)


def reload_sources(node, limit=400):
    """Reload every Read above the node, so files rendered again under the same name are picked up."""
    above = path_of(node).rpartition(".")[0]
    todo, seen, count = [path_of(node)], set(), 0
    while todo and len(seen) < limit:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        try:
            if nuke.tcl("class " + path) == "Read":
                source = nuke.toNode(path[len("root."):])
                if source:
                    source["reload"].execute()
                    count += 1
            for i in range(int(nuke.tcl("inputs " + path))):
                if exists("%s.input%d" % (path, i)):
                    todo.append("%s.%s" % (above, nuke.tcl("value %s.input%d.name" % (path, i))))
        except Exception:
            continue
    return count


def is_crucible(node):
    return node is not None and all(k in node.knobs() for k in ("tcView", "tcRef", "tcScan"))


def scan_frame(node, frame, matte_list=()):
    """Measure one frame. Returns a dict of fractions, or {'error': text}."""
    row = {"frame": frame}
    path = path_of(node)
    try:
        for name, keys in (("ScanPixels", ("clamp", "clip", "neg", "nan")),
                           ("ScanLook", ("noisy", "clean", "lost", "hot")),
                           ("ScanFrames", ("changed", "moves", "refmoves", "measured")),
                           ("ScanZonesC", ("ca0", "ca1", "ca2", "ca3")), ("ScanCountC", ("cn0", "cn1", "cn2", "cn3")),
                           ("ScanDepthC", ("cd0", "cd1", "cd2", "cd3")), ("ScanZonesR", ("ra0", "ra1", "ra2", "ra3")),
                           ("ScanCountR", ("rn0", "rn1", "rn2", "rn3")), ("ScanDepthR", ("rd0", "rd1", "rd2", "rd3"))):
            data = "%s.%s.intensitydata" % (path, name)
            # Wipe the last answer first. These averages are never negative, so if -1 is
            # still there afterwards, nothing was measured and the old number is not reused.
            nuke.tcl("knob %s {-1 -1 -1 -1}" % data)
            nuke.execute("%s.%s" % (path, name), frame, frame)
            values = [read("%s.%d" % (data, i), frame) for i in range(4)]
            nuke.tcl("knob %s {0 0 0 0}" % data)
            if -1.0 in values:
                raise StaleError(name)
            for key, value in zip(keys, values):
                row[key] = max(value, 0.0)
        # called Info and InfoRef before v1.4.2
        info = path + (".CompSize" if exists(path + ".CompSize") else ".Info")
        ref = path + (".RefSize" if exists(path + ".RefSize") else ".InfoRef")
        row["over"] = read(info + ".over", frame)
        row["size"] = (int(read(info + ".cw", frame)), int(read(info + ".ch", frame)))
        row["refsize"] = (int(read(ref + ".rw", frame)), int(read(ref + ".rh", frame)))
        row["hasref"] = bool(read(info + ".hasRef", frame))
        if matte_list:
            row["mattes"] = mattes.scan(path, matte_list, frame)
    except RuntimeError as err:
        if "cancel" in str(err).lower() or "abort" in str(err).lower():
            raise
        return {"frame": frame, "error": str(err)}
    return row


def percent(x):
    if x <= 0:
        return "0%"
    return "under 0.01%" if x < 0.0001 else ("%.2f%%" % (x * 100) if x < 0.1 else "%.0f%%" % (x * 100))


def frames_text(frames, step=1):
    """[1,2,3,7] -> '1-3, 7'"""
    out = []
    for f in sorted(frames):
        if out and f - out[-1][1] <= step:
            out[-1][1] = f
        else:
            out.append([f, f])
    text = ["%d" % a if a == b else "%d\u2013%d" % (a, b) for a, b in out]
    return ", ".join(text[:2]) + (" +%d more" % (len(text) - 2) if len(text) > 2 else "")


def compare_negatives(r):
    """Does the comp go negative as often, and as deep, as the plate at the same brightness?

    The dark end of the picture is split into four brightness zones. In each one the
    plate tells us how often noise dips below 0. That rate, applied to the comp's own
    dark areas, is how many negatives the comp should have.
    Returns (actual, expected, comp depth, plate depth), or None if there is too little to judge.
    """
    actual = expected = comp_sum = plate_sum = 0.0
    for z in "0123":
        area, ref_area = r["ca" + z], r["ra" + z]
        if ref_area < 0.0005 or area < 0.0005:
            continue
        actual += r["cn" + z]
        comp_sum += r["cd" + z]
        expected += r["rn" + z] / ref_area * area
        plate_sum += r["rd" + z] / ref_area * area
    if expected < 0.0002:
        return None
    return actual, expected, comp_sum / actual if actual else 0.0, plate_sum / expected if expected else 0.0


def judge_negatives(good):
    """One result row for the whole scan: (state, text, frames, worst frame)."""
    found = []
    for r in good:
        m = compare_negatives(r)
        if m is None:
            continue
        actual, expected, depth, plate_depth = m
        tiny = 0.0002
        many = (actual + tiny) / (expected + tiny)
        deep = (depth + 0.0002) / (plate_depth + 0.0002) if actual > tiny else 1.0
        level = max(many, deep)
        state = FAIL if level > 4 else REVIEW if level > 1.6 or many < 0.5 else PASS
        found.append((r["frame"], state, many, deep, actual, expected))
    if not found:
        return SKIP, "Negative noise match (the plate has almost none to compare with)", [], None
    hits = [f for f in found if f[1] != PASS]
    if not hits:
        mid = found[len(found) // 2]
        return PASS, "Negative noise matches the plate (%s, expected %s)" % (percent(mid[4]), percent(mid[5])), [], None
    w = max(hits, key=lambda f: (f[1] == FAIL, max(f[2], f[3], 1 / max(f[2], 0.01))))
    times = lambda x: "over 20x" if x > 20 else "%.1fx" % x
    if w[2] < 0.5 and w[3] <= 1.6:
        text = ("The plate's negative noise is gone, shadows may be clamped" if w[4] < 0.0002 else
                "Shadow noise missing: only %d%% of the negatives the plate would have" % round(w[2] * 100))
    elif w[3] > w[2]:
        text = "Negatives go %s deeper than the plate" % times(w[3])
    else:
        text = "%s more negatives than the plate at the same brightness" % times(w[2])
    return w[1], text, [f[0] for f in hits], w[0]


def judge(rows, new_only=True, allow_bbox=0, step=1, found=None):
    """Turn measured frames into a list of results, worst first."""
    good = [r for r in rows if "error" not in r]
    bad = [r for r in rows if "error" in r]
    res = []

    def add(state, text, view, frames=(), worst=None, matte=None):
        res.append({"state": state, "text": text, "view": view, "frames": list(frames), "worst": worst, "matte": matte})

    if bad:
        add(FAIL, "Frames that could not be read: %d" % len(bad), 0, [r["frame"] for r in bad], bad[0]["frame"])
    elif good:
        add(PASS, "Every scanned frame could be read", 0)
    if not good:
        return res
    has_ref = good[0]["hasref"]
    same_size = all(r["size"] == r["refsize"] for r in good)
    new = "new " if new_only and has_ref else ""

    def check(key, value, found, clean, view, needs_ref=False):
        if needs_ref and not (has_ref and same_size):
            add(SKIP, clean + (" (needs a reference)" if not has_ref else " (sizes differ)"), view)
            return
        review, fail = LIMITS[key]
        hits = [r for r in good if value(r) > review]
        if not hits:
            add(PASS, clean, view)
            return
        worst = max(hits, key=value)
        state = FAIL if fail is not None and value(worst) > fail else REVIEW
        size = percent(value(worst))
        add(state, "%s, %s%s of frame" % (found, "" if size.startswith("under") else "up to ", size), view,
            [r["frame"] for r in hits], worst["frame"])

    check("nan", lambda r: r["nan"], ("New " if new else "") + "NaN or inf pixels", "No %sNaN or inf pixels" % new, 2)
    check("clamp", lambda r: r["clamp"], "%sclamped or flat areas" % new.capitalize() if new else "Clamped or flat areas",
          "No new clamped areas" if new else "No clamped highlights", 2)
    if has_ref and res[-1]["state"] != PASS and not any(r["lost"] > LIMITS["lost"][0] for r in good):
        add(SKIP, "Highlight range (fix the clamped areas first)", 2)
    else:
        check("lost", lambda r: r["lost"], "Highlights much darker than the reference", "Highlight range kept", 2, True)
    check("neg", lambda r: r["neg"], "Pixels pushed negative" if new else "Negative pixels",
          "Nothing pushed negative" if new else "No negative pixels", 3)
    if has_ref and same_size:
        state, text, frames, worst = judge_negatives(good)
        add(state, text, 3, frames, worst)
    else:
        add(SKIP, "Negative noise match (needs a reference)", 3)
    below = max(r["neg"] for r in good)
    if below > LIMITS["neg"][1] and not any(r["clip"] for r in good):
        add(SKIP, "Clipped shadows (values went below 0 instead)", 3)
    else:
        check("clip", lambda r: r["clip"], ("New s" if new else "S") + "hadows clipped to 0",
              "No %sclipped shadows" % new, 3)
    check("hot", lambda r: r["hot"], ("New v" if new else "V") + "ery bright pixels", "No %svery bright pixels" % new, 4)
    if below > 0.05:
        add(SKIP, "Grain match (fix the negative pixels first)", 1)
    elif has_ref and same_size and max(r["measured"] for r in good) < 0.05:
        add(SKIP, "Grain match (no measurable grain in the reference)", 1)
    else:
        worst = max(good, key=lambda r: max(r["noisy"], r["clean"]))
        check("grain", lambda r: max(r["noisy"], r["clean"]),
              "Grain %s than the reference" % ("stronger" if worst["noisy"] > worst["clean"] else "weaker"),
              "Grain matches the reference", 1, True)

    if not has_ref:
        add(SKIP, "Resolution matches (needs a reference)", 7)
    elif same_size:
        add(PASS, "Resolution matches, %d x %d" % good[0]["size"], 7)
    else:
        r = [r for r in good if r["size"] != r["refsize"]]
        add(FAIL, "Resolution is %d x %d, reference is %d x %d" % (r[0]["size"] + r[0]["refsize"]), 7,
            [x["frame"] for x in r], r[0]["frame"])
    over = [r for r in good if r["over"] > allow_bbox]
    if over:
        w = max(over, key=lambda r: r["over"])
        add(REVIEW, "Bounding box %d px outside format" % round(w["over"]), 7, [r["frame"] for r in over], w["frame"])
    else:
        add(PASS, "Bounding box inside format", 7)
    if len(good) > 1:
        if has_ref and all(r["refmoves"] == 0 and r["moves"] == 0 for r in good[1:]):
            add(SKIP, "Repeated frames (this is a still image)", 0)
        elif step > 1:
            add(SKIP, "Repeated frames (scan every frame to check)", 0)
        else:
            rep = [r for r in good[1:] if r["moves"] == 0 and (r["refmoves"] > 0 or not has_ref)]
            if rep:
                add(REVIEW, "Repeated frames: %d" % len(rep), 0, [r["frame"] for r in rep], rep[0]["frame"])
            else:
                add(PASS, "No repeated frames", 0)
    if found:
        mattes.judge(good, found, add, (REVIEW, PASS), MATTES, percent)
    order = [FAIL, REVIEW, PASS, SKIP]
    return sorted(res, key=lambda r: order.index(r["state"]))


def report_text(title, results):
    lines = ["CBB Crucible QC report", title, summary(results), ""]
    for r in results:
        lines.append("%-8s %s%s" % (r["state"].upper(), r["text"],
                                    "  [%s]" % frames_text(r["frames"]) if r["frames"] else ""))
    return "\n".join(lines)


def summary(results):
    n = lambda s: sum(r["state"] == s for r in results)
    text = "%d fail, %d to review, %d pass" % (n(FAIL), n(REVIEW), n(PASS))
    return text + (", %d skipped" % n(SKIP) if n(SKIP) else "")


# ---------------------------------------------------------------- interface

STYLE = """
QWidget#crucible { background: #242424; }
QLabel { color: #e6e6e6; font-size: 13px; }
QLabel[dim="true"] { color: #9a9a9a; }
QPushButton { color: #e6e6e6; background: #2b2b2b; border: 1px solid #4a4a4a; border-radius: 6px; padding: 5px 10px; font-size: 13px; }
QPushButton:hover { background: #363636; }
QPushButton:checked { color: #7fd6d8; background: #17383a; border-color: #1f8a8c; }
QPushButton:disabled { color: #6a6a6a; background: #282828; border-color: #383838; }
QSlider::groove:horizontal { background: #1c1c1c; height: 6px; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #1f8a8c; border-radius: 3px; }
QSlider::handle:horizontal { background: #e6e6e6; width: 14px; margin: -4px 0; border-radius: 7px; }
QSlider::sub-page:horizontal:disabled { background: #383838; }
QSlider::handle:horizontal:disabled { background: #555555; }
QPushButton#scan { background: #1f8a8c; border-color: #1f8a8c; color: white; font-weight: bold; }
QSpinBox { color: #e6e6e6; background: #1c1c1c; border: 1px solid #4a4a4a; border-radius: 4px; padding: 3px; }
QProgressBar { background: #1c1c1c; border: none; border-radius: 3px; height: 6px; }
QProgressBar::chunk { background: #1f8a8c; border-radius: 3px; }
QScrollArea { border: none; background: transparent; }
QSpinBox::up-button, QSpinBox::down-button { width: 0; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #4a4a4a; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
"""


class Row(QtWidgets.QFrame):
    clicked = QtCore.Signal(dict)

    def __init__(self, result, step):
        super(Row, self).__init__()
        self.result = result
        self.setObjectName("row")
        self.setStyleSheet("QFrame#row{border:none;border-top:1px solid #3a3a3a;} QFrame#row:hover{background:#2d2d2d;}")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip("Show this check in the Viewer")
        box = QtWidgets.QHBoxLayout(self)
        box.setContentsMargins(4, 8, 4, 8)
        fg, bg = COLOURS[result["state"]]
        tag = QtWidgets.QLabel(result["state"])
        tag.setAlignment(QtCore.Qt.AlignCenter)
        tag.setFixedWidth(68)
        tag.setStyleSheet("color:%s;background:%s;border-radius:6px;padding:3px;" % (fg, bg))
        text = QtWidgets.QLabel(result["text"])
        text.setWordWrap(True)
        frames = QtWidgets.QLabel(frames_text(result["frames"], step) if result["frames"] else "")
        frames.setProperty("dim", True)
        box.addWidget(tag)
        box.addWidget(text, 1)
        box.addWidget(frames)

    def mouseReleaseEvent(self, event):
        self.clicked.emit(self.result)


class Timeline(QtWidgets.QWidget):
    picked = QtCore.Signal(int)

    def __init__(self):
        super(Timeline, self).__init__()
        self.setFixedHeight(30)
        self.first, self.last, self.marks = 1, 1, {}

    def load(self, first, last, results, step):
        self.first, self.last, self.step, self.marks = first, last, step, {}
        for state in (REVIEW, FAIL):
            for r in results:
                if r["state"] == state:
                    self.marks.update(dict.fromkeys(r["frames"], state))
        self.update()

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        n = self.last - self.first + 1
        w = float(self.width())
        p.fillRect(QtCore.QRectF(0, 4, w, 8), QtGui.QColor("#383838"))
        for f, state in self.marks.items():
            x = (f - self.first) / float(n) * w
            p.fillRect(QtCore.QRectF(x, 4, max(w / n * self.step, 2), 8),
                       QtGui.QColor("#e04848" if state == FAIL else "#c98a24"))
        p.setPen(QtGui.QColor("#9a9a9a"))
        p.drawText(QtCore.QRectF(0, 14, w, 16), QtCore.Qt.AlignLeft, str(self.first))
        if n > 1:
            p.drawText(QtCore.QRectF(0, 14, w, 16), QtCore.Qt.AlignRight, str(self.last))

    def mousePressEvent(self, event):
        x = event.position().x() if hasattr(event, "position") else event.x()
        n = self.last - self.first + 1
        self.picked.emit(max(self.first, min(self.last, self.first + int(x / max(self.width(), 1) * n))))


class WipeSlider(QtWidgets.QSlider):
    """Goes straight to where you click, and leaves the arrow keys to the mattes."""

    def __init__(self):
        super(WipeSlider, self).__init__(QtCore.Qt.Horizontal)
        self.setRange(0, 1000)
        self.setFixedWidth(300)
        self.setFocusPolicy(QtCore.Qt.NoFocus)

    def jump(self, event):
        x = event.position().x() if hasattr(event, "position") else event.x()
        self.setValue(int(round(1000 * min(max((x - 7) / float(self.width() - 14), 0), 1))))

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.setSliderDown(True)
            self.jump(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self.jump(event)

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)

    def wheelEvent(self, event):
        event.ignore()


class CruciblePanel(QtWidgets.QWidget):

    def __init__(self, parent=None):
        super(CruciblePanel, self).__init__(parent)
        self.setObjectName("crucible")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setStyleSheet(STYLE)
        self.setWindowTitle("CBB Crucible")
        self.name, self.results, self.busy, self.stop = None, [], False, False
        self.held, self.lit = None, None
        main = QtWidgets.QVBoxLayout(self)
        main.setContentsMargins(18, 16, 18, 14)
        main.setSpacing(10)

        top = QtWidgets.QHBoxLayout()
        head = QtWidgets.QLabel("Crucible")
        head.setStyleSheet("font-size:17px;font-weight:bold;")
        self.shot = self.dim("")
        top.addWidget(head)
        top.addStretch(1)
        top.addWidget(self.shot)
        main.addLayout(top)

        self.refs = self.buttons(main, "Compare to", ["Lineup", "Last approved"], self.set_ref)
        self.views = self.buttons(main, "View", VIEWS, self.set_view, 5, True)
        self.make_strip(main)
        self.flip = QtWidgets.QPushButton("Flip to reference  F")
        self.flip.setCheckable(True)
        self.flip.clicked.connect(lambda on: self.set_knob("tcShowRef", on))
        self.marks = QtWidgets.QPushButton("Mark problem pixels  M")
        self.marks.setCheckable(True)
        self.marks.setToolTip("The coloured tint in Grain, Darks and Brights. Turn it off to see the picture underneath.")
        self.marks.clicked.connect(lambda on: self.set_knob("tcOverlay", on))
        self.add_row(main, "Layout", [self.flip, self.marks])
        self.wipe = WipeSlider()
        self.wipe.setToolTip("Reference on the left, comp on the right.")
        self.wipe.valueChanged.connect(self.set_wipe)
        self.wipe_off = QtWidgets.QPushButton("Off")
        self.wipe_off.setToolTip("Back to all comp")
        self.wipe_off.clicked.connect(lambda: self.wipe.setValue(0))
        self.add_row(main, "Wipe", [self.wipe, self.wipe_off])

        self.start, self.end, self.step = QtWidgets.QSpinBox(), QtWidgets.QSpinBox(), QtWidgets.QSpinBox()
        for s in (self.start, self.end):
            s.setRange(-99999, 9999999)
        self.step.setRange(1, 1000)
        self.step.setToolTip("1 scans every frame. 10 scans every tenth, for a quick look.")
        self.add_row(main, "Frames", [self.start, self.dim("to"), self.end, self.dim("every"), self.step])
        self.scan_btn = QtWidgets.QPushButton("Scan shot")
        self.scan_btn.setObjectName("scan")
        self.scan_btn.clicked.connect(self.scan_or_stop)
        self.one_btn = QtWidgets.QPushButton("This frame")
        self.one_btn.clicked.connect(lambda: self.scan([nuke.frame()]))
        self.live = QtWidgets.QPushButton("Live")
        self.live.setCheckable(True)
        self.live.setToolTip("Measures the current frame again whenever the frame, inputs or settings change.")
        self.live.clicked.connect(self.live_changed)
        reset = QtWidgets.QPushButton("Reset")
        reset.setToolTip("Clear the results and Nuke's memory cache, and reload the Reads feeding this node.")
        reset.clicked.connect(self.reset)
        pick = QtWidgets.QPushButton("Use selected")
        pick.setToolTip("Point the panel at the selected CBB_Crucible node")
        pick.clicked.connect(self.use_selected)
        self.add_row(main, "", [self.scan_btn, self.one_btn, self.live, reset, pick])
        self.bar = QtWidgets.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.hide()
        main.addWidget(self.bar)

        line = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Scan results")
        title.setStyleSheet("font-weight:bold;")
        self.sum = self.dim("Not scanned yet")
        line.addWidget(title)
        line.addStretch(1)
        line.addWidget(self.sum)
        main.addLayout(line)
        self.note = self.dim("")
        self.note.setWordWrap(True)
        self.note.hide()
        main.addWidget(self.note)

        self.list = QtWidgets.QVBoxLayout()
        self.list.setSpacing(0)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.holder = holder = QtWidgets.QWidget()
        holder.setStyleSheet("background:transparent;")
        outer = QtWidgets.QVBoxLayout(holder)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(self.list)
        outer.addStretch(1)
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(holder)
        main.addWidget(area, 1)
        self.time = Timeline()
        self.time.picked.connect(nuke.frame)
        self.time.hide()
        main.addWidget(self.time)
        foot = QtWidgets.QHBoxLayout()
        foot.addWidget(self.dim("CBB Crucible v1.5 test"))
        foot.addStretch(1)
        copy = QtWidgets.QPushButton("Copy report")
        copy.clicked.connect(self.copy)
        foot.addWidget(copy)
        main.addLayout(foot)
        for i in range(len(VIEWS)):
            self.key(str(i + 1), lambda i=i: self.set_view(i))
        self.key("F", self.flip.click)
        self.key("M", self.marks.click)
        self.key("Left", lambda: self.next_matte(-1))
        self.key("Right", lambda: self.next_matte(1))
        self.key("Up", lambda: self.next_look(-1))
        self.key("Down", lambda: self.next_look(1))
        self.last, self.outdated, self.pending, self.auto_range = None, False, False, None
        self.watch = QtCore.QTimer(self)
        self.watch.setInterval(700)
        self.watch.timeout.connect(self.check_changes)
        self.resize(560, 820)

    # small helpers
    def dim(self, text):
        label = QtWidgets.QLabel(text)
        label.setProperty("dim", True)
        return label

    def key(self, key, fn):
        s = QtGui.QShortcut if hasattr(QtGui, "QShortcut") else QtWidgets.QShortcut
        s(QtGui.QKeySequence(key), self, fn, context=QtCore.Qt.WidgetWithChildrenShortcut)

    def add_row(self, main, label, widgets):
        row = QtWidgets.QHBoxLayout()
        name = self.dim(label)
        name.setFixedWidth(82)
        row.addWidget(name)
        for w in widgets:
            row.addWidget(w)
        row.addStretch(1)
        main.addLayout(row)

    def buttons(self, main, label, names, fn, columns=9, numbers=False):
        row = QtWidgets.QHBoxLayout()
        name = self.dim(label)
        name.setFixedWidth(82)
        row.addWidget(name, 0, QtCore.Qt.AlignTop)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(6)
        out = []
        for i, n in enumerate(names):
            b = QtWidgets.QPushButton("%s  %d" % (n, i + 1) if numbers else n)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: fn(i))
            grid.addWidget(b, i // columns, i % columns)
            out.append(b)
        row.addLayout(grid)
        row.addStretch(1)
        main.addLayout(row)
        return out

    # mattes
    def make_strip(self, main):
        self.strip = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(self.strip)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        row = QtWidgets.QHBoxLayout()
        name = self.dim("Mattes")
        name.setFixedWidth(82)
        row.addWidget(name, 0, QtCore.Qt.AlignTop)
        self.matte_grid = QtWidgets.QGridLayout()
        self.matte_grid.setSpacing(6)
        row.addLayout(self.matte_grid)
        row.addStretch(1)
        box.addLayout(row)
        self.looks = self.buttons(box, "Show as", LOOKS, self.set_look)
        self.hint = self.dim("Arrow keys: \u2190 \u2192 change the matte, \u2191 \u2193 change how it's shown")
        self.hint.setStyleSheet("font-size:11px;")
        self.hint.setContentsMargins(92, 0, 0, 0)
        self.hint.hide()
        box.addWidget(self.hint)
        self.matte_buttons, self.found = [], None
        self.strip.hide()
        main.addWidget(self.strip)

    def look_for_mattes(self, n):
        """The mattes that reach this node."""
        path = path_of(n)
        if not exists(path + ".ScanMattes"):
            return []
        source = n.input(0) if exists(path + ".input0") else None
        # Indie stops handing out nodes after 10. The Crucible node itself still knows its layers.
        channels = source.channels() if source else n.channels() if exists(path + ".input0") else []
        return mattes.find_mattes(channels)

    def fill_strip(self, n):
        found = self.look_for_mattes(n)
        if found != self.found:
            self.found = found
            for b in self.matte_buttons:
                b.setParent(None)
                b.deleteLater()
            self.matte_buttons = []
            for i, (channel, name) in enumerate(found):
                b = QtWidgets.QPushButton(name)
                b.setCheckable(True)
                b.channel = channel
                b.setToolTip(channel)
                b.clicked.connect(lambda _=False, c=channel: self.set_matte(c))
                self.matte_grid.addWidget(b, i // 6, i % 6)
                self.matte_buttons.append(b)
            self.strip.setVisible(bool(self.matte_buttons))
        now = self.matte(n)
        self.hint.setVisible(int(n["tcView"].getValue()) == MATTES)
        for b in self.matte_buttons:
            b.setChecked(b.channel == now and int(n["tcView"].getValue()) == MATTES)
        for i, b in enumerate(self.looks):
            b.setChecked(self.matte_buttons != [] and i == int(n["tcMatteLook"].getValue()))

    @staticmethod
    def matte(n):
        path = path_of(n) + ".MatteTap.from0"
        return nuke.tcl("value " + path) if exists(path) else ""

    def set_matte(self, channel):
        n = self.node()
        if n:
            nuke.tcl("knob %s.MatteTap.from0 %s" % (path_of(n), channel))
            self.set_knob("tcView", MATTES)

    def set_look(self, i):
        self.set_knob("tcMatteLook", i)
        self.set_view(MATTES)

    def next_matte(self, by):
        n = self.node()
        names = [b.channel for b in self.matte_buttons]
        if n and names:
            now = self.matte(n)
            self.set_matte(names[(names.index(now) + by) % len(names)] if now in names else names[0])

    def next_look(self, by):
        n = self.node()
        if n and self.matte_buttons:
            self.set_look((int(n["tcMatteLook"].getValue()) + by) % len(LOOKS))

    # talking to the node
    def node(self, quiet=False):
        n = nuke.toNode(self.name) if self.name else None
        if n is None and self.held is not None:
            # Indie and Non-commercial stop handing out nodes after 10, so use the one we have
            try:
                n = self.held if exists("root." + self.held.fullName()) else None
            except Exception:
                n = None
        if not is_crucible(n):
            if not quiet:
                self.say("No CBB_Crucible node. Select one and press Use selected.")
            return None
        return n

    def say(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def use_selected(self):
        try:
            n = nuke.selectedNode()
        except ValueError:
            n = None
        self.attach(n)

    def attach(self, node):
        if not is_crucible(node):
            self.say("Select a CBB_Crucible node first." if not (nuke.env.get("indie") or nuke.env.get("nc")) else
                     "Select a CBB_Crucible node first. If one is selected, this Nuke licence has used up "
                     "its 10 nodes for Python. Save and restart Nuke.")
            return
        if self.busy:
            return
        self.name, self.held = node.fullName(), node
        self.set_range(node)
        self.clear()
        self.refresh()

    def set_range(self, node):
        first, last = int(node.firstFrame()), int(node.lastFrame())
        if self.auto_range is None or self.auto_range == (self.start.value(), self.end.value(), self.name) or self.auto_range[2] != self.name:
            self.start.setValue(first)
            self.end.setValue(last)
        self.auto_range = (first, last, self.name)

    def clear(self):
        self.results, self.outdated, self.pending = [], False, False
        self.show_results([], 1, 1, 1)
        self.sum.setText("Not scanned yet")
        self.say("")
        n = self.node(True)
        self.last = (nuke.frame(),) + fingerprint(n) if n else None

    def reset(self):
        """Forget everything: results, Nuke's cached images, and old versions of the files."""
        if self.busy:
            return
        self.live.setChecked(False)
        n = self.node()
        if not n:
            return
        reads = reload_sources(n)
        try:
            nuke.clearRAMCache()
        except Exception:
            pass
        self.auto_range = None
        self.set_range(n)
        self.clear()
        self.refresh()
        self.say("Reset. Cache cleared, %d Read%s reloaded." % (reads, "" if reads == 1 else "s"))

    # noticing changes
    def showEvent(self, event):
        self.watch.start()
        super(CruciblePanel, self).showEvent(event)

    def hideEvent(self, event):
        self.watch.stop()
        self.live.setChecked(False)
        super(CruciblePanel, self).hideEvent(event)

    def live_changed(self, on):
        if on:
            self.scan([nuke.frame()])

    def check_changes(self):
        """Runs while the panel is open. Old results are never left looking current."""
        n = self.node(True)
        if self.busy or not n:
            return
        now = (nuke.frame(),) + fingerprint(n)
        old, self.last = self.last, now
        if self.shown(n) != self.lit:
            self.refresh()              # the View menu was changed on the node itself
        if old is None:
            return
        moved = now[0] != old[0]
        changed = now[1] != old[1] or (not moved and now[2] != old[2])
        if now[1] != old[1]:
            self.set_range(n)
            self.refresh()
        elif now[2] != old[2]:
            self.fill_strip(n)          # a matte may have been added or removed upstream
        if self.live.isChecked():
            # wait until things hold still for one tick, so dragging a slider doesn't queue scans
            if changed or moved:
                self.pending = True
            elif self.pending:
                self.pending = False
                self.scan([now[0]])
        elif changed and self.results and not self.outdated:
            self.outdated = True
            self.sum.setText("OUT OF DATE")
            self.say("Something changed since this scan. Scan again to update the results.")
            self.fade(True)

    def fade(self, on):
        for w in (self.holder, self.time):
            effect = QtWidgets.QGraphicsOpacityEffect(w)
            effect.setOpacity(0.35 if on else 1.0)
            w.setGraphicsEffect(effect if on else None)

    @staticmethod
    def shown(n):
        look = n.knob("tcMatteLook")
        return (int(n["tcView"].getValue()), int(n["tcRef"].getValue()), bool(n["tcShowRef"].value()),
                CruciblePanel.matte(n), int(look.getValue()) if look else 0, float(n["tcWipe"].value()),
                bool(n["tcOverlay"].value()))

    def refresh(self):
        n = self.node(True)
        if not n:
            return
        self.lit = self.shown(n)
        for i, b in enumerate(self.views):
            b.setChecked(i == int(n["tcView"].getValue()))
        for i, b in enumerate(self.refs):
            b.setChecked(i == int(n["tcRef"].getValue()))
        self.flip.setChecked(bool(n["tcShowRef"].value()))
        self.marks.setChecked(bool(n["tcOverlay"].value()))
        self.marks.setEnabled(int(n["tcView"].getValue()) in MARKED)
        self.wipe.blockSignals(True)
        self.wipe.setValue(int(round(1000 * n["tcWipe"].value())))
        self.wipe.blockSignals(False)
        works = int(n["tcView"].getValue()) not in NO_WIPE
        self.wipe.setEnabled(works)
        self.wipe_off.setEnabled(works and self.wipe.value() > 0)
        self.fill_strip(n)
        try:
            path = n.metadata("input/filename") or ""
        except Exception:
            path = ""
        self.shot.setText(os.path.basename(path) or self.name)

    def set_knob(self, knob, value):
        n = self.node()
        if n:
            n[knob].setValue(value)
        self.refresh()

    def set_wipe(self, value):
        n = self.node()
        if n:
            if n["tcShowRef"].value():
                n["tcShowRef"].setValue(False)      # the full reference would hide the wipe
            n["tcWipe"].setValue(value / 1000.0)
            self.refresh()

    def set_view(self, i):
        n = self.node(True)
        if i == MATTES and n and self.matte(n) not in [b.channel for b in self.matte_buttons]:
            if self.matte_buttons:
                return self.set_matte(self.matte_buttons[0].channel)
            self.say("No mattes in this comp. If there should be, check that the Read or the Merges keep all channels.")
            return
        self.set_knob("tcView", i)

    def set_ref(self, i):
        self.set_knob("tcRef", i)
        self.check_changes()

    def go_to(self, result):
        if result.get("matte"):
            self.set_matte(result["matte"])
        else:
            self.set_view(result["view"])
        if result["worst"] is not None:
            nuke.frame(result["worst"])

    # scanning
    def scan_or_stop(self):
        if self.busy:
            self.stop = True
            return
        self.live.setChecked(False)
        a, b = sorted((self.start.value(), self.end.value()))
        self.scan(list(range(a, b + 1, self.step.value())), self.step.value())

    def scan(self, frames, step=1):
        n = self.node()
        if not n or self.busy:
            return
        if not exists(path_of(n) + ".ScanZonesC"):
            self.say("This node is from an older version of Crucible. Make a new one and scan that.")
            return
        self.busy, self.stop = True, False
        self.scan_btn.setText("Stop")
        self.one_btn.setEnabled(False)
        self.bar.setRange(0, len(frames))
        self.bar.setValue(0)
        self.bar.show()
        self.say("")
        self.fill_strip(n)
        found = self.found
        rows, stale = [], ""
        try:
            for i, f in enumerate(frames):
                self.sum.setText("Frame %d of %d" % (i + 1, len(frames)))
                QtWidgets.QApplication.processEvents()
                if self.stop:
                    break
                rows.append(scan_frame(n, f, found))
                self.bar.setValue(i + 1)
        except RuntimeError:
            self.stop = True
        except StaleError as err:
            rows, stale = [], str(err)
        finally:
            self.busy = False
            self.scan_btn.setText("Scan shot")
            self.one_btn.setEnabled(True)
            self.bar.hide()
        self.last = None        # Nuke still describes the last frame scanned here, so compare from the next tick
        self.outdated = self.pending = False
        if not rows:
            self.results = []
            self.show_results([], 1, 1, 1)
            self.sum.setText("No result" if stale else "Stopped")
            if stale:
                self.live.setChecked(False)
                self.say("Nuke did not return a new measurement (%s). Press Reset and scan again." % stale)
            return
        new_only = bool(n["tcNew"].value())
        self.results = judge(rows, new_only, n["tcBBoxAllow"].value(), step, found)
        self.show_results(self.results, rows[0]["frame"], rows[-1]["frame"], step)
        self.sum.setText(summary(self.results))
        notes = []
        if self.stop:
            notes.append("Stopped early. Only frames %d to %d were checked." % (rows[0]["frame"], rows[-1]["frame"]))
        if not new_only:
            notes.append("New problems only is off, so problems already in the plate are counted too.")
        good = [r for r in rows if "error" not in r]
        if good and good[0]["hasref"]:
            most = max(r["changed"] for r in good)
            notes.append("Comp is identical to the reference." if most == 0 else
                         "Comp differs from the reference in up to %s of the frame." % percent(most))
        notes.append("Measured at %s." % time.strftime("%H:%M:%S"))
        self.say("  ".join(notes))
        self.refresh()

    def show_results(self, results, first, last, step):
        self.fade(False)
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        for r in results:
            row = Row(r, step)
            row.clicked.connect(self.go_to)
            self.list.addWidget(row)
        self.time.load(first, last, results, step)
        self.time.setVisible(bool(results))

    def copy(self):
        if not self.results:
            self.say("Scan first, then copy the report.")
            return
        QtWidgets.QApplication.clipboard().setText(report_text(self.shot.text(), self.results))
        self.say("Report copied.")


_window = None


def shut_down():
    """Close the panel and its timer before Nuke takes the interface apart."""
    global _window
    if _window is not None:
        try:
            _window.stop = True
            _window.watch.stop()
            _window.close()
        except RuntimeError:
            pass                        # Nuke got there first and has already removed the window
        _window = None


def show(node=None):
    global _window
    if _window is None:
        parent = next((w for w in QtWidgets.QApplication.topLevelWidgets()
                       if w.metaObject().className() == "Foundry::UI::DockMainWindow"), None)
        _window = CruciblePanel(parent)
        _window.setWindowFlags(QtCore.Qt.Window)
        QtWidgets.QApplication.instance().aboutToQuit.connect(shut_down)
    # Always start clean: the node asked for, else the selected one, else the one used last.
    if node is None:
        try:
            node = nuke.selectedNode()
        except ValueError:
            pass
    if not is_crucible(node):
        node = _window.node(True)
    _window.attach(node)
    _window.show()
    _window.raise_()
    return _window
