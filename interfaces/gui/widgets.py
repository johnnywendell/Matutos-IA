"""Composição e apresentação local de texto não confiável."""
import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextDocument, QTextDocumentFragment, QTextOption
from PySide6.QtWidgets import QApplication, QMessageBox, QTextBrowser, QPlainTextEdit

from core.privacy import scrub


def details(value):
    return json.dumps(scrub(value), ensure_ascii=False, indent=2)


class Composer(QPlainTextEdit):
    send = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() in (
                Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
            self.send.emit()
            return
        super().keyPressEvent(event)


class Transcript(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.cards = []
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.anchorClicked.connect(self.activate)
        self.document().setDocumentMargin(18)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)

    def loadResource(self, kind, url):
        return None

    def reset(self):
        self.clear()
        self.cards.clear()

    def append_entry(self, title, body="", *, markdown=False, card=None):
        scrollbar = self.verticalScrollBar()
        bottom = scrollbar.maximum() - scrollbar.value() < 24
        position = scrollbar.value()
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.document().isEmpty():
            cursor.insertBlock()
            cursor.insertBlock()
        heading = QTextCharFormat()
        heading.setFontWeight(650)
        if title.startswith("Você"):
            heading.setForeground(self.palette().link())
        if card is not None:
            heading.setAnchor(True)
            heading.setAnchorHref(f"assistente-tool:{len(self.cards)}")
            heading.setFontUnderline(True)
            heading.setForeground(self.palette().link())
            self.cards.append(card)
        cursor.insertText(title, heading)
        if body:
            cursor.insertBlock()
            cursor.setCharFormat(QTextCharFormat())
            if markdown:
                parsed = QTextDocument()
                features = (QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                            QTextDocument.MarkdownFeature.MarkdownNoHTML)
                parsed.setMarkdown(body, features)
                # Imagens viram texto antes da composição, inclusive caminhos locais e data URLs.
                images, internal_links = [], []
                block = parsed.begin()
                while block.isValid():
                    iterator = block.begin()
                    while not iterator.atEnd():
                        fragment = iterator.fragment()
                        if fragment.charFormat().isImageFormat():
                            images.append((fragment.position(), fragment.length()))
                        elif fragment.charFormat().anchorHref().lower().startswith("assistente-tool:"):
                            internal_links.append((fragment.position(), fragment.length()))
                        iterator += 1
                    block = block.next()
                for offset, length in internal_links:
                    selection = QTextCursor(parsed)
                    selection.setPosition(offset)
                    selection.setPosition(offset + length, QTextCursor.MoveMode.KeepAnchor)
                    style = QTextCharFormat()
                    style.setAnchor(False)
                    style.setAnchorHref("")
                    selection.mergeCharFormat(style)
                for offset, length in reversed(images):
                    selection = QTextCursor(parsed)
                    selection.setPosition(offset)
                    selection.setPosition(offset + length, QTextCursor.MoveMode.KeepAnchor)
                    selection.insertText("[imagem]", QTextCharFormat())
                cursor.insertFragment(QTextDocumentFragment(parsed))
            else:
                cursor.insertText(body)
        scrollbar.setValue(scrollbar.maximum() if bottom else position)

    def activate(self, url):
        if url.scheme() == "assistente-tool":
            offset = url.path()
            if offset.isdecimal() and int(offset) < len(self.cards):
                self.show_details(self.cards[int(offset)])
        elif url.scheme() in ("http", "https") and url.host():
            box = QMessageBox(QMessageBox.Icon.Information, "Link externo", scrub(url.toDisplayString()), parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            copy = box.addButton("Copiar endereço", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() == copy:
                QApplication.clipboard().setText(scrub(url.toString()))

    def show_details(self, card):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout
        dialog = QDialog(self)
        dialog.setWindowTitle("Detalhes da ferramenta")
        dialog.resize(680, 460)
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit(details(card))
        view.setReadOnly(True)
        layout.addWidget(view)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
