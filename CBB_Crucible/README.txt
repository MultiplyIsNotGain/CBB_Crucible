CBB_Crucible v1.5
CBB tools, by Mark Gordon

Compares a comp with its lineup, or with the last approved version, and
marks technical problems. Built from stock Nuke nodes. Works offline.
For Nuke 17 and above.
Crucible guide.pdf explains it with pictures.


QUICK START

  Drag CBB_Crucible.nk into the node graph, or paste its text there.


INSTALL IN THE MENU

  1. Unzip the download.

  2. Open your .nuke folder.
     Windows:     press Windows + R, enter %USERPROFILE%\.nuke
     Mac, Linux:  ~/.nuke

  3. Copy the CBB_Crucible folder into .nuke.
     If there is one CBB_Crucible folder inside another, copy the inner one.

  4. Open init.py in .nuke, or make a new text file with that name.
     In Notepad, set Save as type to All files when you save.

  5. Add these lines, and leave anything else in the file as it is.

         import nuke
         nuke.pluginAddPath("./CBB_Crucible")

  6. Restart Nuke. Look under CBB in the node toolbar,
     or press Tab and type "crucible" or "qc".

  Nothing there? Check that .nuke contains both of these:

         init.py
         CBB_Crucible/menu.py


QC PANEL

  Press Open QC panel on the node, then Scan shot. It lists every check as
  Pass, Review, Fail or Skipped, with the frames. Click a row to see it in
  the Viewer. Click the bar at the bottom to jump to a frame.
  Live measures the current frame again whenever something changes. If the
  inputs or settings change after a scan, the results fade and say OUT OF
  DATE. Reset clears the results and the memory cache and reloads the Reads,
  for when a file was rendered again under the same name.
  Wipe slides between the reference and the comp. Mark problem pixels turns
  the coloured marks on and off.
  Keys while the panel is active: 1 to 9 change the view, F flips to the
  reference, M turns the marks on and off, and the arrow keys step through
  the mattes. "Every 10" gives a quick look at a long shot.
  The panel needs the installed folder. The node works without it.


INPUTS

  comp       the version you are checking
  lineup     the v0: the plate with retime and repo applied
  approved   the last approved version (optional)


VIEWS

  Comp         untouched
  Grain        boosted; red tint = noisier than reference, blue = cleaner
  Clamped      red = clamped or flat, at any brightness, magenta = NaN or inf,
               yellow = reference is much brighter here
  Darks        cyan = pushed negative, orange = shadows clipped to exactly 0
  Brights      green, yellow, red = above 15, 25, 50
  Saturation   pushed up
  Difference   comp minus reference, with gain
  Format       resolution and bounding box
  Mattes       one matte at a time: black and white, as a red overlay, or as
               a grade through the matte


MATTES

  The panel shows a button for every matte in your comp or render. Click one
  to see it. A scan reports a matte that is empty in every frame scanned,
  values below 0 or above 1, and mattes that overlap.
  Every extra layer counts as a matte, apart from common ones such as depth
  and motion. If your render also holds CG passes, they are listed too.


NEW PROBLEMS ONLY

  On by default. Hides anything the reference already has, so negatives,
  clipping and hot highlights that came with the plate are not reported.


NEGATIVE PIXELS

  Camera noise dips below 0 in the shadows, so negatives alone are not a
  fault. Crucible asks two things:
  - Was it pushed there? Noise averages out to 0 or above. If the local
    average is below 0, a grade or a merge did it. Marked cyan in Darks.
  - Does it match the plate? The panel compares how often, and how deep,
    comp and plate go negative at the same brightness. Too many, too deep
    or too few are all reported.


KNOWN LIMITS

  - Yellow means review, not fail. Covering a bright window with a
    darker element on purpose will also turn yellow.
  - Grain tint needs an area of roughly 50 px or more. Over heavy texture
    or very light grain it can miss doubled grain, or tint good CG blue.
  - Clamped and clipped areas also tint blue in Grain: they have no grain.
  - Thin clamped slivers under 3 px wide are not marked red.
  - Perfectly flat CG or graphics will be marked as clamped.
  - With no reference, only flat areas brighter than 0.5 are marked.
  - Difference needs comp and reference at the same resolution. Check the
    Format view first.
  - Farm renders get the untouched comp. Renders started in the Nuke window
    get whichever view is selected.


CHANGES

  v1.5  Mattes: see every matte in the render, grade through it, and scan
        for empty mattes, values outside 0 to 1, and overlaps.
        Wipe and Mark problem pixels are now in the panel too.
        Fixes results marked OUT OF DATE when nothing had changed.
        Fixes an error printed when Nuke closes.
        Nodes already in your scripts have no Mattes view. Add a new one.
  v1.4.3  Adds an illustrated guide.
          The panel now scans in Nuke Indie. It used to stop at that
          licence's 10-node limit.
          The panel follows the View menu when you change it on the node.
          The Format view shows the reference size instead of raw code.
  v1.4.2  Fixes the KeepBBox errors printed when a node is created.
  v1.4.1  The panel notices changes, never reuses an old measurement, and
          has Live and Reset.
  v1.4  Negative pixels are matched against the noise in the plate.
        Still images skip the repeated frames check.
  v1.3.1  Grading a plate no longer reads as clamping.
          Clipped shadows and grain are skipped when values went negative.
  v1.3  Controls are grouped by check, in collapsible sections.
        The inside of the node is laid out in numbered sections under two
        trunk pipes: blue is the comp, yellow is the reference.
  v1.2.1  New menu icon, shared menu with LensChroma.
  v1.2  QC panel with scan results.
        Clamping is caught at any brightness, not only above 0.5.
        A plate that was already clipped, then clamped lower, is caught.
        The node no longer grows the bounding box.
  v1.1  Renamed from MG_TechCheck.
        Grain mark and lost highlights mark.
        Negatives compared by depth, so new ones next to plate negatives
        still show.
        Brights follows New problems only.
  v1.0  First version.
