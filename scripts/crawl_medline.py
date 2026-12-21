"""Collect MedlinePlus Health Topics summaries. Stdlib only.

Rules: robots.txt checked; 1 request every 3 s; HTML never written to disk;
only the Summary text and a manifest are saved under VIMED_DATA_DIR.
Usage: VIMED_DATA_DIR=<dir> python scripts/crawl_medline.py
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html import unescape
from html.parser import HTMLParser

UA = "ViMedResearchBot/0.1 (+https://github.com/pnthang04/VIMED-GRAPHRAG)"
BASE = "https://medlineplus.gov/"
OUT = pathlib.Path(os.environ.get("VIMED_DATA_DIR", "data_local/medline"))  # ngoài git: thư mục này nằm trong .gitignore
DELAY = 3.0
TARGET = 300
TODAY = datetime.date.today().isoformat()
NON_TOPIC = {"healthtopics", "druginformation", "encyclopedia", "genetics", "lab-tests",
             "about", "whatsnew", "spanish", "developers", "criteria", "usingcontent"}

last_request = [0.0]
GROUP_OF = {}


def polite_get(url):
    wait = DELAY - (time.time() - last_request[0])
    if wait > 0:
        time.sleep(wait)
    last_request[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.geturl(), resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return url, err.code, b""
    except Exception as err:  # network error: report, do not retry blindly
        return url, 0, str(err).encode()


class SummaryParser(HTMLParser):
    """Collect text inside <div id="topic-summary"> (depth-aware)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.inside = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            if not self.inside and attrs.get("id") == "topic-summary":
                self.inside = True
                self.depth = 1
                return
            if self.inside:
                self.depth += 1

    def handle_endtag(self, tag):
        if self.inside and tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self.inside = False

    def handle_data(self, data):
        if self.inside:
            self.parts.append(data)


def clean(text):
    return re.sub(r"\s+", " ", unescape(text)).strip()


def slug_of(url):
    return urllib.parse.urlparse(url).path.strip("/").removesuffix(".html")


def main():
    # 1. robots.txt
    rp = urllib.robotparser.RobotFileParser()
    _, status, body = polite_get(BASE + "robots.txt")
    if status != 200:
        raise SystemExit(f"robots.txt status {status}; stop")
    rp.parse(body.decode("utf-8", "replace").splitlines())
    if not rp.can_fetch(UA, BASE + "healthtopics.html"):
        raise SystemExit("robots disallows healthtopics; stop")

    # 2. group pages from the index (links with visible text, not topic pages)
    _, status, index = polite_get(BASE + "healthtopics.html")
    groups = []
    for href, text in re.findall(r'href="(https://medlineplus\.gov/[a-z0-9\-]+\.html)"[^>]*>([^<]{2,80})<',
                                 index.decode("utf-8", "replace")):
        if slug_of(href) in NON_TOPIC or href in groups:
            continue
        groups.append(href)
    print("groups", len(groups), flush=True)

    # 3. candidate topics per group, round-robin to spread across groups
    per_group = []
    for grp in groups:
        _, status, body = polite_get(grp)
        if status != 200:
            continue
        found = []
        for href, text in re.findall(r'href="(https://medlineplus\.gov/[a-z0-9\-]+\.html)"[^>]*>([^<]{2,120})<',
                                     body.decode("utf-8", "replace")):
            s = slug_of(href)
            if s in NON_TOPIC or href in found or href in groups or not text.strip():
                continue
            found.append(href)
        per_group.append(found)
        GROUP_OF.update({h: grp for h in found})
        print("group", grp, len(found), flush=True)

    picked, seen = [], set()
    idx = 0
    while len(picked) < TARGET and any(per_group):
        for lst in per_group:
            if idx < len(lst) and lst[idx] not in seen and len(picked) < TARGET:
                seen.add(lst[idx])
                picked.append(lst[idx])
        idx += 1
        if idx > 200:
            break
    print("picked", len(picked), flush=True)

    # 4. fetch each topic, extract summary, save text + manifest entry
    (OUT / "processed").mkdir(parents=True, exist_ok=True)
    (OUT / "manifests").mkdir(parents=True, exist_ok=True)
    entries = []
    for url in picked:
        final, status, raw = polite_get(url)
        entry = {"url_requested": url, "group": GROUP_OF.get(url, ""), "url_final": final, "retrieved": TODAY,
                 "http_status": status, "sha256_raw_html": hashlib.sha256(raw).hexdigest() if status == 200 else None}
        if status != 200:
            entry.update(status_label="lỗi", reason=f"HTTP {status}")
            entries.append(entry)
            print("error", url, status, flush=True)
            continue
        if not final.startswith(BASE) or final.endswith("healthtopics.html"):
            entry.update(status_label="bỏ qua", reason="chuyển hướng ra ngoài bài bệnh")
            entries.append(entry)
            continue
        text = raw.decode("utf-8", "replace")
        title_m = re.search(r"<h1[^>]*>(.*?)</h1>", text, re.S)
        title = clean(re.sub(r"<[^>]+>", " ", title_m.group(1))) if title_m else slug_of(final)
        parser = SummaryParser()
        parser.feed(text)
        summary = clean(" ".join(parser.parts))
        if len(summary) < 80:
            entry.update(status_label="bỏ qua", reason="không có khối tóm tắt đủ dài", title=title)
            entries.append(entry)
            continue
        slug = slug_of(final)
        body = (f"{title}\n"
                f"Nguồn: {final} (MedlinePlus, Thư viện Y khoa Quốc gia Hoa Kỳ)\n"
                f"Ngày truy xuất: {TODAY}\n\n"
                f"{summary}\n\n"
                "Thông tin giáo dục, không thay thế bác sĩ. Nếu có dấu hiệu cấp cứu, hãy gọi cấp cứu ngay.\n")
        (OUT / "processed" / f"{slug}.txt").write_text(body, encoding="utf-8")
        entry.update(status_label="ok", title=title, summary_chars=len(summary), file=f"processed/{slug}.txt")
        entries.append(entry)
        print("ok", slug, len(summary), flush=True)

    counts = {}
    for e in entries:
        counts[e["status_label"]] = counts.get(e["status_label"], 0) + 1
    manifest = {"generated": TODAY, "source": "https://medlineplus.gov/healthtopics.html",
                "user_agent": UA, "counts": counts, "items": entries}
    (OUT / "manifests" / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("counts", counts, flush=True)


if __name__ == "__main__":
    main()
