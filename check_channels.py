"""
Tests every stream in channels.m3u and saves the working ones to
channels_working.m3u.   Usage:  python check_channels.py [input.m3u] [output.m3u] [--loose]
"""
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

import requests

LOOSE = "--loose" in sys.argv          # only check the playlist, skip the video segment
args = [a for a in sys.argv[1:] if not a.startswith("--")]
SRC = args[0] if len(args) > 0 else "channels.m3u"
DST = args[1] if len(args) > 1 else "channels_working.m3u"
TIMEOUT = 15
WORKERS = 50
HEADERS = {"User-Agent": "Mozilla/5.0"}


def read_entries(path):
    entries, extinf = [], None
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if line.startswith("#EXTINF"):
                extinf = line
            elif line and not line.startswith("#") and extinf:
                entries.append((extinf, line))
                extinf = None
    seen, unique = set(), []
    for e in entries:                      # drop duplicate URLs
        if e[1] not in seen:
            seen.add(e[1])
            unique.append(e)
    return unique


def first_uri(text):
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return line
    return None


def is_working(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        if r.status_code != 200:
            return False
        text = r.text
        if not text.lstrip().startswith("#EXTM3U"):
            return False
        base = r.url
        # master playlist -> check the first variant playlist
        if "#EXT-X-STREAM-INF" in text:
            variant = first_uri(text)
            if not variant:
                return False
            base = urljoin(base, variant)
            r2 = requests.get(base, headers=HEADERS, timeout=TIMEOUT)
            if r2.status_code != 200 or "#EXTM3U" not in r2.text:
                return False
            text = r2.text
        if LOOSE:
            return True
        # check that the first segment is reachable
        seg = first_uri(text)
        if not seg:
            return False
        h = dict(HEADERS, Range="bytes=0-1023")
        r3 = requests.get(urljoin(base, seg), headers=h, timeout=TIMEOUT, stream=True)
        ok = r3.status_code in (200, 206)
        r3.close()
        return ok
    except requests.RequestException:
        return False


def main():
    entries = read_entries(SRC)
    print(f"Testing {len(entries)} streams from {SRC} ...")
    good, done = [], 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(is_working, url): (info, url) for info, url in entries}
        for fut in as_completed(futures):
            done += 1
            if fut.result():
                good.append(futures[fut])
            if done % 25 == 0 or done == len(entries):
                print(f"  {done}/{len(entries)} checked, {len(good)} working")

    order = {e: i for i, e in enumerate(entries)}   # keep original order
    good.sort(key=lambda e: order[e])
    with open(DST, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for info, url in good:
            f.write(f"{info}\n{url}\n")
    print(f"\nDone: {len(good)} working channels saved to {DST}")


if __name__ == "__main__":
    main()