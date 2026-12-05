"""M2-15 spike: is faster-whisper usable from a PyInstaller one-folder build?

    probe.exe <model dir or name> <device> <compute> <audio> [<cuda libs dir>]

With a CUDA libs dir (the ``nvidia`` folder of the cuBLAS/cuDNN wheels, unpacked anywhere), its
``*/bin`` folders are added to the DLL search path before ctranslate2 loads: this is how the app
would use libraries downloaded on first use instead of shipping them.
"""

import glob
import json
import os
import sys
import time


def main() -> None:
    model, device, compute, audio = sys.argv[1:5]
    if len(sys.argv) > 5:
        for d in glob.glob(os.path.join(sys.argv[5], "*", "bin")):
            os.add_dll_directory(d)
            os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
    t0 = time.time()
    import ctranslate2
    from faster_whisper import WhisperModel

    t1 = time.time()
    m = WhisperModel(model, device=device, compute_type=compute)
    t2 = time.time()
    segs, info = m.transcribe(audio, language="it", beam_size=5, vad_filter=True)
    text = [s.text.strip() for s in segs]
    t3 = time.time()
    print(
        json.dumps(
            {
                "frozen": getattr(sys, "frozen", False),
                "cuda_devices": ctranslate2.get_cuda_device_count(),
                "import_s": round(t1 - t0, 1),
                "load_s": round(t2 - t1, 1),
                "transcribe_s": round(t3 - t2, 1),
                "audio_s": round(info.duration, 1),
                "segments": len(text),
                "first": text[:3],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
