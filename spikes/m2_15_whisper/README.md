# M2-15 · Spike: faster-whisper in the package

Throwaway code that closes ADR-012. The real transcriber starts in M2-03.

- `cut.py`: copies one track out of a Craig zip and writes a 16 kHz mono WAV of a time window.
- `bench.py`: transcribes the WAV with one model, device and precision, with the settings of
  `bg3-whisper` (Italian, beam 5, VAD, the campaign prompt), and writes timings and segments.
- `probe.py` + `build.py`: a PyInstaller one-folder console app with faster-whisper but without
  the NVIDIA wheels; an optional folder of CUDA libraries is added to the DLL search path at run
  time, as the app would do with libraries downloaded on first use.

```powershell
. .\scripts\dev.ps1
uv venv --python 3.12 .tools/spike-whisper
uv pip install --python .tools/spike-whisper faster-whisper "av<17" nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*" pyinstaller
$env:HF_HOME = "$PWD\.tools\hf"
.tools\spike-whisper\Scripts\python -I spikes\m2_15_whisper\cut.py <craig.zip> 2-player.aac 1800 600 sample.wav
.tools\spike-whisper\Scripts\python -I spikes\m2_15_whisper\bench.py .tools\spike-whisper\Lib\site-packages large-v3-turbo cuda float16 sample.wav out.json prompt.txt
.tools\spike-whisper\Scripts\python -I spikes\m2_15_whisper\build.py
build\spike-whisper\dist\probe\probe.exe <model folder> cuda float16 sample.wav <folder with cublas\bin>
```

## Results (2026-12-05)

PC: Intel Core Ultra 9 185H (16 cores), 31 GB RAM, NVIDIA RTX 4070 Laptop 8 GB (driver 610.91),
Windows 11 Home. faster-whisper 1.2.1, ctranslate2 4.9.2, av 16.1.0, PyInstaller 6.22.3.
Sample: 10 minutes (from 30:00) of one Session 04 track, 224 s of speech after VAD.

| Model | GPU float16 | CPU int8 | Model download | Names ("Condorello") |
|---|---|---|---|---|
| `large-v3` | 25.7 s | not run | 2.9 GB | right |
| `large-v3-turbo` | **12.1 s** | **80.3 s** | 1.6 GB | right on GPU, once "con Dorello" on CPU |
| `medium` | 19.9 s | 133.2 s | 1.5 GB | wrong ("conturello"), long segments |
| `small` | 17.2 s | 66.1 s | 0.46 GB | wrong ("con Derello"), long segments |

Times are for transcription only; loading a model takes 2–6 s. A 3.5-hour session with four tracks
would take about 17 minutes on this GPU and about 2 hours on its CPU with `large-v3-turbo`.

Package (one folder, no NVIDIA wheels): **264 MB, 228 files, 100 MB zipped**. The biggest parts are
`av.libs` (FFmpeg, 74 MB), `ctranslate2` (66 MB, it ships `cudnn64_9.dll` itself), `onnxruntime`
(45 MB, the Silero VAD) and `numpy.libs` (21 MB). Run with a stripped `PATH`:

- CPU: works.
- CUDA without extra libraries: `RuntimeError: Library cublas64_12.dll is not found`.
- CUDA with only the `cublas` folder of `nvidia-cublas-cu12` on the DLL path: works, same speed as
  from the venv. cuDNN is not needed beyond what ctranslate2 ships. The cuBLAS wheel is 528 MB to
  download (770 MB unpacked: `cublas64_12.dll`, `cublasLt64_12.dll`).

Found on the way: faster-whisper 1.2.1 calls `av.open(metadata_errors=...)`, which `av` 19 no
longer accepts; `av` 16 works (pin `av<17`).
