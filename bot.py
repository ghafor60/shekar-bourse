
import os
import time
import logging
import requests
from datetime import datetime

# ==========================================
# تنظیمات اصلی
# ==========================================

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

BASE_URL = "https://cdn.tsetmc.com/api"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Referer": "https://www.tsetmc.com/"
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)

# ==========================================
# ارسال پیام تلگرام
# ==========================================

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_ID:
        logging.error("BOT_TOKEN or CHAT_ID is missing")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    try:
        response = session.post(
            url,
            json={
                "chat_id": CHAT_ID,
                "text": message,
                "disable_web_page_preview": True
            },
            timeout=20
        )

        response.raise_for_status()
        result = response.json()

        if not result.get("ok"):
            logging.error("Telegram rejected the message: %s", result)
            return False

        return True

    except Exception:
        logging.exception("Telegram sending failed")
        return False


# ==========================================
# دریافت اطلاعات از TSETMC
# ==========================================

def get_json(path, params=None):
    url = f"{BASE_URL}/{path}"

    response = session.get(
        url,
        params=params,
        timeout=30
    )

    response.raise_for_status()

    return response.json()


def number(value, default=0):
    try:
        if value is None or value == "-":
            return default
        return float(value)
    except (ValueError, TypeError):
        return default


def get_field(row, *names, default=0):
    for name in names:
        if name in row and row[name] is not None:
            return row[name]
    return default


def get_market_data():
    params = [
        ("market", 0),
        ("industrialGroup", ""),
        ("withBestLimits", "true"),
        ("showTraded", "false"),
        ("hEven", 0),
        ("RefID", 0),
    ]

    for i in range(9):
        params.append((f"paperTypes[{i}]", i + 1))

    data = get_json(
        "ClosingPrice/GetMarketWatch",
        params=params
    )

    if isinstance(data, dict):
        rows = data.get("marketwatch", [])
    elif isinstance(data, list):
        rows = data
    else:
        rows = []

    if not isinstance(rows, list):
        raise ValueError("Unexpected marketwatch response format")

    logging.info("Received %s market records", len(rows))

    symbols = []

    for row in rows:
        if not isinstance(row, dict):
            continue

        symbol = str(
            get_field(row, "lVal18AFC", "lVal18", default="")
        ).strip()

        last = number(
            get_field(row, "pDrCotVal", "pl")
        )

        yesterday = number(
            get_field(row, "priceYesterday", "py")
        )

        volume = number(
            get_field(row, "qTotTran5J", "tvol")
        )

        value = number(
            get_field(row, "qTotCap", "tval")
        )

        base_volume = number(
            get_field(row, "baseVol", "bvol")
        )

        close = number(
            get_field(row, "pClosing", "pc")
        )

        count = number(
            get_field(row, "zTotTran", "tno")
        )

        if not symbol or last <= 0 or volume <= 0:
            continue

        if yesterday > 0:
            change = ((last - yesterday) / yesterday) * 100
        else:
            change = 0

        volume_ratio = (
            volume / base_volume
            if base_volume > 0 else 0
        )

        symbols.append({
            "symbol": symbol,
            "last": last,
            "close": close,
            "yesterday": yesterday,
            "change": change,
            "volume": volume,
            "value": value,
            "base_volume": base_volume,
            "volume_ratio": volume_ratio,
            "count": count,
            "insCode": str(row.get("insCode", "")),
            "raw": row
        })

    logging.info("Valid traded symbols: %s", len(symbols))

    return symbols


# ==========================================
# دریافت اطلاعات حقیقی و حقوقی
# ==========================================

def get_client_types():
    try:
        data = get_json("ClientType/GetClientTypeAll")

        rows = []

        if isinstance(data, dict):
            rows = data.get("clientTypeAllDto", [])

        elif isinstance(data, list):
            rows = data

        result = {}

        for row in rows:
            if not isinstance(row, dict):
                continue

            code = str(
                get_field(row, "insCode", "inscode", default="")
            )

            if not code:
                continue

            buy_individual = number(
                row.get("buy_I_Volume")
            )

            sell_individual = number(
                row.get("sell_I_Volume")
            )

            buy_legal = number(
                row.get("buy_N_Volume")
            )

            sell_legal = number(
                row.get("sell_N_Volume")
            )

            result[code] = {
                "buy_individual": buy_individual,
                "sell_individual": sell_individual,
                "buy_legal": buy_legal,
                "sell_legal": sell_legal,
                "net_individual": (
                    buy_individual - sell_individual
                ),
                "buy_count": number(
                    row.get("buy_CountI")
                ),
                "sell_count": number(
                    row.get("sell_CountI")
                )
            }

        logging.info(
            "Client type records: %s",
            len(result)
        )

        return result

    except Exception:
        logging.exception("Client type data unavailable")
        return {}


# ==========================================
# بررسی سفارش های خرید و فروش
# ==========================================

def get_order_book(ins_code):
    if not ins_code:
        return None

    try:
        data = get_json(f"BestLimits/{ins_code}")

        if isinstance(data, dict):
            rows = data.get("bestLimits", [])
        elif isinstance(data, list):
            rows = data
        else:
            rows = []

        if not isinstance(rows, list):
            return None

        buy_volume = 0
        sell_volume = 0

        for row in rows:
            if not isinstance(row, dict):
                continue

            buy_volume += number(
                get_field(
                    row,
                    "qTitMeDem",
                    "qd"
                )
            )

            sell_volume += number(
                get_field(
                    row,
                    "qTitMeOf",
                    "qo"
                )
            )

        return {
            "buy_volume": buy_volume,
            "sell_volume": sell_volume
        }

    except Exception:
        logging.warning(
            "Order book unavailable for %s",
            ins_code
        )
        return None


# ==========================================
# تحلیل و شناسایی فرصت ها
# ==========================================

def analyze_market(symbols, client_data):

    alerts = []

    for item in symbols:

        symbol = item["symbol"]
        change = item["change"]
        volume_ratio = item["volume_ratio"]
        value = item["value"]

        signals = []
        score = 0

        # 1. افزایش حجم نسبت به حجم مبنا
        if volume_ratio >= 2:
            signals.append(
                f"افزایش حجم: {volume_ratio:.1f} برابر حجم مبنا"
            )
            score += 2

        if volume_ratio >= 4:
            signals.append("حجم بسیار بالا")
            score += 1

        # 2. افزایش قیمت همراه با حجم
        if change >= 2 and volume_ratio >= 1.5:
            signals.append("افزایش قیمت همراه با حجم")
            score += 2

        # 3. افت قیمت با حجم بالا
        if change <= -2 and volume_ratio >= 2:
            signals.append("فشار فروش غیرعادی")
            score += 1

        # 4. کاهش فشار فروش احتمالی
        if -1.5 <= change <= 1.5 and volume_ratio >= 2:
            signals.append("ثبات قیمت با حجم بالا؛ احتمال جذب عرضه")
            score += 2

        # 5. بررسی ورود و خروج پول حقیقی
        client = client_data.get(item["insCode"])

        if client:
            net = client["net_individual"]

            if net > 0:
                signals.append(
                    f"ورود پول حقیقی: {net:,.0f} سهم"
                )
                score += 2

            elif net < 0:
                signals.append(
                    f"خروج پول حقیقی: {abs(net):,.0f} سهم"
                )

            # قدرت خریدار حقیقی
            buy_count = client["buy_count"]
            sell_count = client["sell_count"]

            if buy_count > 0 and sell_count > 0:
                buy_power = (
                    client["buy_individual"] / buy_count
                )

                sell_power = (
                    client["sell_individual"] / sell_count
                )

                if sell_power > 0:
                    power_ratio = buy_power / sell_power

                    if power_ratio >= 2:
                        signals.append(
                            f"قدرت خریدار حقیقی: {power_ratio:.1f}"
                        )
                        score += 2

        # 6. بررسی دفتر سفارش برای نمادهای مهم
        order_book = None

        if score >= 2 and item["insCode"]:
            order_book = get_order_book(
                item["insCode"]
            )

            time.sleep(0.3)

        if order_book:
            buy_q = order_book["buy_volume"]
            sell_q = order_book["sell_volume"]

            if buy_q > 0 and sell_q > 0:
                ratio = buy_q / sell_q

                if ratio >= 2:
                    signals.append(
                        "تقاضای سفارش‌ها بیشتر از عرضه است"
                    )
                    score += 1

                elif ratio <= 0.5:
                    signals.append(
                        "عرضه سفارش‌ها بیشتر از تقاضاست"
                    )

        # 7. تولید هشدار
        if signals and score >= 2:

            alerts.append({
                "symbol": symbol,
                "last": item["last"],
                "change": change,
                "volume": item["volume"],
                "value": value,
                "score": score,
                "signals": signals
            })

    alerts.sort(
        key=lambda x: x["score"],
        reverse=True
    )

    return alerts


# ==========================================
# ساخت گزارش تلگرام
# ==========================================

def create_report(symbols, alerts):

    now = datetime.now().strftime(
        "%Y-%m-%d  %H:%M"
    )

    total_value = sum(
        item["value"] for item in symbols
    )

    lines = [
        "🎯 شکارچی بورس ایران",
        "━━━━━━━━━━━━━━━━",
        f"🕒 زمان: {now}",
        f"📊 تعداد نمادهای معامله‌شده: {len(symbols)}",
        f"💰 ارزش معاملات ثبت‌شده: {total_value:,.0f}",
        f"🚨 تعداد هشدارها: {len(alerts)}",
        "━━━━━━━━━━━━━━━━"
    ]

    if not alerts:
        lines.append(
            "در این نوبت سیگنال قابل توجهی شناسایی نشد."
        )

    for item in alerts[:20]:

        lines.extend([
            "",
            f"🔔 نماد: {item['symbol']}",
            f"💵 آخرین قیمت: {item['last']:,.0f}",
            f"📈 تغییر قیمت: {item['change']:.2f}%",
            f"📦 حجم معاملات: {item['volume']:,.0f}",
            f"⭐ امتیاز هشدار: {item['score']}",
            "نشانه‌ها:"
        ])

        for signal in item["signals"]:
            lines.append(f"▫️ {signal}")

        lines.append("━━━━━━━━━━━━━━━━")

    lines.append(
        "⚠️ هشدارها صرفاً برای بررسی بیشتر هستند؛ "
        "سیگنال قطعی خرید یا فروش نیستند."
    )

    return "\n".join(lines)


# ==========================================
# اجرای اصلی ربات
# ==========================================

def main():

    logging.info("Pump Hunter started")

    try:

        if not BOT_TOKEN or not CHAT_ID:
            raise ValueError(
                "BOT_TOKEN or CHAT_ID is not configured"
            )

        symbols = get_market_data()

        if not symbols:
            raise ValueError(
                "Market API returned no valid traded symbols. "
                "Check API response, market status or network."
            )

        client_data = get_client_types()

        alerts = analyze_market(
            symbols,
            client_data
        )

        report = create_report(
            symbols,
            alerts
        )

        if not send_telegram(report):
            logging.error("Report was not delivered to Telegram")
            raise RuntimeError("Telegram delivery failed")

        logging.info("Market scan completed successfully")

    except Exception as error:

        logging.exception("Market scan failed")

        send_telegram(
            "⚠️ خطا در ربات شکارچی بورس\n"
            f"علت: {str(error)[:800]}"
        )


if __name__ == "__main__":
    main()
