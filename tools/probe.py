"""Fetch URLs and print their structure (for building collectors). Used by probe.yml.

  python tools/probe.py URL [URL ...]
For HTML: status, size, title, links matching a filter, and every table's first rows.
For Excel/CSV/zip: sheet names, columns and first rows.
"""
import io, re, sys, zipfile, os
import requests, pandas as pd
from bs4 import BeautifulSoup

UA = os.environ.get("WA_USER_AGENT", "Water-Availability research crawler")
LINKS = os.environ.get("PROBE_LINKS", "")  # regex for links to list


def show_frame(name, df):
    print(f"  [{name}] {df.shape[0]} rows x {df.shape[1]} cols")
    print("  columns:", list(df.columns)[:80])
    print(df.head(3).to_string()[:3000])


def probe(url):
    print("=" * 100); print("URL:", url)
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=120)
    except Exception as e:
        print("ERROR", e); return
    ct = r.headers.get("content-type", ""); print("status", r.status_code, "type", ct, "bytes", len(r.content))
    b = r.content
    if url.lower().endswith((".xlsx", ".xls")) or "spreadsheet" in ct or "excel" in ct:
        for n, df in pd.read_excel(io.BytesIO(b), sheet_name=None, nrows=200).items(): show_frame(n, df)
        return
    if url.lower().endswith(".zip") or "zip" in ct:
        z = zipfile.ZipFile(io.BytesIO(b)); print("zip:", z.namelist())
        for n in z.namelist()[:6]:
            data = z.read(n)
            try:
                if n.lower().endswith((".xlsx", ".xls")):
                    for s, df in pd.read_excel(io.BytesIO(data), sheet_name=None, nrows=200).items(): show_frame(f"{n}:{s}", df)
                elif n.lower().endswith((".csv", ".txt")):
                    show_frame(n, pd.read_csv(io.BytesIO(data), nrows=200, encoding_errors="replace", low_memory=False))
            except Exception as e:
                print("  could not read", n, e)
        return
    if url.lower().endswith(".csv") or "csv" in ct:
        show_frame("csv", pd.read_csv(io.BytesIO(b), nrows=200, encoding_errors="replace")); return
    soup = BeautifulSoup(b, "lxml")
    print("title:", soup.title.get_text(strip=True) if soup.title else None)
    if LINKS:
        hits = [(a.get_text(" ", strip=True)[:60], a["href"]) for a in soup.find_all("a", href=True) if re.search(LINKS, a["href"], re.I)]
        print(f"links matching {LINKS!r}: {len(hits)}"); [print("  ", h) for h in hits[:40]]
    for i, t in enumerate(soup.find_all("table")):
        if t.find("table"): continue
        rows = [[" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")]
        print(f"-- table {i} ({len(rows)} rows)")
        for row in rows[:6]: print("   ", row[:14])
    txt = " ".join(soup.get_text(" ").split())
    print("text start:", txt[:1500])


if __name__ == "__main__":
    for u in sys.argv[1:]: probe(u)
    if os.environ.get("PROBE_CODE"):
        print("=" * 100); print("URL: code"); exec(os.environ["PROBE_CODE"])
