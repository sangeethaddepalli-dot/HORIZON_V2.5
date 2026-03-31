import asyncio
import os
import threading
import io
import re
import warnings
import time
import subprocess
import numpy as np

# ── Global Silence ─────────────────────────────────────────────────────────
warnings.filterwarnings("ignore")
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"

try:
    import edge_tts
    import pygame
    import requests
    pygame.mixer.init()
    _TTS_READY = True
except ImportError:
    _TTS_READY = False

# ── Voice Configurations ───────────────────────────────────────────────────

VOICES = {
    "en": "en-US-AriaNeural",
    "hi": "hi-IN-SwaraNeural",
    "te": "te-IN-ShrutiNeural"
}

# ── Offline Configuration (Piper) ──────────────────────────────────────────

PIPER_DIR = os.path.join(os.path.dirname(__file__), "bin", "piper")
PIPER_EXE = os.path.join(PIPER_DIR, "piper.exe")

PIPER_MODELS = {
    "en": os.path.join(PIPER_DIR, "en_US-lessac-medium.onnx"),
    "hi": os.path.join(PIPER_DIR, "hi_IN-fenix-medium.onnx")
}

# ── Connectivity Probe ─────────────────────────────────────────────────────

# ── Connectivity Probe (With Cache) ────────────────────────────────────────

_LAST_ONLINE_CHECK = 0
_CACHED_ONLINE_STATUS = True

def _is_online():
    """Fast probe with caching to prevent per-sentence lag."""
    global _LAST_ONLINE_CHECK, _CACHED_ONLINE_STATUS
    now = time.time()
    if now - _LAST_ONLINE_CHECK < 30: # Cache for 30 seconds
        return _CACHED_ONLINE_STATUS
        
    _LAST_ONLINE_CHECK = now
    try:
        # Use a very short timeout for the probe
        requests.get("https://www.google.com", timeout=1.0)
        _CACHED_ONLINE_STATUS = True
    except:
        _CACHED_ONLINE_STATUS = False
    return _CACHED_ONLINE_STATUS

# ── Audio Diagnostics ──────────────────────────────────────────────────────

def play_test_tone():
    """Hardware test: Play a chime via pygame."""
    if not _TTS_READY: return
    try:
        # Create a simple 0.5s chime
        fs = 44100
        t = np.linspace(0, 0.5, int(fs * 0.5), False)
        audio = (np.sin(440 * t * 2 * np.pi)).astype(np.float32) * 0.3
        
        # Convert to pygame sound and play
        sound = pygame.mixer.Sound(audio)
        sound.play()
    except Exception:
        pass

# ── Speech Manager ─────────────────────────────────────────────────────────

async def _synthesize_to_buffer_edge(text: str, voice: str) -> bytes:
    """Edge-TTS: Cloud synthesis."""
    try:
        communicate = edge_tts.Communicate(text, voice)
        buffer = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                buffer.write(chunk["data"])
        return buffer.getvalue()
    except Exception as e:
        print(f"[SPEECH] Cloud Error: {e}")
        return b""

def _synthesize_to_buffer_piper(text: str, lang: str) -> bytes:
    """Piper TTS: Local ONNX synthesis via temporary file (more stable on Windows)."""
    import tempfile
    temp_wav = os.path.join(os.path.dirname(PIPER_EXE), "tmp_speech.wav")
    try:
        model = PIPER_MODELS.get(lang, PIPER_MODELS["en"])
        if not os.path.exists(PIPER_EXE):
            print(f"[SPEECH] Offline Error: Piper binary not found at {PIPER_EXE}")
            return b""
        if not os.path.exists(model):
            print(f"[SPEECH] Offline Warning: Model for '{lang}' not found, falling back to English.")
            model = PIPER_MODELS["en"]
            if not os.path.exists(model): return b""
            
        # Clean up old temp file if it exists
        if os.path.exists(temp_wav):
            try: os.remove(temp_wav)
            except: pass

        # Call piper. Output to a real file to avoid stdout buffering glitches
        process = subprocess.Popen(
            [PIPER_EXE, "--model", model, "--output_file", temp_wav],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        )
        
        _, stderr = process.communicate(input=text.encode('utf-8'))
        
        if not os.path.exists(temp_wav):
            print(f"[SPEECH] Piper Error: Synthesis failed to create file. {stderr.decode()}")
            return b""
            
        with open(temp_wav, "rb") as f:
            audio_bytes = f.read()
            
        # Cleanup
        try: os.remove(temp_wav)
        except: pass
            
        return audio_bytes
    except Exception as e:
        print(f"[SPEECH] Piper Critical Error: {e}")
        return b""

def _run_async(coro):
    """Helper to run async coro in a thread-safe way."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

def _play_with_pygame(audio_bytes: bytes, info: dict):
    """Standardize playback via Pygame."""
    try:
        # Both Edge-TTS and Piper (with WAV output) have headers.
        # BytesIO + mixer.Sound handles both and handles resampling.
        sound = pygame.mixer.Sound(io.BytesIO(audio_bytes))
        
        info["duration"] = sound.get_length()
        info["ready"].set()
        
        if not info["start"].wait(timeout=10):
            return
            
        sound.play()
        time.sleep(info["duration"])
            
    except Exception as e:
        print(f"[SPEECH] Playback Error: {e}")
        info["ready"].set()

def speak(text: str, voice_override: str = None):
    """
    Hybrid Neural TTS: Automatic Edge (Cloud) / Piper (Local) switching.
    """
    sync_info = {
        "ready": threading.Event(),
        "start": threading.Event(),
        "duration": 0.0,
        "thread": None,
        "engine": "unknown"
    }

    if not _TTS_READY:
        sync_info["ready"].set()
        return sync_info

    # 1. Clean Text
    clean = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    clean = re.sub(r'\[\s*\{.*?\}\s*\]', '', clean, flags=re.DOTALL)
    clean = clean.replace('*', '').replace('`', '').replace('#', '').strip()
    if not clean:
        sync_info["ready"].set()
        return sync_info

    def _worker():
        try:
            # 2. Detect Language
            lang = "en"
            if any("\u0900" <= c <= "\u097F" for c in clean): lang = "hi"
            elif any("\u0C00" <= c <= "\u0C7F" for c in clean): lang = "te"
            
            # 3. Choose Engine
            online = _is_online()
            
            if online:
                # ── Cloud Mode ───────────────────────────────────────────────
                sync_info["engine"] = f"edge-tts ({lang})"
                selected_voice = VOICES.get(lang, VOICES["en"])
                if voice_override: selected_voice = voice_override
                
                audio_bytes = _run_async(_synthesize_to_buffer_edge(clean, selected_voice))
                if audio_bytes:
                    _play_with_pygame(audio_bytes, sync_info)
                    return
                print("[SPEECH] Cloud synthesis failed, falling back to local...")

            # ── Offline Fallback (Piper) ─────────────────────────────────────
            # (Runs if offline OR if cloud synthesis errored)
            sync_info["engine"] = f"piper ({lang})"
            audio_bytes = _synthesize_to_buffer_piper(clean, lang)
            if audio_bytes:
                _play_with_pygame(audio_bytes, sync_info)
            else:
                sync_info["ready"].set()

        except Exception as e:
            print(f"[SPEECH] Worker Error: {e}")
            sync_info["ready"].set()

    t = threading.Thread(target=_worker, daemon=True)
    sync_info["thread"] = t
    t.start()
    return sync_info


if __name__ == "__main__":
    print("HORIZON Hybrid Speech Mode (Auto-Switcher)")
    play_test_tone()
    
    status = "ONLINE" if _is_online() else "OFFLINE"
    print(f"Current Status: {status}")
    
    info = speak(f"I am currently in {status} mode. Neural voice operational.")
    info["ready"].wait()
    info["start"].set()
    time.sleep(info["duration"] + 1)
