# CBB_Crucible

Comp QC for Nuke. Compares your comp with its lineup, or with the last approved version, and reports what the comp added.

For Nuke 17 and above. Made by Mark Gordon, [couldbebetter.art](https://couldbebetter.art).

## Install

1. Download `CBB_Crucible.zip` from the [latest release](https://github.com/MultiplyIsNotGain/CBB_Crucible/releases/latest) and unzip it. Windows may put one `CBB_Crucible` folder inside another. You want the one with `menu.py` directly inside it.
2. Open your `.nuke` folder. It is in your user folder. On Windows, press Windows + R and enter `%USERPROFILE%\.nuke`. On Mac and Linux it is `~/.nuke`.
3. Copy the `CBB_Crucible` folder into `.nuke`.
4. Open `init.py` in `.nuke` with a text editor. If there isn't one, make a new text file called `init.py`. In Windows Notepad, set **Save as type** to **All files**, or it may be saved as `init.py.txt`.
5. Add these lines and save. If `import nuke` is already there, only add the second one. Leave anything else in the file as it is.

   ```python
   import nuke
   nuke.pluginAddPath('./CBB_Crucible')
   ```

6. Close Nuke completely and open it again. It is under CBB in the node toolbar, or press Tab and type "crucible" or "qc".

**Nothing there?** Nuke may not warn you if the folder is missing. `.nuke` should contain both `init.py` and `CBB_Crucible/menu.py`.

For how to use it, see the illustrated guide, [Crucible guide.pdf](CBB_Crucible/Crucible%20guide.pdf). [README.txt](CBB_Crucible/README.txt) has the same notes as text.

## Licence

[MIT](LICENSE). Free to use, change and share, including on commercial work. Keep the copyright notice.
