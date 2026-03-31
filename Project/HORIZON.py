"""
HORIZON — AI Operating System Assistant
Entry point: voice/text input → horizon agent → action → spoken response
"""

import sys
import time
import random
import re
import threading
import warnings
import os

# Suppress all library warnings (especially pydub/ffmpeg)
warnings.filterwarnings("ignore")
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1" # just in case

import pyttsx3

import sounddevice as sd
import speech_recognition as sr
import io
import wave

# ── Horizon modules ────────────────────────────────────────────────────────
from horizon.agent import run_agent_loop
from horizon.logger import log

# ══════════════════════════════════════════════════════════════════════════
# Spinner
# ══════════════════════════════════════════════════════════════════════════

class Spinner:
    def __init__(self, message="HORIZON is thinking"):
        self.message = message
        self.frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._spin, daemon=True)

    def _spin(self):
        i = 0
        while not self._stop.is_set():
            sys.stdout.write(f"\r{self.frames[i % len(self.frames)]} {self.message}...")
            sys.stdout.flush()
            time.sleep(0.08)
            i += 1

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *args):
        self._stop.set()
        self._thread.join()
        sys.stdout.write("\r" + " " * (len(self.message) + 10) + "\r")
        sys.stdout.flush()


# ══════════════════════════════════════════════════════════════════════════
# Speech Output
# ══════════════════════════════════════════════════════════════════════════

def speak(text: str):
    """Clean, type-animate, and speak a response. Synchronized word-for-word."""
    import msvcrt
    from horizon.speech import speak as neural_speak

    # Strip stray JSON / markdown
    clean = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    clean = re.sub(r'\[\s*\{.*?\}\s*\]', '', clean, flags=re.DOTALL)
    clean = clean.replace('*', '').replace('`', '').replace('#', '').strip()
    if not clean:
        clean = "Done."

    # ── Pre-Synthesize (Wait for buffered duration) ───────────────────────
    sync_info = neural_speak(clean)
    
    # Wait for the audio to be ready so we can start both together
    sync_info["ready"].wait(timeout=3)
    
    # ── Start simultaneously! ─────────────────────────────────────────────
    sync_info["start"].set()

    sys.stdout.write("HORIZON: ")
    sys.stdout.flush()
    interrupted = False
    
    for char in clean:
        if msvcrt.kbhit():
            msvcrt.getch()
            sys.stdout.write(clean[clean.index(char):])
            sys.stdout.flush()
            interrupted = True
            break
        sys.stdout.write(char)
        sys.stdout.flush()
        # Fast typing speed as before
        time.sleep(0.01 if char == ' ' else random.uniform(0.018, 0.04))
    
    sys.stdout.write('\n')
    sys.stdout.flush()


# ══════════════════════════════════════════════════════════════════════════
# Voice Input
# ══════════════════════════════════════════════════════════════════════════

def listen_for_command(duration: int = 5, fs: int = 16000) -> str:
    """Record microphone input and transcribe via Google Speech API."""
    print(f"\n🎤 Recording for {duration} seconds... Speak now!")
    try:
        recording = sd.rec(int(duration * fs), samplerate=fs, channels=1, dtype='int16')
        sd.wait()

        print("⏳ Processing speech...")
        wav_io = io.BytesIO()
        with wave.open(wav_io, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(fs)
            wf.writeframes(recording.tobytes())
        wav_io.seek(0)

        r = sr.Recognizer()
        with sr.AudioFile(wav_io) as source:
            audio_data = r.record(source)
            return r.recognize_google(audio_data)

    except sr.UnknownValueError:
        return ""
    except Exception as e:
        log("error", f"Voice input error: {e}")
        return ""


# ══════════════════════════════════════════════════════════════════════════
# Main Loop
# ══════════════════════════════════════════════════════════════════════════

def main():
    from horizon.speech import play_test_tone
    play_test_tone()
    
    speak("HORIZON online. How can I help?")
    context_messages = None

    while True:
        print("\n---")
        mode = input("[Press ENTER to Talk] or [Type your command]: ").strip()

        if mode.lower() in ("exit", "bye", "quit"):
            speak("Shutting down. See you.")
            break

        if mode == "":
            command = listen_for_command(duration=5)
            if not command:
                print("Could not hear anything clearly.")
                continue
            print(f"You said: {command}")
        else:
            command = mode

        log("info", f"User: {command}")

        with Spinner():
            reply, context_messages = run_agent_loop(command, context_messages)

        # Trim context to prevent token overflow (keep system prompt + last 8 turns)
        if context_messages and len(context_messages) > 10:
            context_messages = [context_messages[0]] + context_messages[-8:]

        speak(reply)
        log("info", f"HORIZON: {reply[:100]}")


if __name__ == "__main__":
    main()