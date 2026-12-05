"""Transcribe a WAV with one model, device and precision, with the settings of bg3-whisper.

    bench.py <site-packages> <model> <cuda|cpu> <float16|int8> <in.wav> <out.json> [prompt.txt]

The ``nvidia/*/bin`` folders under ``site-packages`` are added to the DLL search path first.
"""

import glob
import json
import os
import sys
import time
from pathlib import Path


def main() -> None:
    for d in glob.glob(os.path.join(sys.argv[1], "nvidia", "*", "bin")):
        os.add_dll_directory(d)
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    import ctranslate2
    from faster_whisper import WhisperModel

    model, device, compute, wav, out = sys.argv[2:7]
    prompt = Path(sys.argv[7]).read_text("utf-8").strip() if len(sys.argv) > 7 else None
    print("cuda devices:", ctranslate2.get_cuda_device_count(), flush=True)
    threads = (os.cpu_count() or 2) // 2 if device == "cpu" else 0
    t0 = time.time()
    m = WhisperModel(model, device=device, compute_type=compute, cpu_threads=threads)
    t1 = time.time()
    segs, info = m.transcribe(
        wav,
        language="it",
        initial_prompt=prompt,
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False,
    )
    res = [
        {"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs
    ]
    t2 = time.time()
    r = {
        "model": model,
        "device": device,
        "compute": compute,
        "load_s": round(t1 - t0, 1),
        "transcribe_s": round(t2 - t1, 1),
        "audio_s": round(info.duration, 1),
        "speech_s": round(info.duration_after_vad, 1),
        "segments": len(res),
    }
    print(json.dumps(r), flush=True)
    data = {"result": r, "segments": res}
    Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
