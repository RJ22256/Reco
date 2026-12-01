# Reco

Reco is an Android app for recording live streams. Paste the link and tap **Record**.

It works with Chaturbate, Stripchat, Twitch, Kick, YouTube Live, direct `.m3u8` links, and any other site [yt-dlp](https://github.com/yt-dlp/yt-dlp) supports.

## Install

1. On your phone, open **[Releases → Reco.apk](https://github.com/RJ22256/Reco/releases/latest/download/Reco.apk)** to download it.
2. Open the downloaded file. If Android asks, allow your browser to *install unknown apps*.
3. Open **Reco**. When it asks for notifications, tap **Allow**.

## Use

- **Paste and Record:** copy the live stream link, tap **Paste**, then tap **● RECORD**.
- **Share:** in your browser, tap **Share → Reco**. The link is filled in for you.
- **Wait for live:** if this is ticked and the streamer is offline, Reco checks every minute and starts recording as soon as they go live. It does the same again for their next stream.
- You can record several streams at once. Recording carries on in the background with the screen off, and the notification has a **Stop all** button.
- Videos are saved to **Download/Reco**. Tap **Open folder** to see them.

## Tips

- Turn off battery optimisation for Reco: *Settings → Apps → Reco → Battery → Unrestricted*. Otherwise some phones stop it in the background.
- One hour of HD video is about 1–2 GB, so use Wi-Fi where you can.
- If a site stops working, download the APK again. The app is rebuilt every week with the latest yt-dlp, which includes site fixes.

## How it works

The app is written in Java and runs yt-dlp inside it through [Chaquopy](https://chaquo.com/chaquopy/). yt-dlp finds the real stream address for a page link, and Reco then saves the stream piece by piece for as long as it's live (see `app/src/main/python/reco.py`). GitHub Actions builds the APK on every push and publishes it to the `latest` release.

## Note

Reco only records **public** streams that you can already watch. It doesn't get into private or paid shows, and it doesn't record encrypted streams. Recordings are for personal use: re-uploading or sharing performers' content without permission is copyright infringement.
