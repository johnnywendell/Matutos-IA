"""Coletor Qt local, independente do Harness."""
import argparse
import sys
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from corpus import NEGATIVES, RATE, collected, plan, save


class Collector(QWidget):
    def __init__(self, root, audio, device=None):
        super().__init__()
        self.root, self.audio, self.device = root, audio, device
        self.pcm = self.recording = self.playback = None
        self.setWindowTitle("Matuto · Coleta de áudio")
        layout = QVBoxLayout(self)
        self.session, self.mode = QComboBox(), QComboBox()
        self.session.addItems(["Sessão 1 · Ambiente silencioso", "Sessão 2 · Ambiente habitual"])
        self.mode.addItems(["Positivos", "Palavras semelhantes", "Fala contínua"])
        for selection in (self.session, self.mode):
            layout.addWidget(selection)
            selection.currentIndexChanged.connect(self.refresh)
        self.prompt, self.status = QLabel(), QLabel()
        self.prompt.setWordWrap(True)
        self.status.setWordWrap(True)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Condições da sessão, distância ou ruído (opcional)")
        self.progress = QProgressBar()
        layout.addWidget(self.prompt)
        layout.addWidget(self.notes)
        layout.addWidget(self.progress)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.record = self.button(row, "Gravar", self.start)
        self.stop = self.button(row, "Parar gravação", self.finish)
        self.hear = self.button(row, "Ouvir", self.listen)
        self.discard = self.button(row, "Descartar", self.clear)
        self.accept = self.button(row, "Aceitar e salvar", self.commit)
        layout.addWidget(self.status)
        self.timer = QTimer(self, interval=80)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.refresh()
        self.resize(650, 245)

    def button(self, row, label, action):
        button = QPushButton(label)
        button.clicked.connect(action)
        row.addWidget(button)
        return button

    def refresh(self):
        session, mode = self.session.currentIndex() + 1, self.mode.currentIndex()
        records = [record for record in collected(self.root) if record["session"] == session]
        positives = {record["id"] for record in records if record["label"] == 1}
        self.item = next((item for item in plan(session) if item["id"] not in positives), None)
        self.progress.setRange(0, 40)
        self.progress.setValue(len(positives))
        self.progress.setFormat(f"Positivos da sessão {session} · %v/%m")
        if mode:
            variant = "semelhante" if mode == 1 else "continua"
            entries = [record for record in records if record["variant"] == variant]
            prompt = NEGATIVES[len(entries) % len(NEGATIVES)] if mode == 1 else "Fale normalmente, sem dizer a ativação."
            self.progress.setFormat(f"Positivos · %v/%m | {len(entries)} trechos deste modo")
            self.item = {"id": f"s{session}-n-{uuid4().hex}", "session": session, "speaker": "operador", "label": 0,
                         "variant": variant, "prompt": prompt, "split": "train" if session == 1 else "test",
                         "seconds": 3 if mode == 1 else 60}
        if self.item:
            hints = {"o": "Use a variante com O final, se soar natural.", "u": "Use a variante com U final, se soar natural.",
                     "natural": "Diga a palavra como você diria normalmente.", "comando": "Diga a palavra e emende o comando."}
            self.prompt.setText(f"{self.item['prompt']}\n{hints.get(self.item['variant'], '')}")
        else:
            self.prompt.setText("Sessão concluída. Selecione outra sessão ou grave exemplos negativos.")
        self.controls()

    def controls(self):
        idle = self.recording is None and self.playback is None
        clean = idle and self.pcm is None
        self.record.setEnabled(clean and self.item is not None)
        self.stop.setEnabled(self.recording is not None)
        for button in (self.hear, self.discard, self.accept):
            button.setEnabled(idle and self.pcm is not None)
        self.session.setEnabled(clean)
        self.mode.setEnabled(clean)

    def start(self):
        self.blocks, self.frames, self.error = [], 0, None
        self.limit = self.item["seconds"] * RATE

        def receive(data, frames, timing, status):
            if status:
                self.error = str(status)
            if self.frames < self.limit:
                self.blocks.append(bytes(data)[:2 * (self.limit - self.frames)])
                self.frames += frames

        try:
            self.recording = self.audio.RawInputStream(samplerate=RATE, channels=1, dtype="int16",
                                                       device=self.device, callback=receive)
            self.recording.start()
            self.status.setText("Gravando. Pode falar.")
        except Exception as exc:
            self.close_stream("recording")
            self.status.setText(str(exc))
        self.controls()

    def close_stream(self, name):
        stream = getattr(self, name)
        setattr(self, name, None)
        if stream is not None:
            stream.close()

    def tick(self):
        if self.recording:
            if self.error or self.frames >= self.limit or not self.recording.active:
                self.finish()
            else:
                self.status.setText(f"Gravando · {self.frames / RATE:.1f}/{self.limit / RATE:.0f} s")
        if self.playback and not self.playback.active:
            self.close_stream("playback")
            self.controls()

    def finish(self):
        if self.recording is None:
            return
        minimum = 4 if self.item["variant"] == "comando" else 2
        if not self.recording.active and self.frames < self.limit:
            self.error = self.error or "A captura foi interrompida. Grave novamente."
        self.close_stream("recording")
        if self.frames < minimum * RATE:
            self.error = self.error or f"Amostra curta. Grave pelo menos {minimum} segundos."
        self.pcm = None if self.error else b"".join(self.blocks) or None
        self.status.setText(self.error or "Ouça a amostra, aceite para salvar ou descarte para repetir.")
        self.controls()

    def listen(self):
        offset = 0

        def play(data, frames, timing, status):
            nonlocal offset
            chunk = self.pcm[offset:offset + 2 * frames]
            data[:] = chunk.ljust(2 * frames, b"\0")
            offset += len(chunk)
            if offset >= len(self.pcm):
                raise self.audio.CallbackStop

        try:
            self.playback = self.audio.RawOutputStream(samplerate=RATE, channels=1, dtype="int16", callback=play)
            self.playback.start()
        except Exception as exc:
            self.close_stream("playback")
            self.status.setText(str(exc))
        self.controls()

    def clear(self):
        self.pcm = None
        self.status.setText("Amostra descartada. Pode gravar novamente.")
        self.controls()

    def commit(self):
        try:
            save(self.root, {**self.item, "notes": self.notes.text()}, self.pcm)
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        self.pcm = None
        self.status.setText("Amostra salva localmente.")
        self.refresh()

    def closeEvent(self, event):
        self.close_stream("recording")
        self.close_stream("playback")
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).parent / "work" / "phonetic" / "operator")
    parser.add_argument("--device", type=int, help="ID da entrada PortAudio")
    args = parser.parse_args()

    import sounddevice

    args.data.mkdir(mode=0o700, parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    lock = QLockFile(str(args.data / ".collect.lock"))
    if not lock.tryLock(0):
        parser.error("Já há um coletor usando este diretório.")
    window = Collector(args.data, sounddevice, args.device)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
