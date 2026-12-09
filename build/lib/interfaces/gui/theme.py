"""Paleta e tipografia Qt locais."""
from PySide6.QtGui import QColor, QPalette


def theme(app):
    original = app.palette()

    def apply(preferences):
        palette = QPalette(original)
        if preferences.theme == "dark":
            colors = {
                "Window": "#181c23", "WindowText": "#e5eaf1", "Base": "#11151c", "AlternateBase": "#202631",
                "Text": "#e5eaf1", "Button": "#292f3a", "ButtonText": "#e5eaf1", "BrightText": "#ffb4a9",
                "Highlight": "#335ea4", "HighlightedText": "#ffffff", "Link": "#a7c6ff",
                "ToolTipBase": "#252e3b", "ToolTipText": "#ffffff", "PlaceholderText": "#a8b0bd",
            }
            for role, color in colors.items():
                palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
            for role in ("Text", "WindowText", "ButtonText"):
                palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor("#9aa4b3"))
        app.setPalette(palette)
        font = app.font()
        font.setPointSize(preferences.font_size)
        app.setFont(font)
        app.setStyleSheet("""
            QPushButton, QComboBox { padding: 5px 9px; }
            QPushButton#primary:enabled { background: palette(highlight); color: palette(highlighted-text); }
            QListWidget::item { padding: 7px; }
            QPlainTextEdit { padding: 6px; }
        """)
    return apply
