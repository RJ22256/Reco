"""Live check of Reco's stream finders against rooms that are online right now.
Runs on GitHub Actions (see .github/workflows/diagnose.yml)."""
import os, re, sys, json, time, subprocess, traceback
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "src", "main", "python"))
import yt_dlp, sites, reco

UA = sites.UA
ydl = yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True})

def get(url, headers=None):
    try:
        r = ydl.urlopen(yt_dlp.networking.Request(url, headers={"User-Agent": UA, **(headers or {})}))
        return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:
        return getattr(e, "status", "ERR"), str(e)[:300]

def find(urls, pattern):
    names = []
    for u in urls:
        st, body = get(u, {"Accept": "application/json"})
        print("  list", u, "->", st, body[:200].replace("\n", " "))
        names += re.findall(pattern, body)
        if names:
            break
    return list(dict.fromkeys(names))[:4]

def head(text, n=14):
    return "\n      ".join(text.splitlines()[:n])

def check(site, url):
    print("\n==", site, url)
    try:
        info = ydl.extract_info(url, download=False)
        print("  yt-dlp:", "OK", info.get("protocol"))
    except Exception as e:
        print("  yt-dlp:", str(e)[:160])
    try:
        s = sites.resolver_for(url)(ydl, url)
        print("  reco  : FOUND", s["url"][:140])
        st, master = get(s["url"], s["headers"])
        print("  master:", st, "\n      " + head(master))
        rec = reco.Recording(1, url, "/tmp/rec", False)
        reco.STALE_SECONDS = 20
        t = __import__("threading").Thread(target=rec._run, daemon=True); t.start()
        time.sleep(30); rec.stop_event.set(); t.join(30)
        print("  record:", rec.state, rec.message, rec.bytes, "bytes", rec.files)
        for f in rec.files:
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height",
                                  "-show_entries", "format=duration", "-of", "compact", f], capture_output=True, text=True)
            print("  probe :", (out.stdout or out.stderr).strip().replace("\n", " | "))
    except (sites.NotAvailable, sites.Unsupported) as e:
        print("  reco  : NOT AVAILABLE -", e)
    except Exception:
        print("  reco  : CRASH", traceback.format_exc()[-600:])

cb = find(["https://chaturbate.com/api/ts/roomlist/room-list/?limit=10&offset=0",
           "https://chaturbate.com/affiliates/api/onlinerooms/?format=json&wm=Jrvi2"], r'"username":\s*"([^"]+)"')
sc = find(["https://stripchat.com/api/front/models?limit=10&offset=0&primaryTag=girls&sortBy=stripRanking",
           "https://stripchat.com/api/front/v2/models?limit=10&offset=0&primaryTag=girls"], r'"username":\s*"([^"]+)"')
print("chaturbate rooms:", cb, "\nstripchat rooms:", sc)
for n in cb[:3]:
    check("Chaturbate", "https://chaturbate.com/%s/" % n)
for n in sc[:3]:
    check("Stripchat", "https://stripchat.com/%s" % n)
