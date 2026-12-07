# FAQ and troubleshooting

## Is CTk Studio free for commercial work?

Yes. It is MIT licensed, and the apps you build with it are yours.

## Does an exported app need CTk Studio?

No. It needs Python and `customtkinter`. Install `tkinterdnd2` as well if the app uses FileUpload drag and drop.

## Can I edit the exported code?

Yes. In a project export, edit `app.py` and leave `generated_ui.py` to the designer. In a single-file export, edit
anything outside the `# region: generated` markers.

## My project uses an extra package. Will preview find it?

With the pip version, yes, if the package is installed in the same environment. The Windows download includes the standard
library, CustomTkinter and tkinterdnd2 only, so use the pip version for projects that need other packages.

## Can I make an .exe?

CTk Studio does not package apps. The exported code is normal CustomTkinter, so follow the
[CustomTkinter packaging guide](https://customtkinter.tomschimansky.com/documentation/packaging).

## Does it work with plain Tkinter, PyQt or Kivy?

No, it is made for CustomTkinter.

## My widgets do not stretch when the window is resized

The designer uses fixed positions. Call `self.resizable(False, False)` in `setup(self)`, or change the layout calls in
the exported code.

## I changed my custom code but the exported app is the same

Re-exporting keeps an existing `app.py` so your edits are safe. Export to a new folder, or edit `app.py` directly.

## The exported app fails with `'App' object has no attribute ...`

The design uses a handler that your kept `app.py` does not have. Add the method, or export to a new folder.

## Export stops with "generated-region markers missing"

The single file you are exporting over has lost its `# region: generated` or `# endregion` line. Nothing was changed.
Restore the line or choose another file name.

## Dropping files on FileUpload does nothing

Install the optional package with `pip install tkinterdnd2` in the environment that runs the app. On Windows, files
cannot be dragged from a normal Explorer window onto an app that runs as administrator.

## The canvas looks smaller than the real window

It is zoomed to fit. Press `Ctrl+1` for 100%. Zoom never changes the design.

## Large designs feel slow

Editing stays quick, but opening and zooming draw every widget again. In our test on one Windows 11 PC, a design with 200
buttons took 1.4 seconds to open.

## Something else is wrong

[Open an issue](https://github.com/Mahdi-hasan-shuvo/ctkstudio/issues) with the text from the **Output** tab and, if you
can share it, the `.vcts.json` file.
