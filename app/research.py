"""Görünür, salt okunur web araştırması. Kaynaklar eylem üretmez."""
from html.parser import HTMLParser
from ipaddress import ip_address
import json
import re
import socket
import time
from urllib.parse import urlencode, urlsplit, urljoin, quote
from xml.etree import ElementTree as ET

import requests


def query_for(task):
    text = " ".join(task.strip(" .!?,").split())
    verb = r"(?:araştır|araştırır mısın|araştırabilir misin|araştırsana|araştırıp özetle|araştır ve özetle)"
    text = re.sub(r"^(?:(?:şimdi|lütfen|bana|benim için|internette|internetten|webde|google['’]?da) +)+", "", text, flags=re.I)
    text = re.sub(r"^(?:şunu|bunu|şu konuyu) +araştır[: ,]+(?!ve özetle$)", "araştır: ", text, flags=re.I)
    match = re.fullmatch(r"(.+?) +"+verb+r"(?: lütfen)?", text, re.I)
    if not match:
        match = re.fullmatch(verb+r"[: ,]+(.+)", text, re.I)
    if not match:
        return "" if re.fullmatch(verb, text, re.I) else None
    query = re.sub(r"^(?:şunu|bunu|şu konuyu)[: ,]+", "", match[1], flags=re.I)
    query = re.sub(r" (?:hakkında|konusunu|internette|internetten|webde|google['’]?da)$", "", query, flags=re.I)
    query = re.sub(r"['’](?:y?[ıiuü]|n[ıiuü])$", "", query, flags=re.I).strip(" :,.!?")
    if query.lower() in {"bunu", "şunu", "onu", "şu konuyu", "bu konuyu"}:
        return ""
    return query


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.current = None
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "footer", "noscript", "aside"):
            self.skip += 1
        if tag == "p" and not self.skip:
            self.current = []

    def handle_data(self, data):
        if self.current is not None and not self.skip:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "footer", "noscript", "aside"):
            self.skip = max(0, self.skip-1)
        if tag == "p" and self.current is not None:
            line = " ".join("".join(self.current).split())
            self.current = None
            if len(line) >= 70 and not re.search(r"çerez|cookie|privacy policy|sign in",line,re.I):
                self.parts.append(line)


def public_host(url):
    u = urlsplit(url)
    if (u.scheme != "https" or not u.hostname or u.username is not None or u.port not in (443, None)
            or "\\" in url or any(c.isspace() for c in url)):
        raise ValueError("Geçersiz kaynak adresi")
    addrs = socket.getaddrinfo(u.hostname, 443, type=socket.SOCK_STREAM)
    if not addrs or any(not ip_address(row[4][0]).is_global for row in addrs):
        raise ValueError("Yerel ağ adresleri kaynak olarak kullanılamaz")
    return u.hostname.removeprefix("www.")


def fetch(url, check, html=False):
    for _ in range(4):
        check()
        public_host(url)
        with requests.get(url, timeout=(4, 6), stream=True, allow_redirects=False,
                          headers={"User-Agent":"PC-Asistant/1.0 (desktop research)",
                                   "Accept-Language":"tr-TR,tr;q=0.9,en;q=0.6"}) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            if html and "text/html" not in response.headers.get("Content-Type","").lower():
                raise ValueError("HTML sayfası değil")
            data = bytearray()
            for block in response.iter_content(32768):
                check()
                data.extend(block)
                if len(data) >= 1800000:
                    break
            encoding = response.encoding or "utf-8"
            if encoding.lower() == "iso-8859-1":
                encoding = "utf-8"
            return url, data.decode(encoding, "replace").lstrip("\ufeff")
    raise ValueError("Çok fazla yönlendirme")


def candidates(query, check):
    args = urlencode({"format":"rss","q":query,"setlang":"tr","cc":"TR"})
    try:
        _, data = fetch("https://www.bing.com/search?" + args, check)
        rows = [(i.findtext("title",""), i.findtext("link","")) for i in ET.fromstring(data).iter("item")]
        if rows:
            return rows
    except (InterruptedError, TimeoutError):
        raise
    except (ValueError, OSError, ET.ParseError):
        pass
    args = urlencode({"action":"query","list":"search","srsearch":query,"format":"json"})
    _, data = fetch("https://tr.wikipedia.org/w/api.php?" + args, check)
    return [(i["title"],"https://tr.wikipedia.org/wiki/" + quote(i["title"].replace(" ","_")))
            for i in json.loads(data)["query"]["search"]]


def run(query, show, report, summarize, stop, deadline):
    def check():
        if stop.is_set():
            raise InterruptedError("Araştırma durduruldu")
        if time.monotonic() > deadline:
            raise TimeoutError("Araştırma süresi doldu")

    check()
    search = "https://www.bing.com/search?" + urlencode({"q":query,"setlang":"tr","cc":"TR"})
    show(search)
    check()
    report("Aranıyor", query)
    sources, domains = [], set()
    terms = {w[:5] for w in re.findall(r"\w+", query.casefold()) if len(w)>2}
    for title,url in candidates(query,check)[:7]:
        check()
        try:
            host = public_host(url)
            if host in domains:
                continue
            report("Kaynak kontrolü", host)
            final, html = fetch(url, check, html=True)
            host = public_host(final)
            if host in domains:
                continue
            parser = Paragraphs()
            parser.feed(html)
            def score(p):
                return sum(t in p.casefold() for t in terms)
            parts = sorted(parser.parts, key=score, reverse=True)
            if not parts or (terms and not score(title + " " + parts[0])):
                continue
        except (InterruptedError, TimeoutError):
            raise
        except (ValueError, OSError, LookupError):
            continue
        check()
        show(final)
        domains.add(host)
        sources.append({"title":title[:150],"url":final,"text":" ".join(parts[:5])[:2200]})
        report(f"Kaynak {len(sources)}", title[:120] + "\n" + final)
        stop.wait(1.2)
        check()
        if len(sources) == 2:
            break
    if not sources:
        raise ValueError("Okunabilir kaynak bulunamadı. Arama sonuçlarını tarayıcıda açık bıraktım.")
    report("Özet hazırlanıyor", f"{len(sources)} kaynak • Yerel model")
    check()
    answer = summarize(query, sources)
    check()
    return answer, sources
