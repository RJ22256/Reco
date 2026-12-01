"""
Reco's own stream finders for Chaturbate and Stripchat.

The sites' "room status" flags are unreliable: Chaturbate's API sometimes says a
room is "private" while it is broadcasting publicly, and yt-dlp's Stripchat
check treats any show info on the page as private. So instead of trusting the
flag, Reco looks for the actual video playlist and only gives up if there is no
playable stream.
"""
import json
import re
from urllib.parse import urlencode

from yt_dlp.networking import Request
from yt_dlp.utils import lowercase_escape

UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")

CB_RE = re.compile(r"https?://(?:[^/]+\.)?chaturbate\.(com|eu|global)/(?:fullvideo/?\?.*?\bb=)?([^/?&#]+)", re.I)
SC_RE = re.compile(r"https?://(?:[^/]+\.)?stripchat\.com/([^/?#]+)", re.I)

CB_MESSAGES = {
    "offline": "offline", "private": "in a private show", "away": "away",
    "password protected": "password protected", "hidden": "in a hidden show",
    "group": "in a group show",
}


class NotAvailable(Exception):
    """The stream can't be recorded right now (offline / private / blocked)."""


class Unsupported(Exception):
    """The stream can never be recorded by Reco, so waiting won't help."""


def resolver_for(url):
    if CB_RE.match(url):
        return chaturbate
    if SC_RE.match(url):
        return stripchat
    return None


def _get(ydl, url, headers, data=None, timeout=20):
    return ydl.urlopen(Request(url, data=data, headers=headers, extensions={"timeout": timeout}))


def _text(ydl, url, headers, data=None):
    return _get(ydl, url, headers, data).read().decode("utf-8", "replace")


def playlist_works(ydl, url, headers):
    """True if the HLS playlist loads and contains video."""
    try:
        t = _text(ydl, url, headers)
        return "#EXTM3U" in t and ("#EXT-X-STREAM-INF" in t or "#EXTINF" in t)
    except Exception:
        return False


# ----------------------------------------------------------------------------- Chaturbate
def chaturbate(ydl, url):
    tld, room = CB_RE.match(url).groups()
    room = room.lower()
    base = "https://chaturbate.%s" % tld
    headers = {"User-Agent": UA, "Referer": "%s/%s/" % (base, room), "Origin": base}
    status = None
    candidates = []

    # 1) The site's own player API
    try:
        j = json.loads(_text(ydl, base + "/get_edge_hls_url_ajax/", {
            **headers, "X-Requested-With": "XMLHttpRequest", "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        }, data=urlencode({"room_slug": room, "bandwidth": "high"}).encode()))
        status = j.get("room_status")
        if j.get("url"):
            candidates.append(j["url"])
    except Exception:
        pass

    # 2) The room page (works even when the API's status is wrong)
    if not candidates:
        try:
            page = _text(ydl, "%s/%s/" % (base, room), {**headers, "Accept": "text/html"})
            m = re.search(r'initialRoomDossier\s*=\s*(["\'])(?P<v>(?:(?!\1).)+)\1', page)
            if m:
                data = json.loads(lowercase_escape(m.group("v")))
                status = data.get("room_status") or status
                if data.get("hls_source"):
                    candidates.append(data["hls_source"])
            for m in re.finditer(r'(https?:[^"\'\s]+?\.m3u8[^"\'\s]*)', lowercase_escape(page)):
                u = m.group(1).replace("\\/", "/")
                if u not in candidates:
                    candidates.append(u)
        except Exception:
            pass

    for c in candidates:
        for u in (c, c.replace("_fast", "")):
            if playlist_works(ydl, u, headers):
                return {"url": u, "headers": headers, "uploader": room, "extractor": "Chaturbate"}

    why = CB_MESSAGES.get(status, status or "not broadcasting")
    raise NotAvailable("%s is %s" % (room, why))


# ----------------------------------------------------------------------------- Stripchat
SC_HOSTS = ("doppiocdn.com", "doppiocdn.org", "doppiocdn.net")


def _walk(obj, key):
    """Find every value stored under `key` anywhere inside nested dicts/lists."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from _walk(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v, key)


def stripchat(ydl, url):
    name = SC_RE.match(url).group(1)
    headers = {"User-Agent": UA, "Referer": "https://stripchat.com/", "Origin": "https://stripchat.com"}
    model_id, status, hosts = None, None, []

    # 1) Public cam API
    try:
        j = json.loads(_text(ydl, "https://stripchat.com/api/front/v2/models/username/%s/cam" % name,
                             {**headers, "Accept": "application/json"}))
        user = (j.get("user") or {}).get("user") or {}
        model_id = user.get("id") or model_id
        status = user.get("status") or status
        cam = j.get("cam") or {}
        if cam.get("streamName"):
            model_id = cam["streamName"]
    except Exception:
        pass

    # 2) The model page
    try:
        page = _text(ydl, "https://stripchat.com/%s" % name, {**headers, "Accept": "text/html"})
        m = re.search(r"window\.__PRELOADED_STATE__\s*=\s*(\{.+?\})\s*</script>", page, re.S)
        if m:
            data = json.loads(lowercase_escape(m.group(1)))
            model = ((data.get("viewCam") or {}).get("model") or {})
            model_id = model_id or model.get("id")
            status = model.get("status") or status
            for v in _walk(data, "fallbackDomains"):
                hosts += [h for h in (v or []) if isinstance(h, str)]
            for v in _walk(data, "hlsStreamHost"):
                if isinstance(v, str):
                    hosts.append(v)
    except Exception:
        pass

    if not model_id:
        raise NotAvailable("couldn't find %s on Stripchat" % name)

    for host in list(dict.fromkeys(hosts + list(SC_HOSTS))):
        for path in ("hls/{id}/master/{id}_auto.m3u8", "hls/{id}/master/{id}.m3u8"):
            u = "https://edge-hls.%s/%s" % (host, path.format(id=model_id))
            try:
                master = _text(ydl, u, headers)
            except Exception:
                continue
            if "#EXT-X-MOUFLON" in master:
                # Stripchat now protects its streams so outside players only get a
                # placeholder clip. Say so plainly instead of saving a junk file.
                raise Unsupported("%s is live, but Stripchat blocks recording apps from its "
                                   "streams, so Reco can't record it" % name)
            if "#EXTM3U" in master and ("#EXT-X-STREAM-INF" in master or "#EXTINF" in master):
                return {"url": u, "headers": headers, "uploader": name, "extractor": "Stripchat"}

    raise NotAvailable("%s is %s" % (name, status or "not broadcasting"))
