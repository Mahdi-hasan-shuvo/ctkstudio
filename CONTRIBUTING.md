# Contributing

Bug reports, ideas and pull requests are welcome. Reports from macOS and Linux help most, because the project has only
been tested on Windows 11.

## Set up

```bash
git clone https://github.com/Mahdi-hasan-shuvo/ctkstudio
cd ctkstudio
pip install -e ".[dev]"
pytest
```

`test_gui.py` opens a real window and sends it mouse and keyboard events. It takes about a minute, so leave the window
alone while it runs. For a quick check, use `pytest --ignore=visual_customtkinter_studio/tests/test_gui.py`.

## Pull requests

- Read [the architecture notes](docs/architecture.md) first; they are short.
- Fix a bug together with a test that fails without the fix. For mouse or keyboard behaviour, send real events as
  `test_gui.py` does, because calling a handler directly misses broken bindings.
- Keep `.vcts.json` files from older versions loading.
- Avoid new dependencies where the standard library will do.
- If the interface changed visibly, run `python tools/make_media.py` on Windows to refresh the images.

## Reporting a bug

Include your operating system, Python version, steps to reproduce, and the text from the **Output** tab. A small
`.vcts.json` that shows the problem is ideal.
