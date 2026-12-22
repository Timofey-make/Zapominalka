from __future__ import annotations

import io
import threading
from typing import Optional

_LOCK = threading.Lock()
_LANGS = {"ru": "ru", "de": "de"}


def synthesize_mp3_bytes(text: str, lang: str) -> Optional[bytes]:
    clean = (text or "").strip()
    if not clean:
        return None
    code = (lang or "ru").strip().lower().split("-")[0]
    if code not in _LANGS:
        code = "ru"
    try:
        from gtts import gTTS
    except Exception:
        return None
    try:
        buf = io.BytesIO()
        with _LOCK:
            gTTS(
                text=clean,
                lang=code,
                slow=False,
                lang_check=False,
                timeout=8,
            ).write_to_fp(buf)
        data = buf.getvalue()
        if len(data) < 64:
            return None
        return data
    except Exception:
        return None
