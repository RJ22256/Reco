# Reco

Reco automatically records live streams when they go online. It works with Chaturbate and Stripchat, plus Twitch, Kick, YouTube Live and any other site [yt-dlp](https://github.com/yt-dlp/yt-dlp) supports.

It runs on **Android** (through Termux) and on **Windows, Mac and Linux**.

---

## 📱 Android

1. Install **Termux** from [F-Droid](https://f-droid.org/packages/com.termux/). The Play Store version is outdated.
2. Open Termux and run:
   ```
   termux-setup-storage
   pkg install -y git
   git clone https://github.com/RJ22256/Reco ~/Reco
   cd ~/Reco && bash setup_android.sh
   ```
3. Add channels:
   ```
   nano ~/streamrec/channels.txt
   ```
4. Start recording:
   ```
   rec
   ```

Recordings are saved to your phone's **Downloads/streamrec** folder, and recording continues with the screen off.

**Tips**
- In Android Settings, turn off battery optimisation for Termux so Android doesn't close it.
- Stay on Wi-Fi and charging if you can. One hour of HD video is about 1–2 GB.
- Run `rec -f "best[height<=720]"` to record at 720p and use less space.
- To update the downloader, run `pip install -U yt-dlp`. Do this whenever a site stops working.

> iPhone isn't supported. iOS stops background apps after a few minutes, so recordings would cut off.

---

## 💻 Windows / Mac / Linux

1. Install **Python 3.9+** from [python.org](https://python.org).
2. Install yt-dlp:
   ```
   pip install -U yt-dlp
   ```
3. Install **ffmpeg**:
   - Windows: `winget install ffmpeg`
   - Mac: `brew install ffmpeg`
   - Linux: `sudo apt install ffmpeg`
4. Edit `channels.txt`, then run:
   ```
   python streamrec.py
   ```

Recordings are saved to `recordings/<channel>/<channel>_<date-time>.mp4`. Press **Ctrl+C** to stop; any recordings in progress are closed properly.

---

## Channel list (`channels.txt`)

```
cb:username        # Chaturbate
sc:username        # Stripchat
twitch:username
kick:username
https://...        # any other live stream URL
```

You can edit this file while Reco is running. Changes are picked up within about 10 seconds.

## Options

| Option | What it does |
|---|---|
| `-o FOLDER` | Save recordings to a different folder |
| `-i 60` | Check whether channels are live every 60 s (default 120) |
| `--split-minutes 60` | Start a new file every hour |
| `--min-free-gb 10` | Pause recording when free space drops below 10 GB |
| `-f "best[height<=720]"` | Record at 720p or lower |
| `--keep-ts` | Skip the MP4 conversion and keep the raw `.ts` file |
| `--cookies-from-browser chrome` | Use your browser login (desktop only) |

## Troubleshooting

- **A channel never records:** first update with `pip install -U yt-dlp`. Then, while the channel is live, run `yt-dlp -F <url>` to see whether yt-dlp can read it at all.
- **Getting blocked (403 or Cloudflare errors):** set a longer check interval with `-i`. On desktop, also try `--cookies-from-browser`.

## Note

Reco records **public** streams only, for personal viewing, and it doesn't get into private or paid shows. Re-uploading or sharing performers' content without permission is copyright infringement and hurts their income.
