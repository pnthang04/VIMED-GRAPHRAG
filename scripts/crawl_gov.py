"""Collect the full health pages that MedlinePlus topics link to on US government sites.

For the diseases in FOLLOW it also takes the other pages of the same disease: causes, diagnosis, treatment.

python scripts/crawl_gov.py --topics mplus_topics.zip --out pages.jsonl [--hosts cdc.gov,...] [--limit N]

Only sites whose published policy puts their text in the public domain are listed in SITES.
robots.txt is obeyed, each site gets one request at a time, and a site that refuses is left alone.
HTML is never saved. Safe to stop and run again: finished addresses are skipped.
"""
import argparse
import hashlib
import json
import re
import threading
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, deque
from datetime import date
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

AGENT = "medical-education-crawler/0.1"
MIN_DELAY = 3.0
MIN_WORDS = 120
MAX_REFUSALS = 5  # in a row, then the site is left alone
SITES = {  # host: (short name, page that states the reuse policy)
    "cdc.gov": ("CDC", "https://www.cdc.gov/other/agencymaterials.html"),
    "cancer.gov": ("NCI", "https://www.cancer.gov/policies/copyright-reuse"),
    "niddk.nih.gov": ("NIDDK", "https://www.niddk.nih.gov/copyright"),
    "nhlbi.nih.gov": ("NHLBI", "https://www.nhlbi.nih.gov/about/contact/trademark-branding-and-logo"),
    "nichd.nih.gov": ("NICHD", "https://www.nichd.nih.gov/disclaimer"),
    "nccih.nih.gov": ("NCCIH", "https://www.nccih.nih.gov/tools/privacy"),
    "nimh.nih.gov": ("NIMH", "https://www.nimh.nih.gov/site-info/policies"),
    "nei.nih.gov": ("NEI", "https://www.nei.nih.gov/web-policies/copyright-policy"),
    "nidcd.nih.gov": ("NIDCD", "https://www.nidcd.nih.gov/policies"),
    "womenshealth.gov": ("OWH", "https://womenshealth.gov/about-us/disclaimers"),
    "medlineplus.gov": ("MedlinePlus", "https://medlineplus.gov/about/using/usingcontent/"),
}
SKIP_PATH = re.compile(
    r"\.(pdf|jpe?g|png|gif|mp[34]|zip|xlsx?|docx?|pptx?)$|/(spanish|es|espanol|videos?|podcasts?|pdfs?|nchs|mmwr|travel|"
    r"news[^/]*|clinical-trials|research|[^/]*statistics|data[^/]*|publications|glossary|directory|hcp|hp|php|hp-[^/]*|[^/]*toolkits?|communication-resources|training|funding|whats-new|partners|media|outbreaks|programs?)(/|$)|infographic|espanol", re.I)
FOLLOW = {  # the part of an address shared by all pages of one disease; CDC and NCI: common in Vietnam
    "nhlbi.nih.gov": re.compile(r"/health/[^/]+"),
    "cdc.gov": re.compile(
        r"/(dengue|tb|hepatitis-[abc]|high-blood-pressure|stroke|heart-disease|cholesterol|diabetes|kidney-disease|obesity|asthma|copd"
        r"|flu|covid|pneumonia|pneumococcal|rsv|measles|mumps|rubella|chickenpox|shingles|whooping-cough|tetanus|diphtheria|polio|rabies"
        r"|hand-foot-mouth|malaria|japanese-encephalitis|meningitis|typhoid-fever|cholera|rotavirus|norovirus|salmonella|leptospirosis"
        r"|hiv|hpv|sti|syphilis|gonorrhea|chlamydia|scabies|pinworm|soil-transmitted-helminths|alzheimers-dementia|epilepsy)(?=/)"),
    "cancer.gov": re.compile(r"/types/(liver|lung|breast|stomach|colorectal|cervical|thyroid|prostate|head-and-neck|esophageal|leukemia)(?=/|$)"),
}
FINAL = ("ok", "short", "moved", "duplicate", "robots", 403, 404, 410)
MAX_FOLLOWED = 25  # extra pages per disease
NOISE = re.compile(r"breadcrumb|share|social|pager|on-this-page|table-of-contents|\btoc\b|language-?switch|usa-banner", re.I)
END_SECTION = re.compile(
    r"^(key )?(references?|citations?|sources?|resources?|(for )?more information|(additional|related|other|helpful) (information|resources?|links|topics|pages)"
    r"|learn more|where can i (learn|find|get) more|clinical trials|on this page|content source|about this|acknowledge?ments?"
    r"|why is .* studying|what is the latest research|did we answer|find (help|support)|connect with)\b", re.I)
END_LINE = re.compile(
    r"^(home$|< ?back|english$|last (reviewed|updated)|page last|this page was last|the information on this page was last|"
    r"this content is provided|this publication is not copyrighted|the information on this site should not|nccih has provided|"
    r"the .{2,60} would like to thank|consulte |esta p.gina|this content is not available|medical animation copyright|watch this video|return to top|reviewed by)", re.I)


def host_of(url):
    return urlparse(url).netloc.lower().removeprefix("www.")


def wanted(url):
    path = urlparse(url).path
    if host_of(url) not in SITES or path.strip("/") == "" or SKIP_PATH.search(path):
        return False
    return host_of(url) != "medlineplus.gov" or path.startswith("/lab-tests/")  # the encyclopedia is copyrighted


def linked_pages(path):
    """{address: MedlinePlus topics that link to it}"""
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read(archive.namelist()[0]))
    pages = {}
    for topic in root.iter("health-topic"):
        if topic.get("language") == "English":
            for site in topic.findall("site"):
                url = site.get("url").split("#")[0]
                if wanted(url):
                    pages.setdefault(url, []).append(topic.get("title"))
    return pages


def squeeze(text):
    text = re.sub(r"[\u200b-\u200d\ufeff\u00ad]", "", text)
    return re.sub(r"\s+", " ", re.sub(r"\s+([.,;:?!)])", r"\1", text)).strip()


def read_page(html):
    """(title, text) of a page's main content; headings, paragraphs and list items become sentences on one line."""
    soup = BeautifulSoup(html, "html.parser")
    if not (soup.html and str(soup.html.get("lang", "en")).lower().startswith("en")):
        return "", ""
    root = soup.find("main") or soup.find(attrs={"role": "main"}) or soup.find("article") or soup.body
    if root is None or soup.h1 is None:
        return "", ""
    for tag in root.find_all(["script", "style", "nav", "aside", "form", "button", "footer", "noscript", "svg", "figure", "iframe"]):
        tag.decompose()
    for tag in root.find_all(True):
        if not tag.decomposed and NOISE.search(" ".join([*tag.get("class", []), tag.get("id") or ""])) and not tag.find("h1"):
            tag.decompose()
    heading = root.find("h1")
    title = re.sub(r" [|–-] [A-Z]{3,5}$", "", squeeze((heading or soup.h1).get_text(" ")))
    lines, skip_level = [], 0
    blocks = ["h1", "h2", "h3", "h4", "p", "li", "td", "dt", "dd"]
    for tag in heading.find_all_next(blocks) if heading else root.find_all(blocks):
        if root not in tag.parents or tag.find(blocks):
            continue
        line = squeeze(tag.get_text(" "))
        if not line:
            continue
        if tag.name[0] == "h":
            level = int(tag.name[1])
            if skip_level and level > skip_level:
                continue
            skip_level = level if END_SECTION.search(line) else 0
        elif re.match(r"(on this page|in this section)\b", line, re.I):
            skip_level = 7  # a list of links, up to the next heading of any level
        if skip_level or END_LINE.search(line) or (lines and lines[-1] == line):
            continue
        lines.append(line)
    return title, " ".join(line if line[-1] in ".?!:;" else line + "." for line in lines)


def section_name(html, title):
    """The site section in the page's <title>, for pages headed only "Treatment" or "Symptoms"."""
    found = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    parts = [squeeze(BeautifulSoup(p, "html.parser").get_text()) for p in re.split(r"\s[|–-]\s", found.group(1))] if found else []
    for part in parts[1:]:
        if part and part != "All Content" and len(part) < 60 and not re.search(r"\b(CDC|NCI|NIDDK|NIH|NIMH|NCCIH|NICHD|NHLBI|NIDCD|MedlinePlus|Institute|Office)\b", part):
            return "" if part.lower() in title.lower() else part
    return ""


def article(url, topics, html, raw):
    title, text = read_page(html)
    if len(text.split()) < MIN_WORDS:
        return None
    source, section = SITES[host_of(url)][0], section_name(html, title)
    slug = re.sub(r"[^a-z0-9]+", "-", urlparse(url).path.lower().removesuffix(".html").removesuffix("/index")).strip("-")
    return {"id": f"{source.lower()}-{slug}", "title": f"{title}{f' - {section}' if section else ''} ({source})",
            "group": topics[0], "topics": topics, "summary": text, "source": source, "source_url": url,
            "retrieved": date.today().isoformat(), "sha256_raw_html": hashlib.sha256(raw).hexdigest()}


def disease_of(url):
    rule = FOLLOW.get(host_of(url))
    found = rule and rule.match(urlparse(url).path)
    return found and found.group()


def same_disease(url, html):
    """Addresses on a page that belong to the same disease as the page."""
    disease = disease_of(url)
    if not disease:
        return []
    links = (urljoin(url, a["href"]).split("#")[0].split("?")[0] for a in BeautifulSoup(html, "html.parser").find_all("a", href=True))
    return [link for link in dict.fromkeys(links) if link.startswith("http") and wanted(link) and disease_of(link) == disease]


def whole_article(url, html):
    """NIDDK splits an article into tabs and also offers it whole."""
    found = re.search(r'href="(/health-information/[^"]*/all-content)"', html)
    whole = urljoin(url, found.group(1)) if found else url
    return whole if urlparse(url).path.startswith(urlparse(whole).path.removesuffix("/all-content")) else url


def crawl_site(host, pages, known, limit, write):
    session = requests.Session()
    session.headers["User-Agent"] = AGENT
    first = next(iter(pages))
    robots = session.get(f"https://{urlparse(first).netloc}/robots.txt", timeout=30)
    rules = urllib.robotparser.RobotFileParser()
    if robots.status_code == 200:
        rules.parse(robots.text.splitlines())
    elif robots.status_code == 404:
        rules.parse([])
    else:
        print(f"{host}: robots.txt HTTP {robots.status_code}, left alone", flush=True)
        return
    delay = max(MIN_DELAY, float(rules.crawl_delay(AGENT) or 0))
    refusals, count, followed = 0, 0, Counter()
    queue = deque(sorted(pages.items(), key=lambda page: not disease_of(page[0])))  # common diseases first
    queued = set(pages) | known

    def get(url):
        time.sleep(delay)
        response = session.get(url, timeout=30)
        return response, response.content.decode("utf-8", "replace")

    while queue and count != limit:
        url, topics = queue.popleft()
        count += 1
        record = {"url": url, "topics": topics}
        if not rules.can_fetch(AGENT, url):
            write(record | {"status": "robots"})
            continue
        try:
            response, html = get(url)
            if response.status_code == 200 and (whole := whole_article(response.url, html)) != response.url and whole not in known:
                response, html = get(whole)
        except requests.RequestException as error:
            write(record | {"status": type(error).__name__})
            continue
        refusals = refusals + 1 if response.status_code in (403, 405, 429, 503) else 0
        if refusals == MAX_REFUSALS:
            print(f"{host}: refused {refusals} times in a row, left alone", flush=True)
            return
        if response.status_code != 200:
            write(record | {"status": response.status_code})
            continue
        if not wanted(response.url) or "html" not in response.headers.get("content-type", ""):
            write(record | {"status": "moved", "final_url": response.url})
            continue
        for link in same_disease(response.url, html):
            if link not in queued and followed[disease_of(link)] < MAX_FOLLOWED:
                followed[disease_of(link)] += 1
                queued.add(link)
                queue.appendleft((link, topics))
        if response.url in known and response.url != url:
            write(record | {"status": "duplicate", "final_url": response.url})
            continue
        known.add(response.url)
        page = article(response.url, topics, html, response.content)
        write(record | ({"status": "ok", "article": page} if page else {"status": "short"}))
        if count % 50 == 0:
            print(f"{host}: {count} read, {len(queue)} waiting", flush=True)
    print(f"{host}: finished {count}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Collect public-domain health pages linked from MedlinePlus topics")
    parser.add_argument("--topics", required=True, help="MedlinePlus compressed health topic XML")
    parser.add_argument("--out", required=True)
    parser.add_argument("--hosts", default=",".join(SITES))
    parser.add_argument("--limit", type=int, help="pages per site, for a trial run")
    args = parser.parse_args()
    pages, known = linked_pages(args.topics), set()
    try:
        with open(args.out, encoding="utf-8") as earlier:
            for record in map(json.loads, earlier):
                if record["status"] in FINAL:
                    known |= {record["url"], record.get("article", record).get("source_url", record["url"])}
                    pages.pop(record["url"], None)
                else:  # a passing error: try again
                    pages.setdefault(record["url"], record["topics"])
    except FileNotFoundError:
        pass
    by_host = {}
    for url, topics in pages.items():
        if url not in known and host_of(url) in args.hosts.split(","):
            by_host.setdefault(host_of(url), {})[url] = topics
    lock = threading.Lock()
    with open(args.out, "a", encoding="utf-8", newline="\n") as out:
        def write(record):
            with lock:
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()

        threads = [threading.Thread(target=crawl_site, args=(host, linked, {u for u in known if host_of(u) == host}, args.limit, write))
                   for host, linked in by_host.items()]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()


if __name__ == "__main__":
    main()
