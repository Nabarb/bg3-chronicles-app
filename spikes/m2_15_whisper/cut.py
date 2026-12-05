"""Copy one track out of a Craig zip and write a 16 kHz mono WAV of a time window.

cut.py <craig.zip> <track member> <start s> <duration s> <out.wav>
"""

import sys
import wave
import zipfile
from pathlib import Path

import av
import numpy as np


def main() -> None:
    zp, member, out = sys.argv[1], sys.argv[2], Path(sys.argv[5])
    start, dur = float(sys.argv[3]), float(sys.argv[4])
    track = out.with_suffix(".aac")
    with zipfile.ZipFile(zp) as z:
        track.write_bytes(z.read(member))  # work on a copy, never on the original
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    pcm = []
    with av.open(str(track)) as container:
        for frame in container.decode(audio=0):
            if frame.time is None or frame.time < start:
                continue
            if frame.time > start + dur:
                break
            pcm += [f.to_ndarray().reshape(-1) for f in resampler.resample(frame)]
    samples = np.concatenate(pcm)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(samples.tobytes())
    print(out, len(samples) / 16000, "s")


if __name__ == "__main__":
    main()
