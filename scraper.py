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

def parse_number(text):
    cleaned = re.sub(r"[^\d.]", "", text)
    return float(cleaned) if cleaned else None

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

    # Specifically match the date right after "Domestic market on"
    date_match = re.search(
        r"Domestic\s+market\s+on\s*(\d{2}-\d{2}-\d{4})", page_text, re.IGNORECASE
    )
    if not date_match:
        # Fallback: try "International market on"
        date_match = re.search(
            r"International\s+market\s+on\s*(\d{2}-\d{2}-\d{4})", page_text, re.IGNORECASE
        )

    if date_match:
        price_date = datetime.strptime(date_match.group(1), "%d-%m-%Y").strftime("%Y-%m-%d")
    else:
        price_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    records_map = {}
    for table in soup.find_all("table"):
        table_text = table.get_text(" ", strip=True).upper()
        if "RSS4" not in table_text:
            continue

        for row in table.find_all("tr")[1:]:
            cols = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])]
            if len(cols) >= 3 and any(
                k in cols[0].upper() for k in ["RSS", "ISNR", "LATEX", "SMR"]
            ):
                category = cols[0].strip()
                key = (price_date, "Kottayam", category)
                if key not in records_map:
                    records_map[key] = {
                        "price_date": price_date,
                        "market": "Kottayam",
                        "category": category,
                        "price_inr": parse_number(cols[1]),
                        "price_usd": parse_number(cols[2]),
                    }
        if records_map:
            break

    records = list(records_map.values())
    if records:
        supabase.table("rubber_prices").upsert(
            records, on_conflict="price_date,market,category"
        ).execute()
        print(f"Successfully updated {len(records)} rows for {price_date}")
    else:
        print("No matching rows found. Check HTML selectors on the live page.")

if __name__ == "__main__":
    scrape_rubber_board()
