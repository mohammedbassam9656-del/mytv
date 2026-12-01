import ipaddress
import re
import socket
from urllib.parse import quote, urljoin, urlparse

import requests
from flask import Flask, Response, abort, jsonify, render_template, request

app = Flask(__name__)
PLAYLIST = "channels.m3u"


def parse_m3u(path):
    channels, info = [], None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("#EXTINF"):
                logo = re.search(r'tvg-logo="([^"]*)"', line)
                group = re.search(r'group-title="([^"]*)"', line)
                cid = re.search(r'tvg-id="[^"]*?\.([a-zA-Z]{2})(?:@[^"]*)?"', line)
                info = {
                    "name": line.split(",", 1)[-1].strip(),
                    "logo": logo.group(1) if logo else "",
                    "group": group.group(1) if group else "Other",
                    "country": cid.group(1).upper() if cid else "",
                }
            elif line and not line.startswith("#") and info:
                info["url"] = line
                channels.append(info)
                info = None
    return channels


# ---------- proxy (fixes CORS) ----------
def is_safe(url):
    """Allow only public http(s) hosts so the proxy can't reach your local network."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
    except (socket.gaierror, ValueError):
        return False
    return True


def proxify(u):
    return "/proxy?url=" + quote(u, safe="")


def rewrite_m3u8(text, base):
    """Point every segment / key / sub-playlist back through /proxy."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(line)
        elif s.startswith("#"):
            out.append(re.sub(
                r'URI="([^"]+)"',
                lambda m: 'URI="%s"' % proxify(urljoin(base, m.group(1))),
                line))
        else:
            out.append(proxify(urljoin(base, s)))
    return "\n".join(out)


@app.route("/proxy")
def proxy():
    url = request.args.get("url", "")
    if not is_safe(url):
        abort(400)
    try:
        r = requests.get(url, stream=True, timeout=15,
                         headers={"User-Agent": "Mozilla/5.0"})
    except requests.RequestException:
        abort(502)

    ctype = r.headers.get("Content-Type", "")
    is_playlist = ".m3u8" in urlparse(url).path.lower() or "mpegurl" in ctype.lower()

    if is_playlist:
        resp = Response(rewrite_m3u8(r.text, r.url),
                        content_type="application/vnd.apple.mpegurl")
    else:
        resp = Response(r.iter_content(64 * 1024),
                        content_type=ctype or "application/octet-stream")
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/channels")
def channels():
    return jsonify(parse_m3u(PLAYLIST))


if __name__ == "__main__":
    app.run(debug=True, port=5000)