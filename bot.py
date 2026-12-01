
import os
import requests
import logging
from datetime import datetime

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

API_URL = "https://cdn.tsetmc.com/api/ClosingPrice/GetMarketWatch"

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
    "Referer": "https://www.tsetmc.com/"
}

logging.basicConfig(level=logging.INFO)


def send_telegram(message):
    if not BOT_TOKEN or not CHAT_ID:
        logging.error("Telegram secrets are missing")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    try:
        response = requests.post(
            url,
            data={"chat_id": CHAT_ID, "text": message},
            timeout=30
        )
        response.raise_for_status()
        return True
    except requests.RequestException as error:
        logging.error("Telegram error: %s", error)
        return False


def number(row, *keys):
    for key in keys:
        value = row.get(key)
        try:
            if value not in (None, "", "-"):
                return float(value)
        except (ValueError, TypeError):
            pass
    return 0.0


def get_market_data():
    params = [
        ("market", "0"),
        ("industrialGroup", ""),
        *[(f"paperTypes[{i}]", str(i + 1)) for i in range(9)],
        ("showTraded", "true"),
        ("withBestLimits", "false"),
        ("hEven", "0"),
        ("RefID", "0")
    ]

    response = requests.get(
        API_URL,
        params=params,
        headers=HEADERS,
        timeout=40
    )
    response.raise_for_status()

    data = response.json()
    rows = data.get("marketwatch", [])

    if not isinstance(rows, list) or not rows:
        raise ValueError("Market data is empty or unavailable")

    return rows


def analyze_market(rows):
    stocks = []

    for row in rows:
        symbol = (
            row.get("lVal18AFC")
            or row.get("lVal30")
            or "نامشخص"
        )

        last_price = number(row, "pDrCotVal", "pl")
        yesterday = number(row, "priceYesterday", "py")
        volume = number(row, "qTotTran5J")
        value = number(row, "qTotCap")
        base_volume = number(row, "baseVol")

        if last_price <= 0 or volume <= 0:
            continue

        change = 0
        if yesterday > 0:
            change = (last_price / yesterday - 1) * 100

        base_ratio = 0
        if base_volume > 0:
            base_ratio = volume / base_volume

        stocks.append({
            "symbol": symbol,
            "price": last_price,
            "change": change,
            "volume": volume,
            "value": value,
            "base_ratio": base_ratio
        })

    return stocks


def create_report(stocks):
    stocks.sort(key=lambda x: x["value"], reverse=True)

    lines = [
        "🔎 شکارچی بورس ایران",
        "📊 گزارش دیده‌بان بازار",
        datetime.now().strftime("%Y-%m-%d %H:%M"),
        f"تعداد نمادهای دریافت‌شده: {len(stocks)}",
        "",
        "🏆 ۱۰ نماد برتر از نظر ارزش معامله:"
    ]

    for stock in stocks[:10]:
        change = stock["change"]
        sign = "+" if change > 0 else ""

        lines.append(
            f"\n🔹 {stock['symbol']}"
            f"\nقیمت آخرین معامله: {stock['price']:,.0f}"
            f"\nتغییر قیمت: {sign}{change:.2f}%"
            f"\nحجم معامله: {stock['volume']:,.0f}"
            f"\nارزش معامله: {stock['value'] / 1e13:.2f} همت"
            f"\nنسبت حجم به حجم مبنا: "
            f"{stock['base_ratio']:.2f}"
        )

    lines.extend([
        "",
        "⚠️ این گزارش به‌تنهایی سیگنال خرید نیست.",
        "حجم نسبت به حجم مبنا، معادل حجم مشکوک تاریخی نیست."
    ])

    return "\n".join(lines)


def main():
    logging.info("Starting Shekar Bourse")

    try:
        rows = get_market_data()
        stocks = analyze_market(rows)

        if not stocks:
            raise ValueError("No valid traded symbols found")

        report = create_report(stocks)
        send_telegram(report)

        logging.info("Market scan completed: %s symbols", len(stocks))

    except Exception as error:
        logging.exception("Market scan failed")

        send_telegram(
            "⚠️ خطا در دریافت اطلاعات بورس تهران\n"
            f"علت: {str(error)[:500]}"
        )


if __name__ == "__main__":
    main()
