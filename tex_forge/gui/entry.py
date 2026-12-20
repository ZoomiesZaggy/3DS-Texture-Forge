"""GUI entry point: `python -m tex_forge.gui.entry`.

Launches the Forge console (`forge_window.ForgeWindow`). The HOME Menu
window remains in `home_menu.py`. The vendored v1 UI (`_gui_app_v1.py`)
stays in the tree as a reference.
"""

from __future__ import annotations


def main() -> int:
    # Import inside the function so callers without PySide6 can still import
    # tex_forge.gui (e.g. for backend.py) without immediately failing.
    import sys
    try:
        from PySide6.QtWidgets import QApplication  # noqa: F401
    except ImportError:
        print("PySide6 not installed. Run `pip install tex-forge[gui]`.",
              file=sys.stderr)
        return 1

    from tex_forge.gui.forge_window import main as run_forge
    return run_forge()


if __name__ == "__main__":
    raise SystemExit(main())
