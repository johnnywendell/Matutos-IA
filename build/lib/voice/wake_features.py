"""Entrada PCM e janelas de características dos modelos ONNX usados pelo Matuto."""

BLOCK_SAMPLES = 1280
MEL_OVERLAP = 480
MEL_WINDOW = 76
MEL_BANDS = 32
MEL_HOP = 8


class WakeFeatures:
    def __init__(self, np, mel, embedding, frames):
        self.np, self.mel, self.embedding, self.frames = np, mel, embedding, frames

    def _spectrogram(self, pcm):
        return self.mel.run(None, {"input": pcm.astype(self.np.float32)[None, :]})[0].reshape(-1, MEL_BANDS) / 10 + 2

    def _embedding(self, windows):
        return self.embedding.run(None, {"input_1": windows.astype(self.np.float32)[..., None]})[0]

    def reset(self):
        np = self.np
        self.overlap = np.empty(0, dtype=np.int16)
        self.spectrogram = np.ones((MEL_WINDOW, MEL_BANDS), dtype=np.float32)
        # Mesma distribuição de inicialização usada nos ensaios do classificador.
        pcm = np.random.randint(-1000, 1000, 64000).astype(np.int16)
        seed = self._spectrogram(pcm)
        windows = np.stack([seed[i:i + MEL_WINDOW] for i in range(0, len(seed) - MEL_WINDOW + 1, MEL_HOP)])
        encoded = self._embedding(windows)
        self.features = encoded.reshape(len(windows), -1)[-self.frames:]

    def update(self, pcm):
        if pcm.shape != (BLOCK_SAMPLES,):
            raise ValueError("Matuto requer blocos PCM de 80 ms a 16 kHz.")
        np = self.np
        samples = np.concatenate((self.overlap, pcm))
        self.overlap = samples[-MEL_OVERLAP:].copy()
        current = self._spectrogram(samples)
        self.spectrogram = np.concatenate((self.spectrogram, current))[-MEL_WINDOW:]
        feature = self._embedding(self.spectrogram[None, ...]).reshape(1, -1)
        self.features = np.concatenate((self.features[1:], feature))
        return self.features[None, ...]
