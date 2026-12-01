#!/usr/bin/env python3
"""
streamrec - automatically record live streams when they go online.

Supports Chaturbate, Stripchat, and any site yt-dlp can handle
(Twitch, YouTube Live, Kick, Bongacams, CamSoda, MyFreeCams, ...).

Usage:
    python streamrec.py                      # uses channels.txt, saves to ./recordings
    python streamrec.py -c my_list.txt -o D:/Streams --interval 60
"""
import argparse
import datetime as dt
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WINDOWS = os.name == "nt"

# Short prefixes you can use in channels.txt instead of full URLs
SITE_PREFIXES = {
    "cb": "https://chaturbate.com/{}/",
    "chaturbate": "https://chaturbate.com/{}/",
    "sc": "https://stripchat.com/{}",
    "stripchat": "https://stripchat.com/{}",
    "twitch": "https://www.twitch.tv/{}",
    "kick": "https://kick.com/{}",
}

STOP = threading.Event()
PRINT_LOCK = threading.Lock()


def log(msg: str) -> None:
    with PRINT_LOCK:
        print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")[:80] or "stream"


def parse_entry(line: str):
    """Return (display_name, url) or None for blank/comment lines."""
    line = line.split("#", 1)[0].strip()
    if not line:
        return None
    if re.match(r"^https?://", line, re.I):
        m = re.match(r"^https?://(?:www\.)?([^/]+)/?(.*)$", line)
        host = m.group(1).split(".")[0] if m else "site"
        path = m.group(2).strip("/").split("/")[0] if m and m.group(2) else ""
        return safe_name(f"{host}_{path}" if path else host), line
    if ":" in line:
        prefix, user = (p.strip() for p in line.split(":", 1))
        tmpl = SITE_PREFIXES.get(prefix.lower())
        if tmpl and user:
            return safe_name(f"{prefix.lower()}_{user}"), tmpl.format(user)
    log(f"WARNING: can't understand channel line: {line!r} (use cb:name, sc:name or a full URL)")
    return None


def load_channels(path: Path):
    channels = {}
    if not path.exists():
        return channels
    for raw in path.read_text(encoding="utf-8").splitlines():
        entry = parse_entry(raw)
        if entry:
            channels[entry[0]] = entry[1]
    return channels


class Recorder:
    """Watches one channel and records it whenever it is live."""

    def __init__(self, name, url, args):
        self.name, self.url, self.args = name, url, args
        self.proc = None
        self.status = "waiting"
        self.current_file = None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.removed = threading.Event()

    # ---------- helpers ----------
    def _ytdlp_base(self):
        cmd = [self.args.ytdlp, "--no-warnings"]
        if self.args.cookies_from_browser:
            cmd += ["--cookies-from-browser", self.args.cookies_from_browser]
        if self.args.extra:
            cmd += self.args.extra.split()
        return cmd

    def is_live(self) -> bool:
        cmd = self._ytdlp_base() + ["--simulate", "--quiet", "-f", self.args.format,
                                    "--print", "%(is_live)s", self.url]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            return False
        if r.returncode != 0:
            return False
        flag = (r.stdout.strip().splitlines() or ["NA"])[0]
        return flag != "False" or self.args.allow_vod

    def _wait(self, seconds):
        end = time.time() + seconds
        while time.time() < end and not STOP.is_set() and not self.removed.is_set():
            time.sleep(1)

    # ---------- main loop ----------
    def run(self):
        while not STOP.is_set() and not self.removed.is_set():
            if free_gb(self.args.output) < self.args.min_free_gb:
                self.status = "paused (low disk)"
                self._wait(self.args.interval)
                continue
            self.status = "checking"
            if self.is_live():
                self.record()
                # check again quickly in case the stream just blipped
                self._wait(5)
            else:
                self.status = "offline"
                self._wait(self.args.interval)
        self.status = "stopped"

    def record(self):
        folder = Path(self.args.output) / self.name
        folder.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        ts_file = folder / f"{self.name}_{stamp}.ts"
        self.current_file = ts_file

        cmd = self._ytdlp_base() + [
            "--no-part", "--hls-use-mpegts", "--quiet",
            "-f", self.args.format, "-o", str(ts_file), self.url,
        ]
        log(f"● REC  {self.name} -> {ts_file}")
        self.status = "RECORDING"
        started = time.time()
        popen_kw = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if IS_WINDOWS
                    else {"start_new_session": True})
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     text=True, **popen_kw)

        split_secs = self.args.split_minutes * 60 if self.args.split_minutes else None
        while self.proc.poll() is None:
            if STOP.is_set() or self.removed.is_set():
                break
            if split_secs and time.time() - started >= split_secs:
                log(f"   split {self.name} (reached {self.args.split_minutes} min)")
                break
            time.sleep(1)
        self.stop_process()

        mins = (time.time() - started) / 60
        size_mb = ts_file.stat().st_size / 1e6 if ts_file.exists() else 0
        log(f"■ STOP {self.name}  ({mins:.1f} min, {size_mb:.0f} MB)")
        self.proc, self.current_file = None, None

        if size_mb < 0.5:
            ts_file.unlink(missing_ok=True)  # throw away empty/failed attempts
        elif not self.args.keep_ts:
            remux_to_mp4(ts_file)

    def stop_process(self):
        p = self.proc
        if not p or p.poll() is not None:
            return
        try:
            if IS_WINDOWS:
                p.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                os.killpg(p.pid, signal.SIGINT)  # lets yt-dlp/ffmpeg close the file cleanly
            p.wait(timeout=20)
        except Exception:
            p.kill()


def remux_to_mp4(ts_file: Path):
    """Copy the .ts into an .mp4 container (no re-encode, fast). Keeps .ts if it fails."""
    if not shutil.which("ffmpeg"):
        return
    mp4 = ts_file.with_suffix(".mp4")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ts_file),
                        "-c", "copy", "-movflags", "+faststart", str(mp4)],
                       capture_output=True)
    if r.returncode == 0 and mp4.exists() and mp4.stat().st_size > 0:
        ts_file.unlink(missing_ok=True)
        log(f"   saved {mp4.name}")
    else:
        mp4.unlink(missing_ok=True)
        log(f"   remux failed, kept {ts_file.name}")


def free_gb(path) -> float:
    Path(path).mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(path).free / 1e9


def print_status(recorders):
    with PRINT_LOCK:
        print("\n" + "-" * 60)
        print(f"{'CHANNEL':32} STATUS")
        for name, rec in sorted(recorders.items()):
            print(f"{name:32} {rec.status}")
        print(f"Free disk: {free_gb(rec.args.output):.1f} GB" if recorders else "No channels yet.")
        print("-" * 60 + "\n", flush=True)


def check_tools(args):
    if not shutil.which(args.ytdlp):
        sys.exit("yt-dlp not found. Install it with:  pip install -U yt-dlp")
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found. Install it (see README) and make sure it's on your PATH.")


def main():
    ap = argparse.ArgumentParser(description="Auto-record live streams when they go online.")
    ap.add_argument("-c", "--channels", default="channels.txt", help="channel list file")
    ap.add_argument("-o", "--output", default="recordings", help="where recordings are saved")
    ap.add_argument("-i", "--interval", type=int, default=120, help="seconds between online checks")
    ap.add_argument("-f", "--format", default="best", help="yt-dlp format (default: best quality)")
    ap.add_argument("--split-minutes", type=int, default=0, help="start a new file every N minutes (0 = off)")
    ap.add_argument("--min-free-gb", type=float, default=5, help="pause recording below this free space")
    ap.add_argument("--keep-ts", action="store_true", help="don't convert .ts to .mp4")
    ap.add_argument("--allow-vod", action="store_true", help="also download non-live videos")
    ap.add_argument("--cookies-from-browser", help="e.g. chrome / firefox, to use your login")
    ap.add_argument("--extra", help="extra yt-dlp arguments, quoted")
    ap.add_argument("--ytdlp", default="yt-dlp", help="path to yt-dlp")
    args = ap.parse_args()

    check_tools(args)
    chan_file = Path(args.channels)
    if not chan_file.exists():
        chan_file.write_text("# One per line: cb:username, sc:username, or a full URL\n", encoding="utf-8")
        log(f"Created empty {chan_file} - add channels to it (no restart needed).")

    def handle_stop(*_):
        if not STOP.is_set():
            log("Stopping... finishing files, please wait.")
            STOP.set()
    signal.signal(signal.SIGINT, handle_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_stop)

    log(f"streamrec started. Watching {chan_file}, saving to {Path(args.output).resolve()}")
    recorders: dict[str, Recorder] = {}
    last_status = 0.0

    while not STOP.is_set():
        wanted = load_channels(chan_file)  # re-read every loop, so you can edit it live
        for name, url in wanted.items():
            if name not in recorders:
                log(f"+ watching {name}  ({url})")
                recorders[name] = Recorder(name, url, args)
                recorders[name].thread.start()
        for name in list(recorders):
            if name not in wanted:
                log(f"- removed {name}")
                recorders[name].removed.set()
                del recorders[name]
        if time.time() - last_status > 300:
            print_status(recorders)
            last_status = time.time()
        STOP.wait(10)

    for rec in recorders.values():
        rec.thread.join(timeout=60)
    log("All recordings closed. Bye!")


if __name__ == "__main__":
    main()
