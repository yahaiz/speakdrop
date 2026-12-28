"""Render real screenshots of TinyASR Desktop UI widgets for documentation."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from app.config import Settings
from app.i18n import is_rtl, tr
from app.ui.pill import FloatingPill
from app.ui.settings import SettingsDialog

ASSETS = ROOT / "docs" / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)


def save_widget_on_backdrop(widget, out_path: Path, bg: QColor) -> None:
    if hasattr(widget, "snap_visible"):
        widget.snap_visible()
    else:
        widget.show()
        widget.repaint()
    snap = widget.grab()
    pad = 16
    canvas = QPixmap(snap.width() + pad * 2, snap.height() + pad * 2)
    canvas.fill(bg)
    p = QPainter(canvas)
    p.drawPixmap(pad, pad, snap)
    p.end()
    canvas.save(str(out_path))
    widget.hide()


def main() -> int:
    app = QApplication(sys.argv)

    # 1. Floating Pill (Listening with live waveform + bilingual preview)
    pill_en = FloatingPill()
    pill_en.apply_style("obsidian", rtl=True, position_mode="bottom-center")
    pill_en.set_level(0.78)
    pill_en._bars = [0.28, 0.56, 0.88, 0.62, 0.96, 0.72, 0.44, 0.68, 0.30]
    pill_en.show_state(
        "listening",
        tr("fa", "pill_listening"),
        hint_text=tr("fa", "pill_hold_hint", hotkey="Alt + Space"),
        preview_text="اگر یال a را به b وصل کنیم، گراف connected می‌شود.",
    )
    pill_en.setWindowOpacity(1.0)
    save_widget_on_backdrop(pill_en, ASSETS / "pill-listening-dark.png", QColor("#0B0E14"))

    # 2. Floating Pill (Done checkmark state)
    pill_done = FloatingPill()
    pill_done.apply_style("obsidian", rtl=False, position_mode="bottom-center")
    pill_done.show_state("done", tr("en", "pill_done"), preview_text="")
    pill_done._done_progress = 0.5
    pill_done.setWindowOpacity(1.0)
    save_widget_on_backdrop(pill_done, ASSETS / "pill-done-dark.png", QColor("#0B0E14"))

    # 3. Settings dialog (Persian RTL, Dark)
    s_fa = Settings(ui_lang="fa", theme="dark", model_file="en-fa.tzf", recording_mode="hold")
    dlg_fa = SettingsDialog(s_fa)
    dlg_fa.resize(520, 660)
    dlg_fa.show()
    app.processEvents()
    dlg_fa.grab().save(str(ASSETS / "settings-fa-dark.png"))

    # 4. Settings dialog (English LTR, Light)
    s_en = Settings(ui_lang="en", theme="light", model_file="en-fa.tzf", recording_mode="hold")
    dlg_en = SettingsDialog(s_en)
    dlg_en.resize(520, 660)
    dlg_en.show()
    app.processEvents()
    dlg_en.grab().save(str(ASSETS / "settings-en-light.png"))

    print("Saved screenshots:", sorted(p.name for p in ASSETS.glob("*.png")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
