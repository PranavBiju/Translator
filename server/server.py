"""Local helper for the YouTube Dub extension.

Fetches a video's audio, translates the speech a little ahead of where the
viewer is, and turns it into spoken clips in the new language.
Listens on this computer only (127.0.0.1).
"""
import base64
import io
import json
import re
import sys
import threading
import time
import traceback
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import av
import httpx
import numpy as np
import yt_dlp

HOST, PORT = "127.0.0.1", 8765
HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
CACHE = HERE / "cache"
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
KOKORO_FILES = ["voices-v1.0.bin", "kokoro-v1.0.int8.onnx"]
GROQ = "https://api.groq.com/openai/v1"
SPEECH_MODEL = "whisper-large-v3"
CHAT_MODEL = "openai/gpt-oss-120b"
VOICES = {  # language pair -> voices it can use, default first
    "hi-en": ["af_heart", "af_bella", "am_michael", "am_fenrir", "bf_emma", "bm_george"],
    "ml-ja": ["jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo"],
}

JA_CHARS_PER_SEC = 6.0  # how much Japanese fits in a second of speech
RATE = 16000            # sample rate the speech model wants
AHEAD = 240             # seconds to stay ahead of the viewer
MAX_VIDEO = 4 * 3600
LOCAL_MODEL = "small"
SEC_PER_SOUND = 0.057   # typical time the English voice takes per phoneme
MAX_SPEED = 1.5         # fastest the English voice may talk to fit a line


class UserError(Exception):
    """A problem worth showing to the viewer in plain words."""


# ---------------------------------------------------------------- audio

def check_playable(info):
    if info.get("is_live"):
        raise UserError("Live streams aren't supported yet.")
    if (info.get("duration") or 0) > MAX_VIDEO:
        raise UserError("This video is too long (4 hours max).")


def fetch_captions(video_id, script):
    """YouTube's automatic captions in the spoken language, as (video length, sentences).

    `script` is a regex for that language's letters: YouTube sometimes files captions
    under the wrong language. Returns (length, []) if there are none.
    """
    import deno
    opts = {"quiet": True, "no_warnings": True, "js_runtimes": {"deno": {"path": deno.find_deno_bin()}}}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False, process=False)
            check_playable(info)
            for lang, formats in (info.get("automatic_captions") or {}).items():
                url = next((f["url"] for f in formats if f.get("ext") == "json3"), None)
                if url and lang.endswith("-orig"):
                    lines = sentences(json.loads(ydl.urlopen(url).read()))
                    if len(re.findall(script, " ".join(t for _, _, t in lines))) > 20:
                        return info.get("duration") or 0, lines
            return info.get("duration") or 0, []
    except (yt_dlp.utils.YoutubeDLError, yt_dlp.networking.exceptions.RequestError, ValueError) as e:
        print(f"[{video_id}] no captions: {str(e)[:150]}")
        return 0, []


def sentences(captions):
    """Join word-timed captions into [start, end, text] sentences."""
    words = []
    for e in captions.get("events", []):
        for seg in e.get("segs") or []:
            text = seg.get("utf8", "").strip()
            if text:
                words.append(((e["tStartMs"] + seg.get("tOffsetMs", 0)) / 1000, text))
    out, fresh = [], True
    for i, (t, text) in enumerate(words):
        after = words[i + 1][0] if i + 1 < len(words) else t + 1
        turn = ">>" in text                                    # someone else starts talking
        text = re.sub(r"\[[^\]]*\]|>>", " ", text).strip()     # [music] and the like
        if text:
            if fresh or turn or t - out[-1][0] > 12 or (t - out[-1][0] > 7 and out[-1][2].endswith(",")):
                out.append([t, t, text])
            else:
                out[-1][2] += " " + text
            out[-1][1] = min(after, t + 0.3 + len(text) * 0.09)
            # A sentence ends at its full stop, unless it's just a word or two ("Yes. OK.").
            fresh = (bool(re.search(r"[.?!]$", text)) and after - out[-1][0] > 1.3) or after - t > 1.5
        elif turn:
            fresh = True
    return out


def fetch_audio(video_id):
    """Download the video's original audio track (small version) and return its path."""
    CACHE.mkdir(exist_ok=True)
    for f in CACHE.glob(f"{video_id}.*"):
        if f.suffix not in (".part", ".ytdl"):
            return f
    import deno
    # YouTube sometimes refuses a download for no lasting reason, so try again with
    # fresh links. Prefer the original language over YouTube's own dubs.
    tries = [["lang", "+abr"], ["lang", "+abr"], ["lang", "acodec:opus", "+abr"], ["lang", "proto:m3u8"]]
    for n, sort in enumerate(tries):
        opts = {
            "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
            "format": "ba[abr>=40]/ba/b", "format_sort": sort, "format_sort_force": True,
            "outtmpl": str(CACHE / "%(id)s.%(ext)s"), "continuedl": False,
            "js_runtimes": {"deno": {"path": deno.find_deno_bin()}},
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
                check_playable(info)
                info = ydl.process_ie_result(info, download=True)
                return Path(ydl.prepare_filename(info))
        except yt_dlp.utils.DownloadError as e:
            reason = re.sub(r"\x1b\[[0-9;]*m", "", str(e))[:200]
            print(f"[{video_id}] download attempt {n + 1} failed: {reason}")
            if n == len(tries) - 1 or re.search(r"private|sign in|age-restricted|video unavailable|members-only", reason, re.I):
                raise UserError("Couldn't get this video's audio. " + reason)
            time.sleep(1.5)


def decode(path):
    parts = []
    with av.open(str(path)) as c:
        rs = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        for frame in c.decode(audio=0):
            parts += [f.to_ndarray()[0] for f in rs.resample(frame)]
        parts += [f.to_ndarray()[0] for f in rs.resample(None)]
    return np.concatenate(parts)


def quietest_cut(pcm, lo, hi):
    """Time in seconds of the quietest moment in [lo, hi], so no word gets cut in half."""
    a = pcm[int(lo * RATE):int(hi * RATE)].astype(np.float32)
    n = RATE // 5
    if len(a) < 2 * n:
        return hi
    rms = np.sqrt((a[: len(a) // n * n].reshape(-1, n) ** 2).mean(axis=1))
    return lo + (int(rms.argmin()) + 0.5) * n / RATE


def to_ogg(pcm):
    """Compress to Opus so uploads are quick on slow connections."""
    buf = io.BytesIO()
    with av.open(buf, "w", format="ogg") as c:
        s = c.add_stream("libopus", rate=RATE, layout="mono")
        s.bit_rate = 32000
        frame = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format="s16", layout="mono")
        frame.sample_rate = RATE
        for p in s.encode(frame):
            c.mux(p)
        for p in s.encode(None):
            c.mux(p)
    return buf.getvalue()


# ---------------------------------------------------------------- speech -> English text

_local = None
_local_lock = threading.Lock()


def translate_local(pcm):
    global _local
    with _local_lock:
        if _local is None:
            from faster_whisper import WhisperModel
            print(f"Loading the local speech model ({LOCAL_MODEL}); the first time downloads ~500 MB...")
            _local = WhisperModel(LOCAL_MODEL, device="auto", compute_type="int8")
        segs, _ = _local.transcribe(pcm.astype(np.float32) / 32768, task="translate",
                                    vad_filter=True, condition_on_previous_text=False)
        return [dict(start=s.start, end=s.end, text=s.text, no_speech_prob=s.no_speech_prob,
                     avg_logprob=s.avg_logprob, compression_ratio=s.compression_ratio) for s in segs]


def groq(path, key, **request):
    """Call Groq, waiting out short rate limits, and return the JSON answer."""
    for attempt in range(5):
        try:
            r = httpx.post(GROQ + path, headers={"Authorization": f"Bearer {key}"}, timeout=120, **request)
        except httpx.HTTPError:
            if attempt >= 3:
                raise UserError("Can't reach Groq. Check the internet connection.")
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code == 401:
            raise UserError("Groq didn't accept the API key. Check it in the extension popup.")
        if r.status_code == 429:
            try:
                wait = float(r.headers.get("retry-after", 10))
            except ValueError:
                wait = 10
            if wait > 65 or attempt == 4:
                raise UserError(f"Groq's free limit is used up. Try again in about {max(1, round(wait / 60))} min.")
            time.sleep(wait + 0.5)
        elif r.status_code >= 500 and attempt < 3:
            time.sleep(2 ** attempt)
        else:
            raise UserError(f"Groq returned an error ({r.status_code}): {r.text[:150]}")
    raise UserError("Groq is too busy right now. Try again in a minute.")


def translate_groq(pcm, key):
    """Speech in any language -> English segments."""
    return groq("/audio/translations", key,
                files={"file": ("audio.ogg", to_ogg(pcm), "audio/ogg")},
                data={"model": SPEECH_MODEL, "response_format": "verbose_json",
                      "temperature": "0"}).get("segments") or []


JA_PROMPT = """You write Japanese dubbing scripts. Below are consecutive lines from a YouTube video whose \
speaker talks in Malayalam. The lines come from speech recognition, so they can contain mistakes: use the \
context to work out what was meant, and never add facts of your own.

Translate every line into natural spoken Japanese (polite です/ます style unless the speaker is clearly being \
casual).
- Keep one Japanese line for each input line, with the same number.
- Stay within the line's max_chars, shortening the wording if needed. It has to be spoken in that time.
- Write names and places in katakana. Write numbers the way they should be read aloud.
- Use only Japanese script: no Latin letters, notes or brackets.
- If a line is only noise or can't be understood, return an empty string for it."""


def to_japanese(lines, key, earlier=()):
    """Turn [start, end, text] lines into Japanese ones, keeping their timing."""
    if not lines:
        return []
    items = []
    for i, (start, end, text) in enumerate(lines):
        slot = (lines[i + 1][0] if i + 1 < len(lines) else end) - start
        items.append({"n": i + 1, "max_chars": max(6, round(slot * JA_CHARS_PER_SEC)), "text": text})
    content = JA_PROMPT
    if earlier:
        content += "\n\nJust before this, for context only:\n" + "\n".join(earlier)
    content += "\n\nLines:\n" + "\n".join(json.dumps(x, ensure_ascii=False) for x in items)
    schema = {"type": "object", "additionalProperties": False, "required": ["lines"], "properties": {
        "lines": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["n", "ja"],
            "properties": {"n": {"type": "integer"}, "ja": {"type": "string"}}}}}}
    for attempt in range(2):
        answer = groq("/chat/completions", key, json={
            "model": CHAT_MODEL, "messages": [{"role": "user", "content": content}],
            "reasoning_effort": "low", "max_completion_tokens": 6000,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "dub", "strict": True, "schema": schema}}})
        try:
            ja = {x["n"]: x["ja"].strip() for x in json.loads(answer["choices"][0]["message"]["content"])["lines"]}
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        return [[a, b, ja[i + 1]] for i, (a, b, _) in enumerate(lines) if re.search(r"\w", ja.get(i + 1) or "")]
    raise UserError("Groq gave an answer the helper couldn't read. Turn the dub on again to retry.")


def tidy(segments, offset):
    """Drop likely hallucinations and join fragments into speakable sentences."""
    good, last = [], None
    for s in segments:
        text = re.sub(r"\s+", " ", s["text"]).strip()
        if not re.search(r"\w", text) or re.fullmatch(r"[\[(♪*].*[\])♪*]", text):
            continue
        if s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -0.8:
            continue
        if s.get("compression_ratio", 1) > 2.6 or text == last:
            continue
        last = text
        good.append([s["start"] + offset, s["end"] + offset, text])
    out = []
    for start, end, text in good:
        if out:
            p = out[-1]
            if not re.search(r"[.?!]$", p[2]) and start - p[1] < 0.7 and end - p[0] < 14:
                p[1], p[2] = end, p[2] + " " + text
                continue
        out.append([start, end, text])
    return out


# ---------------------------------------------------------------- English text -> voice

class Voice:
    def __init__(self):
        self.lock = threading.Lock()
        self.model = None
        self.pace = {}        # how slow each voice really is, learned as we go
        self.japanese = None

    def load(self):
        MODELS.mkdir(exist_ok=True)
        for name in KOKORO_FILES:
            dest = MODELS / name
            if dest.exists():
                continue
            part = dest.with_name(name + ".download")
            with httpx.stream("GET", KOKORO_URL + name, follow_redirects=True, timeout=60) as r:
                r.raise_for_status()
                total, done = int(r.headers.get("content-length", 0)), 0
                with open(part, "wb") as f:
                    for b in r.iter_bytes(1 << 18):
                        f.write(b)
                        done += len(b)
                        print(f"\rDownloading the English voice: {name} {done * 100 // max(total, 1)}%   ", end="")
            print()
            part.replace(dest)
        from kokoro_onnx import Kokoro
        self.model = Kokoro(str(MODELS / KOKORO_FILES[1]), str(MODELS / KOKORO_FILES[0]))

    def sounds(self, text, lang):
        if lang != "ja":
            return self.model.tokenizer.phonemize(text, lang)
        if self.japanese is None:
            import japanese
            self.japanese = japanese.sounds
        return self.japanese(text)

    def say(self, sounds, voice, speed, lang):
        # The model returns broken audio for a few line-and-speed combinations, always
        # the same ones, so nudge the speed until the result is good. No added pauses:
        # they make tight lines longer and crash on broken audio.
        for sp in (speed, speed + 0.04, speed - 0.04, speed + 0.09, speed - 0.09, 1.0, 1.1, 0.9):
            samples, rate = self.model.create(sounds, voice=voice, speed=max(sp, 0.8), lang=lang,
                                              is_phonemes=True, sentence_pause=0, clause_pause=0)
            if len(samples) and np.isfinite(samples).all():
                return samples, rate
        raise ValueError("the voice model gave no usable audio")

    def speak(self, text, voice, slot):
        lang = {"b": "en-gb", "j": "ja"}.get(voice[0], "en-us")
        slot = max(slot - 0.1, 0.4)
        with self.lock:
            if self.model is None:
                self.load()
            sounds = self.sounds(text, lang)
            pace = self.pace.get(voice, 1.0)
            speed = float(np.clip(len(sounds) * SEC_PER_SOUND * pace / slot, 1.0, MAX_SPEED))
            samples, rate = self.say(sounds, voice, speed, lang)
            dur = len(samples) / rate
            if len(sounds) > 20:
                real = dur * speed / (len(sounds) * SEC_PER_SOUND)
                self.pace[voice] = float(np.clip(0.8 * pace + 0.2 * real, 0.7, 1.4))
            if dur > slot * 1.12 and speed < MAX_SPEED - 0.05:
                # Still too long: say it again, just fast enough to fit.
                speed = min(speed * dur / slot, MAX_SPEED)
                samples, rate = self.say(sounds, voice, speed, lang)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return buf.getvalue(), len(samples) / rate


VOICE = Voice()


# ---------------------------------------------------------------- one job per video

class Job:
    def __init__(self, video_id, key, pair, voice, pos):
        self.video_id, self.key, self.pair, self.voice, self.pos = video_id, key, pair, voice, pos
        self.captions = []    # sentences from YouTube, when we use those instead of the audio
        self.used = set()     # captions already dubbed
        self.earlier = []     # last few translated lines, as context for the next ones
        self.lock = threading.Lock()
        self.state, self.error = "Getting the audio", None
        self.duration = 0
        self.done = []        # finished [start, end] stretches of the video
        self.clips = {}       # id -> dict(start, end, dur, text, wav)
        self.stop = False
        self.last_seen = time.time()
        threading.Thread(target=self.run, daemon=True).start()

    def next_start(self):
        """First unprocessed moment at or after the viewer's position, or None."""
        t = max(0.0, self.pos - 1)
        for a, b in sorted(self.done):
            if a <= t + 0.05 and b > t:
                t = b
        if t >= self.duration - 0.3 or t > self.pos + AHEAD:
            return None
        return t

    def run(self):
        try:
            pcm = None
            if self.pair == "ml-ja":
                # Groq's speech model is poor at Malayalam; YouTube's captions are far better.
                self.state = "Getting the captions"
                self.duration, self.captions = fetch_captions(self.video_id, "[\u0d00-\u0d7f]")
            if not self.captions:
                self.state = "Getting the audio"
                pcm = decode(fetch_audio(self.video_id))
                self.duration = len(pcm) / RATE
            self.state = "Translating"
            while not self.stop:
                start = self.next_start()
                if start is None or time.time() - self.last_seen > 30:
                    time.sleep(0.3)
                    continue
                self.process(pcm, start)
        except UserError as e:
            self.error = str(e)
        except Exception as e:
            traceback.print_exc()
            self.error = f"Something broke in the helper: {type(e).__name__}: {e}"[:250]

    def process(self, pcm, start):
        # Groq allows few requests a day, so send long pieces; locally, short ones start sooner.
        lo, hi = (65, 85) if self.key else (18, 26)
        limit = min([a for a, _ in self.done if a > start + 0.05], default=self.duration)
        end = limit
        t0 = time.time()
        if self.captions:
            if limit - start > hi:
                end = next((c[0] for c in self.captions if c[0] >= start + lo), limit)
                end = min(max(end, start + lo), limit)
            lines = [c for c in self.captions if c[1] > start + 1 and c[0] < end and c[0] not in self.used]
        else:
            if limit - start > hi:
                end = quietest_cut(pcm, start + lo, start + hi)
            piece = pcm[int(start * RATE):int(end * RATE)]
            lines = tidy(translate_groq(piece, self.key) if self.key else translate_local(piece), start)
        if self.pair == "ml-ja":
            source = lines
            lines = to_japanese(lines, self.key, self.earlier)
            self.used.update(c[0] for c in source)
            self.earlier = [text for _, _, text in lines[-3:]]
        t1 = time.time()
        covered = start
        for i, (a, b, text) in enumerate(lines):
            if self.stop:
                return
            a, b = min(a, end), min(b, end)
            slot = (lines[i + 1][0] if i + 1 < len(lines) else end) - a
            try:
                data, dur = VOICE.speak(text, self.voice, slot)
            except Exception as e:  # one bad line shouldn't stop the whole dub
                print(f"[{self.video_id}] skipped a line ({type(e).__name__}): {text[:60]}")
                continue
            with self.lock:
                self.clips[len(self.clips)] = dict(start=a, end=max(b, a + 0.3), dur=dur, text=text, wav=data)
                # Everything before the next line is ready, so playback can begin early.
                upto = lines[i + 1][0] if i + 1 < len(lines) else end
                if upto > covered:
                    self.done.append([covered, upto])
                    covered = upto
        with self.lock:
            if end > covered:
                self.done.append([covered, end])
            self.done = merge(self.done)
        print(f"[{self.video_id}] {start:.0f}-{end:.0f}s: translate {t1 - t0:.1f}s, voice {time.time() - t1:.1f}s, {len(lines)} lines")

    def status(self, since):
        with self.lock:
            return dict(state=self.state, error=self.error, duration=self.duration, done=merge(self.done),
                        clips=[dict(id=i, start=c["start"], end=c["end"], dur=c["dur"], text=c["text"])
                               for i, c in self.clips.items() if i >= since])


def merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 0.05:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


JOBS = {}
JOBS_LOCK = threading.Lock()


def start_job(d):
    vid, voice = d.get("videoId", ""), d.get("voice")
    if not re.fullmatch(r"[\w-]{11}", vid):
        raise UserError("That isn't a YouTube video.")
    pair = d.get("pair") if d.get("pair") in VOICES else "hi-en"
    voice = voice if voice in VOICES[pair] else VOICES[pair][0]
    key = (d.get("groqKey") or "").strip()
    if pair == "ml-ja" and not key:
        raise UserError("Malayalam to Japanese needs a free Groq key. Add it in the extension's popup.")
    with JOBS_LOCK:
        job = JOBS.get(vid)
        if job and not job.error and (job.key, job.pair, job.voice) == (key, pair, voice):
            return job
        for j in JOBS.values():
            j.stop = True
        JOBS.clear()
        job = JOBS[vid] = Job(vid, key, pair, voice, float(d.get("pos") or 0))
        for f in CACHE.glob("*") if CACHE.exists() else []:
            if not f.name.startswith(vid) and time.time() - f.stat().st_mtime > 86400:
                f.unlink(missing_ok=True)
        return job


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # Only the extension may talk to us: websites can't send this header, and
        # the Host check blocks sites that point their own domain at 127.0.0.1.
        if self.headers.get("X-Dub") != "1" or self.headers.get("Host") != f"{HOST}:{PORT}":
            return self.reply(403, {"error": "forbidden"})
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000)) or "{}")
            if self.path == "/start":
                start_job(d)
                return self.reply(200, {"ok": True})
            job = JOBS.get(d.get("videoId"))
            if self.path == "/ping":
                return self.reply(200, {"ok": True})
            if job is None:
                return self.reply(404, {"error": "not started"})
            if self.path == "/status":
                job.pos, job.last_seen = float(d.get("pos") or 0), time.time()
                return self.reply(200, job.status(int(d.get("since") or 0)))
            if self.path == "/clip":
                clip = job.clips.get(d.get("id"))
                if clip:
                    return self.reply(200, {"wav": base64.b64encode(clip["wav"]).decode()})
            return self.reply(404, {"error": "not found"})
        except UserError as e:
            return self.reply(400, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            return self.reply(500, {"error": str(e)[:200]})


class Server(ThreadingHTTPServer):
    # On Windows, address reuse would let a second helper start on the same port.
    allow_reuse_address = sys.platform != "win32"


if __name__ == "__main__":
    try:
        httpd = Server((HOST, PORT), Handler)
    except OSError:
        sys.exit("The helper is already running in another window.")
    print("Getting ready...")
    VOICE.load()
    print("\nReady! Leave this window open, then press 'Dub' on a YouTube video.\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
