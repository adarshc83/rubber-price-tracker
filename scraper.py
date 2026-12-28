import os
import re
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup
from supabase import create_client

URL = "https://rubberboard.gov.in/public"
SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

MARKETS = ["Kottayam", "Kochi", "Agartala", "Kuala Lumpur", "Bangkok"]

def parse_number(text):
    t = text.strip()
    if not t or any(sym in t for sym in ["*", "#", "~"]):
        return None
    cleaned = re.sub(r"[^\d.]", "", t)
    return float(cleaned) if cleaned else None

def detect_market(container_text, fallback_index=0):
    low = container_text.lower()
    for m in MARKETS:
        if m.lower() in low or (m == "Kuala Lumpur" and "kulalanpur" in low):
            return m
    return MARKETS[fallback_index] if fallback_index < len(MARKETS) else "Kottayam"

def scrape_rubber_board():
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
    }
    res = requests.get(URL, headers=headers, timeout=25)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    page_text = soup.get_text(" ", strip=True)
    date_match = re.search(
        r"Domestic\s+market\s+on\s*(\d{2}-\d{2}-\d{4})", page_text, re.IGNORECASE
    )
    if not date_match:
        date_match = re.search(
            r"International\s+market\s+on\s*(\d{2}-\d{2}-\d{4})", page_text, re.IGNORECASE
        )

    if date_match:
        price_date = datetime.strptime(date_match.group(1), "%d-%m-%Y").strftime("%Y-%m-%d")
    else:
        price_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    records_map = {}
    tables = soup.find_all("table")
    matched_idx = 0

    for table in tables:
        table_text = table.get_text(" ", strip=True).upper()
        if not any(k in table_text for k in ["RSS4", "RSS5", "ISNR20", "SMR20", "LATEX"]):
            continue

        # Look at parent tab/pane ID or nearby heading to identify market
        parent = table.find_parent(["div", "section"])
        context_text = ""
        if parent:
            context_text = (parent.get("id") or "") + " " + " ".join(parent.get("class") or [])
            heading = parent.find_previous(["h1", "h2", "h3", "h4", "li", "button", "a"])
            if heading:
                context_text += " " + heading.get_text(" ", strip=True)

        market = detect_market(context_text, matched_idx)
        matched_idx += 1

        for row in table.find_all("tr")[1:]:
            cols = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
            if len(cols) >= 3 and any(
                k in cols[0].upper() for k in ["RSS", "ISNR", "LATEX", "SMR"]
            ):
                category = cols[0].strip()
                key = (price_date, market, category)
                if key not in records_map:
                    records_map[key] = {
                        "price_date": price_date,
                        "market": market,
                        "category": category,
                        "price_inr": parse_number(cols[1]),
                        "price_usd": parse_number(cols[2]),
                    }

    records = list(records_map.values())
    if records:
        supabase.table("rubber_prices").upsert(
            records, on_conflict="price_date,market,category"
        ).execute()
        print(f"Successfully updated {len(records)} rows across markets for {price_date}")
    else:
        print("No matching rows found.")

if __name__ == "__main__":
    scrape_rubber_board()
