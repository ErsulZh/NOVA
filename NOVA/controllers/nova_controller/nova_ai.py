"""NOVA voice assistant for the Webots version (ported from the HTML version).

* The microphone listens continuously (like the browser version). Speech is detected by its
  loudness, and each phrase is sent to Gemini. NOVA answers only when addressed as «Нова».
* Text questions can also be typed in the control panel.
* The answer is JSON {"reply": "...", "actions": [...]}; the controller executes the actions.
* Audio uses the Windows waveIn API and speech uses Windows System.Speech (Russian voice),
  so only the Python standard library is needed.

The API key is read from the GEMINI_API_KEY environment variable or from the file
gemini_key.txt in the project root (the file is ignored by git: never commit the key).
"""
import base64
import ctypes
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from array import array
from collections import deque
from pathlib import Path

MODEL = os.environ.get('NOVA_GEMINI_MODEL', 'gemini-3.5-flash-lite')
KEY_FILE = Path(__file__).resolve().parents[2] / 'gemini_key.txt'

ACTIONS = ('ac_on, ac_off, doors_open, doors_close, door_bedroom_open, door_bedroom_close, door_bath_open, '
           'door_bath_close, door_toilet_open, door_toilet_close, curtains_open, curtains_close, curtain_living_open, '
           'curtain_living_close, curtain_bedroom_open, curtain_bedroom_close, curtain_kitchen_open, curtain_kitchen_close, '
           'windows_open, windows_close, win_living_open, win_living_close, win_bedroom_open, win_bedroom_close, '
           'win_kitchen_open, win_kitchen_close, vacuum_on, vacuum_off, auto_start, auto_stop, go_dock, estop, '
           'lights_on, lights_off, view_robot, view_face (камера спереди на лицо NOVA), view_house, faster, slower,stove_on, stove_off, '
           'goto_bedroom, goto_bath, goto_toilet, goto_living, goto_kitchen, goto_fridge, goto_tv, goto_table, look, '
           'shop_add:<товар>, shop_remove:<товар>, shop_clear, shop_bought, fridge_add:<продукт>, fridge_remove:<продукт>')

SYSTEM_PROMPT = (
    'Ты NOVA — умный домашний робот-помощник в учебной симуляции Webots. У тебя есть колёса, датчики расстояния, '
    'передняя камера и экран с лицом. Отвечай кратко, естественно и дружелюбно ТОЛЬКО на русском языке (даже если '
    'вопрос задан на казахском или другом языке). '
    'Всегда возвращай JSON: {"reply":"ответ на русском","actions":[],"look_question":"","recipe":null}. '
    'В доме: спальня, ванная, туалет, гостиная с зарядной станцией NOVA и телевизором, кухня с умным холодильником, '
    'плитой и обеденным столом. Доступные actions: ' + ACTIONS + '. '
    'ПРАВИЛА. 1) Если просят поехать в комнату или к предмету — добавь goto_*. '
    '2) Если просят посмотреть, найти, описать, что видно, или спрашивают, что перед тобой — добавь action "look", '
    'а в look_question напиши, что именно рассмотреть. Порядок важен: сначала goto_*, потом look '
    '(например: «съезди на кухню и скажи, что видишь» → ["goto_kitchen","look"]). Не выдумывай, что видишь: '
    'описание сделает камера. В reply тогда коротко скажи, что едешь/смотришь. '
    '3) Рецепты: предлагай блюда в первую очередь из продуктов холодильника. Полный рецепт верни в поле recipe: '
    '{"title":"...","ingredients":["..."],"steps":["..."]}, а в reply — 1–2 предложения. Недостающие продукты '
    'добавь в список покупок через shop_add:<продукт> (в именительном падеже, строчными буквами). '
    '4) Если говорят, что продукт закончился или его съели — fridge_remove:<продукт>; купили — fridge_add или shop_bought.'
)
VISION_PROMPT = ('Это кадр с передней камеры робота NOVA (320×240, учебная 3D-симуляция дома, предметы упрощённые). '
                 'Робот сейчас: %s. Задача: %s. Опиши кратко и честно, что видно на кадре (1–3 предложения), без выдумок. '
                 'Ответь JSON {"reply":"...","actions":[]}.')
VOICE_NOTE = ('Голосовое сообщение (на казахском или русском). Если в нём НЕТ обращения «Нова» (Nova, Ново, Новая или '
              'похожего по звучанию) или это шум, тишина, посторонний разговор — верни строго {"reply":"","actions":[]}. '
              'Иначе выполни просьбу и ответь в JSON.')

RATE = 16000
CHUNK_S = 0.05
WAVE_MAPPER = 0xFFFFFFFF


def load_key():
    key = os.environ.get('GEMINI_API_KEY', '').strip()
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text(encoding='utf-8-sig').strip()
    return key


# ---------------------------------------------------------------- Windows waveIn capture
if sys.platform == 'win32':
    from ctypes import wintypes

    class _WAVEFORMATEX(ctypes.Structure):
        _fields_ = [('wFormatTag', wintypes.WORD), ('nChannels', wintypes.WORD), ('nSamplesPerSec', wintypes.DWORD),
                    ('nAvgBytesPerSec', wintypes.DWORD), ('nBlockAlign', wintypes.WORD), ('wBitsPerSample', wintypes.WORD),
                    ('cbSize', wintypes.WORD)]

    class _WAVEHDR(ctypes.Structure):
        _fields_ = [('lpData', ctypes.c_void_p), ('dwBufferLength', wintypes.DWORD), ('dwBytesRecorded', wintypes.DWORD),
                    ('dwUser', ctypes.c_size_t), ('dwFlags', wintypes.DWORD), ('dwLoops', wintypes.DWORD),
                    ('lpNext', ctypes.c_void_p), ('reserved', ctypes.c_size_t)]

    class _WAVEINCAPSW(ctypes.Structure):
        _fields_ = [('wMid', wintypes.WORD), ('wPid', wintypes.WORD), ('vDriverVersion', wintypes.UINT),
                    ('szPname', wintypes.WCHAR * 32), ('dwFormats', wintypes.DWORD), ('wChannels', wintypes.WORD),
                    ('wReserved1', wintypes.WORD)]

    _winmm = ctypes.windll.winmm
    _H = wintypes.HANDLE
    _winmm.waveInOpen.argtypes = [ctypes.POINTER(_H), wintypes.UINT, ctypes.POINTER(_WAVEFORMATEX), ctypes.c_size_t, ctypes.c_size_t, wintypes.DWORD]
    for _name in ('waveInPrepareHeader', 'waveInUnprepareHeader', 'waveInAddBuffer'):
        getattr(_winmm, _name).argtypes = [_H, ctypes.POINTER(_WAVEHDR), wintypes.UINT]
    for _name in ('waveInStart', 'waveInStop', 'waveInReset', 'waveInClose'):
        getattr(_winmm, _name).argtypes = [_H]
    _winmm.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(_WAVEINCAPSW), wintypes.UINT]
    _winmm.waveInGetErrorTextW.argtypes = [wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]


def list_microphones():
    """[(device_id, name)]; device_id -1 means the Windows default microphone."""
    if sys.platform != 'win32':
        return []
    mics = [(-1, 'По умолчанию (Windows)')]
    for i in range(_winmm.waveInGetNumDevs()):
        caps = _WAVEINCAPSW()
        if _winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            mics.append((i, caps.szPname))
    return mics


class _WaveIn:
    """16 kHz mono 16-bit capture with polled buffers (no callbacks)."""

    def __init__(self, device=-1, buffers=20):
        self.handle = _H()
        fmt = _WAVEFORMATEX(1, 1, RATE, RATE * 2, 2, 16, 0)
        dev = WAVE_MAPPER if device is None or device < 0 else device
        err = _winmm.waveInOpen(ctypes.byref(self.handle), dev, ctypes.byref(fmt), 0, 0, 0)
        if err:
            text = ctypes.create_unicode_buffer(256)
            _winmm.waveInGetErrorTextW(err, text, 255)
            raise OSError(text.value or 'waveIn error %d' % err)
        size = int(RATE * CHUNK_S) * 2
        self.buffers = [ctypes.create_string_buffer(size) for _ in range(buffers)]
        self.headers = [_WAVEHDR(ctypes.cast(b, ctypes.c_void_p), size, 0, 0, 0, 0, None, 0) for b in self.buffers]
        for h in self.headers:
            _winmm.waveInPrepareHeader(self.handle, ctypes.byref(h), ctypes.sizeof(h))
            _winmm.waveInAddBuffer(self.handle, ctypes.byref(h), ctypes.sizeof(h))
        self.order = deque(range(buffers))
        _winmm.waveInStart(self.handle)

    def read(self):
        chunks = []
        while self.order:
            h = self.headers[self.order[0]]
            if not h.dwFlags & 1:  # WHDR_DONE
                break
            chunks.append(ctypes.string_at(h.lpData, h.dwBytesRecorded))
            h.dwFlags &= ~1
            _winmm.waveInAddBuffer(self.handle, ctypes.byref(h), ctypes.sizeof(h))
            self.order.rotate(-1)
        return chunks

    def close(self):
        _winmm.waveInReset(self.handle)
        for h in self.headers:
            _winmm.waveInUnprepareHeader(self.handle, ctypes.byref(h), ctypes.sizeof(h))
        _winmm.waveInClose(self.handle)


def _rms(chunk):
    samples = array('h', chunk[:len(chunk) // 2 * 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


def _normalize(pcm):
    """Boost quiet microphones so Gemini hears the phrase clearly (peak about -3 dBFS)."""
    samples = array('h', pcm[:len(pcm) // 2 * 2])
    peak = max((abs(s) for s in samples), default=0)
    if 0 < peak < 20000:
        gain = min(40.0, 23000.0 / peak)
        samples = array('h', (max(-32767, min(32767, int(s * gain))) for s in samples))
    return samples.tobytes()


def _meter(rms):
    """0..1 on a log scale, so a quiet microphone still moves the meter."""
    return 0.0 if rms < 1 else min(1.0, math.log10(rms) / math.log10(6000.0))


def png_from_bgra(data, width, height):
    """Encode a Webots camera image (BGRA bytes) as PNG using only zlib."""
    import struct
    import zlib
    data = bytes(data)
    rgb = bytearray(width * height * 3)
    rgb[0::3] = data[2::4]; rgb[1::3] = data[1::4]; rgb[2::3] = data[0::4]
    stride = width * 3
    raw = b''.join(b'\x00' + bytes(rgb[y * stride:(y + 1) * stride]) for y in range(height))

    def chunk(kind, payload):
        return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def _to_wav(pcm):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm)
    return buffer.getvalue()


# ---------------------------------------------------------------- assistant
class NovaAI:
    def __init__(self):
        self.key = load_key()
        self.results = deque()      # ('reply', text, actions) | ('status', text) | ('error', text)
        self.history = []
        self.busy = False
        self.level = 0.0            # microphone loudness 0..1 for the panel meter
        self.device = -1
        self.microphones = list_microphones()
        self._listening = False
        self._thread = None
        self._speech = None
        self._quiet_until = 0.0
        self._lock = threading.Lock()
        self.context_provider = None   # callable -> text about the robot and the house, added to every request

    @property
    def ready(self):
        return bool(self.key)

    @property
    def listening(self):
        return self._listening

    # ---------------------------------------------------------------- microphone
    def toggle_listening(self):
        if self._listening:
            self.stop_listening(); self.results.append(('status', 'Микрофон выключен'))
        else:
            self.start_listening()

    def start_listening(self):
        if sys.platform != 'win32':
            self.results.append(('error', 'Микрофон поддерживается только в Windows')); return
        if not self.key:
            self.results.append(('error', 'Нет ключа Gemini: создайте файл gemini_key.txt в папке NOVA')); return
        self.stop_listening()
        self._listening = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()

    def stop_listening(self):
        self._listening = False
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None
        self.level = 0.0

    def set_device(self, device_id):
        self.device = device_id
        name = dict(self.microphones).get(device_id, str(device_id))
        if self._listening:
            self.start_listening()
        self.results.append(('status', 'Микрофон: ' + name))

    def _muted(self):
        """Do not listen while NOVA is thinking or speaking (it would hear itself)."""
        if self.busy:
            return True
        if self._speech and self._speech.poll() is None:
            self._quiet_until = time.monotonic() + 0.5
            return True
        return time.monotonic() < self._quiet_until

    def _listen_loop(self):
        try:
            mic = _WaveIn(self.device)
        except OSError as exc:
            self._listening = False
            self.results.append(('error', 'Микрофон не открылся: %s' % exc)); return
        name = dict(self.microphones).get(self.device, 'микрофон')
        self.results.append(('status', 'Слушаю (%s). Скажите «Нова» и команду' % name))
        pre = deque(maxlen=int(0.4 / CHUNK_S)); speech = []; noise = 20.0; voiced = 0; silence = 0.0; talking = False
        try:
            while self._listening:
                chunks = mic.read()
                if not chunks:
                    time.sleep(0.02); continue
                for chunk in chunks:
                    rms = _rms(chunk)
                    self.level = _meter(rms)
                    if self._muted():
                        talking = False; voiced = 0; pre.clear(); speech = []; continue
                    # Adaptive threshold: a few times above the room's noise floor, works for quiet headsets too.
                    threshold = max(noise * 3.0, 40.0)
                    if not talking:
                        pre.append(chunk)
                        if rms > threshold:
                            voiced += 1
                        else:
                            voiced = 0; noise = min(2000.0, max(5.0, noise * 0.95 + rms * 0.05))
                        if voiced >= 3:
                            talking = True; speech = list(pre); silence = 0.0
                            self.results.append(('status', 'Слушаю...'))
                        continue
                    speech.append(chunk)
                    silence = 0.0 if rms > threshold * 0.7 else silence + CHUNK_S
                    duration = len(speech) * CHUNK_S
                    if silence >= 1.0 or duration >= 15.0:
                        talking = False; voiced = 0; pre.clear()
                        if duration - silence >= 0.4:
                            self._send_audio(b''.join(speech))
                        speech = []
        finally:
            mic.close(); self.level = 0.0

    def _send_audio(self, pcm):
        audio = base64.b64encode(_to_wav(_normalize(pcm))).decode('ascii')
        self._start([{'inlineData': {'mimeType': 'audio/wav', 'data': audio}}, {'text': VOICE_NOTE}], voice=True)

    # ---------------------------------------------------------------- requests
    def ask_text(self, text):
        text = (text or '').strip()
        if text:
            self._start([{'text': text}])

    def ask_image(self, png, question, where):
        """Describe a camera frame (called by the controller for the "look" action)."""
        image = base64.b64encode(png).decode('ascii')
        self._start([{'inlineData': {'mimeType': 'image/png', 'data': image}},
                     {'text': VISION_PROMPT % (where, question or 'опиши, что перед тобой')}], vision=True, force=True)

    def _start(self, parts, voice=False, vision=False, force=False):
        if not self.key:
            self.results.append(('error', 'Нет ключа Gemini: создайте файл gemini_key.txt в папке NOVA'))
            return
        if self.busy and not force:
            self.results.append(('status', 'Подождите, NOVA ещё отвечает...'))
            return
        self.busy = True
        self.results.append(('status', 'Смотрю камерой...' if vision else 'Думаю...'))
        threading.Thread(target=self._worker, args=(parts, voice, vision), daemon=True).start()

    def _worker(self, parts, voice, vision=False):
        with self._lock:
            history = [] if vision else self.history + [{'role': 'user', 'parts': parts}]
        if vision:
            history = [{'role': 'user', 'parts': parts}]
        system = SYSTEM_PROMPT
        if self.context_provider:
            try:
                system += ' ТЕКУЩЕЕ СОСТОЯНИЕ: ' + self.context_provider()
            except Exception:
                pass
        body = json.dumps({'systemInstruction': {'parts': [{'text': system}]},
                           'contents': history[-12:],
                           'generationConfig': {'responseMimeType': 'application/json'}}).encode('utf-8')
        url = 'https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent' % MODEL
        request = urllib.request.Request(url, data=body, method='POST',
                                         headers={'Content-Type': 'application/json', 'x-goog-api-key': self.key})
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                data = json.loads(response.read().decode('utf-8'))
            raw = data['candidates'][0]['content']['parts'][0]['text']
            parsed = json.loads(raw)
            reply = str(parsed.get('reply', '')).strip()
            actions = parsed.get('actions') or []
            if not reply:
                self.results.append(('status', 'Жду команду («Нова...»)' if voice else 'Не поняла вопрос, попробуйте ещё раз'))
                return
            with self._lock:
                # Audio and images are not kept in the history: only a short text placeholder.
                if vision:
                    self.history += [{'role': 'user', 'parts': [{'text': '[кадр камеры]'}]}, {'role': 'model', 'parts': [{'text': raw}]}]
                else:
                    user_text = '[голосовое сообщение]' if voice else parts[0].get('text', '')
                    self.history += [{'role': 'user', 'parts': [{'text': user_text}]}, {'role': 'model', 'parts': [{'text': raw}]}]
                self.history = self.history[-12:]
            if vision:
                actions = [a for a in actions if a != 'look'] if isinstance(actions, list) else []
            extras = {'look_question': parsed.get('look_question') or '', 'recipe': parsed.get('recipe'), 'vision': vision}
            self.results.append(('reply', reply, actions if isinstance(actions, list) else [], extras))
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read().decode('utf-8'))['error']['message']
            except Exception:
                message = str(exc)
            self.results.append(('error', 'API ошибка: ' + message))
        except Exception as exc:  # network, JSON, unexpected answer
            self.results.append(('error', 'Ошибка API: %s' % exc))
        finally:
            self.busy = False

    # ---------------------------------------------------------------- speech
    def speak(self, text):
        """Read the reply aloud with a Russian Windows voice if one is installed."""
        if sys.platform != 'win32' or not text:
            return
        self.stop_speaking()
        try:
            path = Path(tempfile.gettempdir()) / 'nova_say.txt'
            path.write_text(text, encoding='utf-8')
            script = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                      "$v=$s.GetInstalledVoices()|Where-Object{$_.Enabled -and $_.VoiceInfo.Culture.Name -like 'ru*'}|Select-Object -First 1; "
                      "if($v){$s.SelectVoice($v.VoiceInfo.Name)}; $s.Speak([IO.File]::ReadAllText('%s'))" % str(path).replace("'", "''"))
            self._speech = subprocess.Popen(['powershell', '-NoProfile', '-NonInteractive', '-Command', script],
                                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self._quiet_until = time.monotonic() + 1.0  # PowerShell needs a moment before the voice starts
        except OSError:
            self._speech = None

    def stop_speaking(self):
        if self._speech and self._speech.poll() is None:
            self._speech.terminate()
        self._speech = None

    def close(self):
        self.stop_speaking()
        self.stop_listening()
