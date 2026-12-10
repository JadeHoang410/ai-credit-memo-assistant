"""Download what a credit analyst reads, plus an answer key, for 30 US borrowers.

For each company's latest 10-K:
- the financial statements as filed (the 10-K's own statement pages, from the filing's XBRL viewer),
- Item 1A Risk Factors and the MD&A liquidity section, from the 10-K document,
- the reported numbers from SEC XBRL company facts: the answer key the AI is graded against.

The SEC asks every downloader to identify themselves:  export SEC_CONTACT="Your Name your.email@example.com"
"""
import json
import os
import re
import time
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
UA = {"User-Agent": os.environ.get("SEC_CONTACT") or exit("Set SEC_CONTACT (SEC requirement).")}

# Leveraged, mid-to-large US borrowers across sectors (no banks or insurers: different statements)
TICKERS = ["WHR", "NWL", "GT", "MAT", "HAS", "CLF", "CZR", "CCL", "RCL", "NCLH", "AAL", "UAL", "CHTR", "LUMN",
           "KHC", "CAG", "CPB", "SJM", "TSN", "BALL", "CCK", "OI", "IP", "MOS", "DVA", "THC", "UHS", "HCA", "M", "KSS"]
# Holdout: added after the checks in routing.py were written, to test them on companies they have not seen
HOLDOUT = ["DAL", "LUV", "ALK", "HLT", "MAR", "WYNN", "MGM", "PENN", "SIRI", "BBWI", "AAP", "ACI", "DLTR", "URI", "KR"]


def get(url, tries=4):
    cache = RAW / "_cache" / re.sub(r"[^A-Za-z0-9.]+", "_", url.split("//")[1])
    if cache.exists():
        return cache.read_bytes()
    cache.parent.mkdir(parents=True, exist_ok=True)
    for i in range(tries):
        try:
            time.sleep(0.15)  # SEC limit is 10 requests a second
            body = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
            cache.write_bytes(body)
            return body
        except Exception as e:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def html_to_text(html):
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style"]):
        t.decompose()
    # XBRL viewer pages hide tag definitions in invisible blocks: drop them (they would also give away the answers)
    for t in soup.select(".authRefData, [style*='display: none'], [style*='display:none']"):
        t.decompose()
    for tr in soup.find_all("tr"):  # keep table rows on one line, cells separated by " | "
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        tr.replace_with(" | ".join(c for c in cells if c) + "\n")
    text = soup.get_text("\n")
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def section(text, start_pats, end_pats, min_len=3000):
    """Longest match between a start heading and the next end heading (skips the table of contents)."""
    best = ""
    for m in re.finditer("|".join(start_pats), text, flags=re.I):
        rest = text[m.start():]
        e = re.search("|".join(end_pats), rest[200:], flags=re.I)
        if not e:
            continue
        chunk = rest[: e.start() + 200]
        if len(chunk) > len(best):
            best = chunk
    return best if len(best) >= min_len else ""


def main():
    tick = json.loads((RAW / "tickers.json").read_bytes() if (RAW / "tickers.json").exists() else
                      get("https://www.sec.gov/files/company_tickers.json"))
    cik_of = {v["ticker"]: int(v["cik_str"]) for v in tick.values()}
    for t in TICKERS + HOLDOUT:
        out = RAW / t
        if (out / "meta.json").exists():
            continue
        out.mkdir(parents=True, exist_ok=True)
        cik = cik_of[t]
        sub = json.loads(get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
        r = sub["filings"]["recent"]
        i = next(k for k, f in enumerate(r["form"]) if f == "10-K")
        accn, doc, period = r["accessionNumber"][i], r["primaryDocument"][i], r["reportDate"][i]
        base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}"

        # 1. Financial statements as filed: the 'Statements' pages of the XBRL viewer
        summ = BeautifulSoup(get(f"{base}/FilingSummary.xml"), "xml")  # noqa
        reps = [r for r in summ.find_all("Report") if r.find("MenuCategory") is not None
                and r.find("MenuCategory").text == "Statements"
                and not re.search(r"parenthetical|equity", r.find("ShortName").text, re.I)]
        # Drop a comprehensive-income page only if the income statement is presented separately
        separate_is = any(re.search(r"operations|earnings|income", r.find("ShortName").text, re.I)
                          and "comprehensive" not in r.find("ShortName").text.lower() for r in reps)
        pages = []
        for rep in reps:
            name = rep.find("ShortName").text
            if separate_is and "comprehensive" in name.lower():
                continue
            pages.append(f"=== {name} ===\n" + html_to_text(get(f"{base}/{rep.find('HtmlFileName').text}")))
        (out / "statements.txt").write_text("\n\n".join(pages))

        # 2. Risk factors and liquidity from the 10-K document
        text = html_to_text(get(f"{base}/{doc}"))
        risks = section(text, [r"item\s*1a\b"], [r"item\s*1b\b", r"unresolved\s*staff", r"item\s*1c\b"])
        liq = section(text, [r"liquidity,?\s*(financial condition\s*)?and capital resources", r"financial condition and liquidity",
                         r"capital resources and liquidity", r"\nliquidity\n", r"\nfinancial condition\n"], [r"critical accounting", r"item\s*7a", r"contractual obligations", r"off-balance"], 1500)
        (out / "risk_factors.txt").write_text(risks)
        (out / "liquidity.txt").write_text(liq)

        # 3. Answer key
        (out / "companyfacts.json").write_bytes(get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))
        meta = dict(ticker=t, cik=cik, name=sub["name"], accession=accn, period_end=period, url=f"{base}/{doc}",
                    statements_chars=sum(map(len, pages)), risk_chars=len(risks), liquidity_chars=len(liq))
        (out / "meta.json").write_text(json.dumps(meta, indent=2))
        print(t, period, meta["statements_chars"], len(risks), len(liq))


if __name__ == "__main__":
    main()
