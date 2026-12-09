"""Composição e apresentação local de texto não confiável."""
import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextDocument, QTextDocumentFragment, QTextFrameFormat, QTextOption
from PySide6.QtWidgets import QApplication, QMessageBox, QTextBrowser, QPlainTextEdit

from core.privacy import scrub
from .administration import terminal_text


def details(value):
    def clean(item):
        if isinstance(item, str):
            return terminal_text(item)
        if isinstance(item, dict):
            return {clean(key): clean(field) for key, field in item.items()}
        if isinstance(item, (list, tuple)):
            return [clean(field) for field in item]
        return item

    return json.dumps(clean(scrub(value)), ensure_ascii=False, indent=2)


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
        self.responses = []
        self.expanded = {}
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
        self.responses.clear()
        self.expanded.clear()

    def append_entry(self, title, body="", *, markdown=False, card=None):
        title, body = terminal_text(title), terminal_text(body)
        scrollbar = self.verticalScrollBar()
        bottom = scrollbar.maximum() - scrollbar.value() < 24
        position = scrollbar.value()
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        frame_style = QTextFrameFormat()
        frame_style.setPadding(10)
        frame_style.setTopMargin(8)
        frame_style.setBackground(self.palette().alternateBase() if title.startswith("Você") or card else self.palette().base())
        frame = cursor.insertFrame(frame_style)
        cursor = frame.firstCursorPosition()
        heading = QTextCharFormat()
        heading.setFontWeight(650)
        if title.startswith("Você"):
            heading.setForeground(self.palette().link())
        if card is not None:
            heading.setAnchor(True)
            heading.setAnchorHref(f"assistente-tool:{len(self.cards)}")
            heading.setFontUnderline(True)
            heading.setForeground(self.palette().link())
            self.cards.append((frame, card))
        cursor.insertText(title, heading)
        if markdown and body:
            copy = QTextCharFormat()
            copy.setAnchor(True)
            copy.setAnchorHref(f"assistente-copy:{len(self.responses)}")
            copy.setForeground(self.palette().link())
            self.responses.append(body)
            cursor.insertText("   Copiar resposta", copy)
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
                        elif fragment.charFormat().anchorHref().lower().startswith(("assistente-tool:", "assistente-copy:")):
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

    def createMimeDataFromSelection(self):
        from PySide6.QtCore import QMimeData

        data = QMimeData()
        data.setText(self.textCursor().selection().toPlainText())
        return data

    def activate(self, url):
        if url.scheme() == "assistente-copy":
            offset = url.path()
            if offset.isdecimal() and int(offset) < len(self.responses):
                QApplication.clipboard().setText(self.responses[int(offset)])
        elif url.scheme() == "assistente-tool":
            offset = url.path()
            if offset.isdecimal() and int(offset) < len(self.cards):
                self.toggle_details(int(offset))
        elif url.scheme() in ("http", "https") and url.host():
            box = QMessageBox(QMessageBox.Icon.Information, "Link externo", scrub(url.toDisplayString()), parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            copy = box.addButton("Copiar endereço", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() == copy:
                QApplication.clipboard().setText(scrub(url.toString()))

    def toggle_details(self, index):
        frame, card = self.cards[index]
        cursor = frame.lastCursorPosition()
        if index in self.expanded:
            start = self.expanded.pop(index)
            cursor.setPosition(start.position(), QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
        else:
            start = QTextCursor(cursor)
            start.setKeepPositionOnInsert(True)
            self.expanded[index] = start
            cursor.insertBlock()
            cursor.insertText(details(card), QTextCharFormat())
