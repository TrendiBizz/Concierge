"""Local on-device speech recognition via TinyASR (Apache-2.0, Rust C-API).

Used by Concierge for local-first voicemail transcription (zero audio leaves the
server, zero API cost). Gracefully reports `is_available() == False` when the
compiled shared library or model files are not installed.
"""
from __future__ import annotations

import ctypes
import io
import json
import logging
import os
import platform
import shutil
import struct
import subprocess
import threading
import wave
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("concierge.tinyasr")

_CANDIDATE_ROOTS = (
    Path("/opt/trendi/tinyasr"),
    Path("/Users/jo/work-staging/tinyasr"),
)


def _default_root() -> Path:
    for root in _CANDIDATE_ROOTS:
        if root.exists():
            return root
    return _CANDIDATE_ROOTS[-1]


def _resolve_paths() -> tuple[Path, Path, Path]:
    root = _default_root()
    ext = "dylib" if platform.system() == "Darwin" else "so"
    lib_path = Path(os.environ.get("TINYASR_LIB") or (root / "target" / "release" / f"libtinyasr.{ext}"))
    model_path = Path(os.environ.get("TINYASR_MODEL") or (root / "models-unpacked" / "en-es-it-pt.tzf"))
    vad_path = Path(os.environ.get("TINYASR_VAD") or (root / "models-unpacked" / "silero_vad.onnx"))
    return lib_path, model_path, vad_path


def _join_words(words: list[dict[str, Any]]) -> str:
    out: list[str] = []
    for w in words:
        t = str(w.get("text", "")).strip()
        if not t:
            continue
        if w.get("join") and out:
            out[-1] += t
        else:
            out.append(t)
    return " ".join(out)


def _wav_to_f32le_16k(wav_bytes: bytes) -> bytes:
    """Decode WAV bytes to 16 kHz mono float32 PCM. Uses stdlib `wave` for PCM, `ffmpeg` fallback otherwise."""
    if not wav_bytes or len(wav_bytes) < 12:
        return b""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        if not frames or sr <= 0 or ch <= 0:
            return b""
        if sw == 2:
            total = len(frames) // 2
            samples = struct.unpack(f"<{total}h", frames[: total * 2])
            mono = [
                sum(samples[i : i + ch]) / (ch * 32768.0)
                for i in range(0, len(samples), ch)
            ]
        elif sw == 1:
            mono = [
                sum((frames[i + c] - 128) / 128.0 for c in range(ch)) / ch
                for i in range(0, len(frames), ch)
            ]
        else:
            raise ValueError(f"unsupported sample width {sw}")
        if sr != 16000:
            ratio = sr / 16000.0
            out_len = max(1, int(len(mono) / ratio))
            mono = [mono[min(len(mono) - 1, int(i * ratio))] for i in range(out_len)]
        return struct.pack(f"<{len(mono)}f", *mono)
    except Exception:
        if not shutil.which("ffmpeg"):
            return b""
        try:
            proc = subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
                 "-ar", "16000", "-ac", "1", "-f", "f32le", "pipe:1"],
                input=wav_bytes,
                capture_output=True,
                timeout=15,
            )
            return proc.stdout if proc.returncode == 0 else b""
        except Exception:
            return b""


class TinyASREngine:
    def __init__(self, lib_path: Path, model_path: Path, vad_path: Path, threads: int = 4):
        self._lib = ctypes.CDLL(str(lib_path))
        lib = self._lib
        lib.tinyasr_load_file.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
        lib.tinyasr_load_file.restype = ctypes.c_void_p
        lib.tinyasr_set_threads.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.tinyasr_lang_count.argtypes = [ctypes.c_void_p]
        lib.tinyasr_lang_count.restype = ctypes.c_uint32
        lib.tinyasr_lang.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.tinyasr_lang.restype = ctypes.c_char_p
        lib.tinyasr_file_new.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
        lib.tinyasr_file_new.restype = ctypes.c_void_p
        lib.tinyasr_file_push.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_size_t]
        lib.tinyasr_file_finish.argtypes = [ctypes.c_void_p]
        lib.tinyasr_file_next.argtypes = [ctypes.c_void_p]
        lib.tinyasr_file_next.restype = ctypes.c_char_p
        lib.tinyasr_file_free.argtypes = [ctypes.c_void_p]

        err = ctypes.create_string_buffer(512)
        self._models = lib.tinyasr_load_file(
            str(model_path).encode("utf-8"),
            str(vad_path).encode("utf-8"),
            err,
            len(err),
        )
        if not self._models:
            raise RuntimeError(f"tinyasr_load_file failed: {err.value.decode('utf-8', 'replace')}")
        if threads > 1:
            lib.tinyasr_set_threads(self._models, int(threads))

    def languages(self) -> list[str]:
        count = int(self._lib.tinyasr_lang_count(self._models))
        langs: list[str] = []
        for i in range(count):
            raw = self._lib.tinyasr_lang(self._models, i)
            if raw:
                langs.append(raw.decode("utf-8"))
        return langs

    def resolve_lang(self, lang: Optional[str]) -> str:
        langs = self.languages()
        if not langs:
            return (lang or "en").strip() or "en"
        if lang:
            want = lang.strip().lower()
            for code in langs:
                if code.lower() == want:
                    return code
            base = want.split("-")[0]
            for code in langs:
                if code.lower() == base:
                    return code
        return "en" if "en" in langs else langs[0]

    def transcribe_pcm(self, pcm_f32le: bytes, lang: Optional[str] = None, beam: int = 0) -> str:
        n = len(pcm_f32le) // 4
        if n <= 0:
            return ""
        buf = (ctypes.c_float * n).from_buffer_copy(pcm_f32le[: n * 4])
        err = ctypes.create_string_buffer(512)
        resolved = self.resolve_lang(lang)
        f = self._lib.tinyasr_file_new(self._models, resolved.encode("utf-8"), int(beam), err, len(err))
        if not f:
            raise RuntimeError(f"tinyasr_file_new failed: {err.value.decode('utf-8', 'replace')}")
        try:
            self._lib.tinyasr_file_push(f, buf, n)
            self._lib.tinyasr_file_finish(f)
            words: list[dict[str, Any]] = []
            while True:
                res = self._lib.tinyasr_file_next(f)
                if not res:
                    break
                words.extend(json.loads(res.decode("utf-8")))
            return _join_words(words)
        finally:
            self._lib.tinyasr_file_free(f)


_lock = threading.Lock()
_engine: Optional[TinyASREngine] = None
_failed = False


def is_available() -> bool:
    if os.environ.get("TINYASR_DISABLED", "").lower() in ("1", "true", "yes"):
        return False
    lib_path, model_path, vad_path = _resolve_paths()
    return lib_path.is_file() and model_path.is_file() and vad_path.is_file()


def get_engine() -> Optional[TinyASREngine]:
    global _engine, _failed
    if _failed or not is_available():
        return None
    with _lock:
        if _engine is not None:
            return _engine
        lib_path, model_path, vad_path = _resolve_paths()
        try:
            threads = int(os.environ.get("TINYASR_THREADS", "4"))
            _engine = TinyASREngine(lib_path, model_path, vad_path, threads=threads)
            log.info("TinyASR loaded (%s)", model_path.name)
            return _engine
        except Exception:
            _failed = True
            log.warning("TinyASR failed to load; falling back to LLM audio transcription", exc_info=True)
            return None


def available_languages() -> list[str]:
    engine = get_engine()
    return engine.languages() if engine is not None else []


def transcribe_wav(wav_bytes: bytes, lang: Optional[str] = None) -> str:
    engine = get_engine()
    if engine is None:
        return ""
    pcm = _wav_to_f32le_16k(wav_bytes)
    if not pcm:
        return ""
    try:
        return engine.transcribe_pcm(pcm, lang=lang)
    except Exception:
        log.warning("TinyASR transcription failed; will fall back", exc_info=True)
        return ""
