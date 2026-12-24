"""CBB_Crucible: comp QC for Nuke. Works offline, no dependencies."""
import os
import nuke

FOLDER = os.path.dirname(os.path.abspath(__file__))
NK_FILE = os.path.join(FOLDER, "CBB_Crucible.nk")


def create():
    """Paste the node. If a node is selected, it becomes the comp input."""
    nuke.nodePaste(NK_FILE.replace("\\", "/"))


def open_panel(node=None):
    """Open the QC panel on a Crucible node, or on the selected one."""
    import cbb_crucible_panel
    cbb_crucible_panel.show(node)


def install():
    menu = nuke.menu("Nodes").addMenu("CBB", icon="CBB.png")
    menu.addCommand("CBB_Crucible (comp QC)", create, icon="CBB_Crucible.png")
    menu.addCommand("CBB_Crucible QC panel", open_panel, icon="CBB_Crucible.png")
