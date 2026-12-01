"""
Reco recording engine (runs inside the Android app via Chaquopy).

yt-dlp finds the real stream address for a page link (Chaturbate, Stripchat,
Twitch, Kick, YouTube, direct .m3u8 links, ...). The stream is then saved
segment by segment so it keeps going for as long as the broadcast is live.
"""
import datetime as dt
import json
import os
import re
import threading
import time
from urllib.parse import urljoin

import yt_dlp
from yt_dlp.networking import Request

import sites

_lock = threading.Lock()
_recordings = {}
_next_id = 1

WAIT_SECONDS = 60          # how often to re-check an offline stream
STALE_SECONDS = 45         # no new video for this long = broadcast ended


class Stopped(Exception):
    pass


def _safe(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(text or "")).strip("_")[:60] or "stream"


class Recording:
    def __init__(self, rid, url, out_dir, wait):
        self.id = rid
        self.url = url.strip()
        self.out_dir = out_dir
        self.wait = wait
        self.name = self.url
        self.state = "starting"      # starting | waiting | recording | done | error
        self.message = "Starting..."
        self.bytes = 0
        self.rec_started = None
        self.path = None
        self.files = []
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    # ------------------------------------------------------------------ info
    def info(self):
        secs = int(time.time() - self.rec_started) if self.rec_started and self.state == "recording" else 0
        return {"id": self.id, "url": self.url, "name": self.name, "state": self.state,
                "message": self.message, "bytes": self.bytes, "seconds": secs,
                "path": self.path or "", "files": self.files}

    def _check_stop(self):
        if self.stop_event.is_set():
            raise Stopped()

    def _sleep(self, secs):
        if self.stop_event.wait(secs):
            raise Stopped()

    # ------------------------------------------------------------------ main loop
    def _run(self):
        try:
            while True:
                self._check_stop()
                self.state, self.message = "starting", "Looking for the stream..."
                ydl = yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True,
                                        "format": "best/bestvideo", "skip_download": True})
                try:
                    resolver = sites.resolver_for(self.url)
                    try:
                        if resolver:
                            s = resolver(ydl, self.url)
                            stream = (s["url"], s["headers"], s["uploader"], s["extractor"])
                        else:
                            stream = None
                            info = ydl.extract_info(self.url, download=False)
                    except (Stopped, sites.Unsupported):
                        raise
                    except Exception as e:
                        if not self.wait:
                            raise
                        self.state = "waiting"
                        self.message = "Waiting - " + _short_error(e) + ". Checking again every minute"
                        self._sleep(WAIT_SECONDS)
                        continue

                    if stream:
                        url, headers, uploader, extractor = stream
                        self.name = "%s (%s)" % (uploader, extractor)
                        self._record_hls(ydl, url, headers, uploader, extractor)
                    else:
                        if info.get("_type") == "playlist" and info.get("entries"):
                            info = next(iter(info["entries"]))
                        uploader = info.get("uploader_id") or info.get("uploader") or info.get("id")
                        self.name = "%s (%s)" % (uploader or "stream", info.get("extractor_key") or "web")
                        self._record(ydl, info, uploader)
                finally:
                    ydl.close()

                if not self.wait:
                    break
                self.state, self.message = "waiting", "Stream ended - waiting for next live"
                self._sleep(WAIT_SECONDS)
            self.state = "done"
            self.message = "Finished"
        except Stopped:
            self.state = "done"
            self.message = "Stopped"
        except Exception as e:
            self.state = "error"
            self.message = "Error: " + _short_error(e)
        finally:
            if self.state != "error" and not self.files:
                self.message += " (nothing saved)"

    # ------------------------------------------------------------------ recording
    def _open_file(self, uploader, extractor, ext):
        os.makedirs(self.out_dir, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = os.path.join(self.out_dir, "%s_%s_%s.%s" % (_safe(extractor), _safe(uploader), stamp, ext))
        self.path = path
        self.files.append(path)
        self.rec_started = time.time()
        self.state = "recording"
        self.message = "Recording"
        return open(path, "wb")

    def _record(self, ydl, info, uploader):
        url = info.get("url")
        if not url:
            raise RuntimeError("no playable stream found")
        headers = dict(info.get("http_headers") or {})
        proto = info.get("protocol") or ""
        extractor = info.get("extractor_key") or "web"
        if "m3u8" in proto or ".m3u8" in url:
            self._record_hls(ydl, url, headers, uploader, extractor)
        elif proto in ("http", "https", ""):
            self._record_http(ydl, url, headers, uploader, extractor, info.get("ext") or "mp4")
        else:
            raise RuntimeError("unsupported stream type: " + proto)

    def _get(self, ydl, url, headers, timeout=20):
        return ydl.urlopen(Request(url, headers=headers, extensions={"timeout": timeout}))

    def _record_http(self, ydl, url, headers, uploader, extractor, ext):
        resp = self._get(ydl, url, headers, timeout=30)
        with self._open_file(uploader, extractor, ext) as f:
            while True:
                self._check_stop()
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                self.bytes += len(chunk)

    def _record_hls(self, ydl, url, headers, uploader, extractor):
        f = None
        last_seq = -1
        last_new = time.time()
        failures = 0
        try:
            while True:
                self._check_stop()
                try:
                    resp = self._get(ydl, url, headers)
                    text = resp.read().decode("utf-8", "replace")
                    base = resp.url or url
                    failures = 0
                except Stopped:
                    raise
                except Exception:
                    failures += 1
                    if failures >= 4:
                        return  # playlist gone -> broadcast ended
                    self._sleep(3)
                    continue

                if "#EXT-X-STREAM-INF" in text:        # master playlist -> pick best quality
                    url = _best_variant(text, base)
                    continue

                pl = _parse_media_playlist(text, base)
                if pl["encrypted"]:
                    raise RuntimeError("this stream is encrypted, which Reco can't record")

                if f is None:
                    ext = "mp4" if pl["map"] else "ts"
                    f = self._open_file(uploader, extractor, ext)
                    if pl["map"]:
                        f.write(self._fetch(ydl, pl["map"], headers))

                if pl["segments"] and pl["segments"][0][0] < last_seq - 50:
                    last_seq = -1  # sequence numbers restarted

                got_new = False
                for seq, seg_url in pl["segments"]:
                    if seq <= last_seq:
                        continue
                    self._check_stop()
                    try:
                        data = self._fetch(ydl, seg_url, headers)
                    except Stopped:
                        raise
                    except Exception:
                        continue  # skip a lost segment rather than stopping
                    f.write(data)
                    self.bytes += len(data)
                    last_seq = seq
                    got_new = True

                if pl["ended"]:
                    return
                if got_new:
                    last_new = time.time()
                elif time.time() - last_new > STALE_SECONDS:
                    return
                self._sleep(max(1.0, min(pl["target"] / 2.0, 5.0)))
        finally:
            if f:
                f.close()

    def _fetch(self, ydl, url, headers):
        for attempt in range(3):
            self._check_stop()
            try:
                return self._get(ydl, url, headers).read()
            except Exception:
                if attempt == 2:
                    raise
                self._sleep(1)


# ---------------------------------------------------------------------- HLS helpers
def _attr(line, name):
    m = re.search(name + r'=("([^"]*)"|[^,]*)', line)
    if not m:
        return None
    return m.group(2) if m.group(2) is not None else m.group(1)


def _best_variant(text, base):
    best, best_bw = None, -1
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF"):
            bw = int(_attr(line, "BANDWIDTH") or 0)
            for nxt in lines[i + 1:]:
                nxt = nxt.strip()
                if nxt and not nxt.startswith("#"):
                    if bw > best_bw:
                        best, best_bw = urljoin(base, nxt), bw
                    break
    if not best:
        raise RuntimeError("no video quality found in stream")
    return best


def _parse_media_playlist(text, base):
    seq = 0
    target = 4.0
    segments, map_uri, encrypted, ended = [], None, False, False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            seq = int(line.split(":", 1)[1] or 0)
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            target = float(line.split(":", 1)[1] or 4)
        elif line.startswith("#EXT-X-MAP"):
            uri = _attr(line, "URI")
            if uri:
                map_uri = urljoin(base, uri)
        elif line.startswith("#EXT-X-KEY"):
            method = (_attr(line, "METHOD") or "NONE").upper()
            if method != "NONE":
                encrypted = True
        elif line.startswith("#EXT-X-ENDLIST"):
            ended = True
        elif not line.startswith("#"):
            segments.append((seq, urljoin(base, line)))
            seq += 1
    return {"segments": segments, "map": map_uri, "encrypted": encrypted,
            "ended": ended, "target": target}


def _short_error(e):
    msg = str(e).replace("ERROR: ", "")
    msg = re.sub(r"\s+", " ", msg)
    return msg[:140]


# ---------------------------------------------------------------------- API used by the app
def start(url, out_dir, wait):
    global _next_id
    with _lock:
        rid = _next_id
        _next_id += 1
        rec = Recording(rid, url, out_dir, bool(wait))
        _recordings[rid] = rec
    rec.thread.start()
    return rid


def stop(rid):
    rec = _recordings.get(int(rid))
    if rec:
        rec.stop_event.set()


def remove(rid):
    with _lock:
        rec = _recordings.pop(int(rid), None)
    if rec:
        rec.stop_event.set()


def stop_all():
    for rec in list(_recordings.values()):
        rec.stop_event.set()


def active_count():
    return sum(1 for r in list(_recordings.values()) if r.state in ("starting", "waiting", "recording"))


def recording_count():
    return sum(1 for r in list(_recordings.values()) if r.state == "recording")


def snapshot():
    with _lock:
        items = [r.info() for r in _recordings.values()]
    return json.dumps(items)


def version():
    return yt_dlp.version.__version__
