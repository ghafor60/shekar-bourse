
import os
import time
import logging
from datetime import datetime
from typing import Any

import requests

# ==========================================
# SHEKAR-BOURSE | شکارچی بورس ایران
# ==========================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "").strip()

MARKET_URL = "https://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx"
CLIENT_URL = "https://old.tsetmc.com/tsev2/data/ClientTypeAll.aspx"

TIMEOUT = 45
MAX_MESSAGE = 3900

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Referer": "https://www.tsetmc.com/",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

session = requests.Session()
session.headers.update(HEADERS)


# ==========================================
# تبدیل اعداد
# ==========================================

def to_int(value: Any, default=0):
    try:
        value = str(value).strip().replace(",", "")
        if not value or value == "-":
            return default
        return int(float(value))
    except (ValueError, TypeError, OverflowError):
        return default


# ==========================================
# دریافت اطلاعات متنی
# ==========================================

def get_text(url, params=None):
    response = session.get(
        url,
        params=params,
        timeout=TIMEOUT
    )

    logging.info(
        "HTTP STATUS: %s",
        response.status_code
    )

    response.raise_for_status()

    for encoding in ("utf-8-sig", "cp1256"):
        try:
            return response.content.decode(encoding)
        except UnicodeDecodeError:
            continue

    return response.content.decode(
        "utf-8",
        errors="replace"
    )


# ==========================================
# خواندن اطلاعات نمادها
# ==========================================

def parse_market_rows(raw_rows):

    symbols = []

    for raw_row in raw_rows.split(";"):

        raw_row = raw_row.strip()

        if not raw_row:
            continue

        fields = raw_row.split(",")

        if len(fields) < 26:
            continue

        ins_code = fields[0].strip()
        symbol = fields[2].strip()
        name = fields[3].strip()

        last = to_int(fields[7])
        close = to_int(fields[6])
        trades = to_int(fields[8])
        volume = to_int(fields[9])
        value = to_int(fields[10])
        yesterday = to_int(fields[13])
        base_volume = to_int(fields[15])

        if not ins_code or not symbol:
            continue

        if last <= 0 and close <= 0:
            continue

        reference_price = last if last > 0 else close

        change = (
            (reference_price - yesterday)
            / yesterday * 100
            if yesterday > 0 else 0
        )

        symbols.append({
            "ins_code": ins_code,
            "symbol": symbol,
            "name": name,
            "last": last,
            "close": close,
            "yesterday": yesterday,
            "change": change,
            "trades": trades,
            "volume": volume,
            "value": value,
            "base_volume": base_volume,
            "volume_ratio": (
                volume / base_volume
                if base_volume > 0 else 0
            )
        })

    return symbols


# ==========================================
# خواندن پنج سطح سفارش
# ==========================================

def parse_order_book(raw_limits):

    result = {}

    for raw_row in raw_limits.split(";"):

        if not raw_row.strip():
            continue

        fields = raw_row.split(",")

        if len(fields) < 8:
            continue

        ins_code = fields[0].strip()
        level = to_int(fields[1])

        buy_volume = to_int(fields[6])
        sell_volume = to_int(fields[7])

        if not ins_code:
            continue

        if ins_code not in result:
            result[ins_code] = {
                "buy_total": 0,
                "sell_total": 0,
                "buy_level1": 0,
                "sell_level1": 0
            }

        result[ins_code]["buy_total"] += buy_volume
        result[ins_code]["sell_total"] += sell_volume

        if level == 1:
            result[ins_code]["buy_level1"] = buy_volume
            result[ins_code]["sell_level1"] = sell_volume

    return result


# ==========================================
# دریافت اطلاعات حقیقی و حقوقی
# ==========================================

def get_client_types():

    try:

        raw = get_text(CLIENT_URL)

        result = {}

        for line in raw.split(";"):

            if not line.strip():
                continue

            fields = line.split(",")

            if len(fields) < 9:
                continue

            ins_code = fields[0].strip()

            if not ins_code:
                continue

            buy_count = to_int(fields[1])
            buy_volume = to_int(fields[3])

            sell_count = to_int(fields[5])
            sell_volume = to_int(fields[7])

            result[ins_code] = {
                "buy_count": buy_count,
                "sell_count": sell_count,
                "buy_volume": buy_volume,
                "sell_volume": sell_volume,
                "net": buy_volume - sell_volume
            }

        logging.info(
            "تعداد اطلاعات حقیقی و حقوقی: %s",
            len(result)
        )

        return result

    except Exception as error:

        logging.warning(
            "دریافت اطلاعات حقیقی و حقوقی ناموفق بود: %s",
            str(error)[:250]
        )

        return {}


# ==========================================
# دریافت دیده بان بازار
# ==========================================

def get_market_data():

    raw = get_text(
        MARKET_URL,
        params={
            "h": 0,
            "r": 0
        }
    )

    parts = raw.split("@")

    if len(parts) < 5:

        raise ValueError(
            "ساختار پاسخ دیده بان بورس معتبر نیست. "
            f"تعداد بخش ها: {len(parts)}"
        )

    raw_prices = parts[2]
    raw_limits = parts[3]

    logging.info(
        "طول پاسخ خام: %s",
        len(raw)
    )

    logging.info(
        "طول اطلاعات قیمت: %s",
        len(raw_prices)
    )

    logging.info(
        "طول اطلاعات سفارش: %s",
        len(raw_limits)
    )

    symbols = parse_market_rows(raw_prices)

    order_book = parse_order_book(raw_limits)

    traded = [
        item for item in symbols
        if item["volume"] > 0
        and item["trades"] > 0
    ]

    logging.info(
        "تعداد کل نمادهای خوانده شده: %s",
        len(symbols)
    )

    logging.info(
        "تعداد نمادهای دارای معامله: %s",
        len(traded)
    )

    logging.info(
        "تعداد نمادهای دارای اطلاعات سفارش: %s",
        len(order_book)
    )

    if not symbols:

        raise ValueError(
            "هیچ نمادی از اطلاعات دیده بان قابل استخراج نبود. "
            "احتمال تغییر ساختار اطلاعات TSETMC وجود دارد."
        )

    if not traded:

        raise ValueError(
            "نمادها دریافت شدند اما معامله ای ثبت نشده است. "
            "بازار ممکن است بسته باشد یا اطلاعات معاملات در دسترس نباشد."
        )

    return traded, order_book


# ==========================================
# تحلیل بازار
# ==========================================

def analyze_market(symbols, order_book, client_types):

    alerts = []

    for item in symbols:

        signals = []
        score = 0

        code = item["ins_code"]
        ratio = item["volume_ratio"]
        change = item["change"]

        # حجم نسبت به حجم مبنا
        if ratio >= 1:

            signals.append(
                f"حجم معامله به حجم مبنا: {ratio:.2f} برابر"
            )

            score += 1

        if ratio >= 2:

            signals.append(
                "حجم معامله بیش از دو برابر حجم مبنا"
            )

            score += 1

        # تغییر قیمت
        if change >= 2:

            signals.append(
                "افزایش قیمت بیش از دو درصد"
            )

            score += 1

        elif change <= -2:

            signals.append(
                "افت قیمت بیش از دو درصد"
            )

            score += 1

        # ورود و خروج پول حقیقی
        client = client_types.get(code)

        if client:

            net = client["net"]

            if net > 0:

                signals.append(
                    f"خالص خرید حقیقی: {net:,.0f} سهم"
                )

                score += 2

            elif net < 0:

                signals.append(
                    f"خالص فروش حقیقی: {abs(net):,.0f} سهم"
                )

            buy_count = client["buy_count"]
            sell_count = client["sell_count"]

            if buy_count > 0 and sell_count > 0:

                average_buy = (
                    client["buy_volume"] / buy_count
                )

                average_sell = (
                    client["sell_volume"] / sell_count
                )

                if average_sell > 0:

                    power = average_buy / average_sell

                    if power >= 2:

                        signals.append(
                            f"قدرت سرانه خریدار حقیقی: {power:.2f}"
                        )

                        score += 1

        # بررسی سفارش های خرید و فروش
        book = order_book.get(code)

        if book:

            buy = book["buy_total"]
            sell = book["sell_total"]

            if buy > 0 and sell > 0:

                imbalance = buy / sell

                if imbalance >= 2:

                    signals.append(
                        "حجم سفارش خرید در پنج سطح "
                        "حداقل دو برابر فروش است"
                    )

                    score += 1

                elif imbalance <= 0.5:

                    signals.append(
                        "حجم سفارش فروش در پنج سطح "
                        "حداقل دو برابر خرید است"
                    )

        if score >= 2 and signals:

            alerts.append({
                "symbol": item["symbol"],
                "last": item["last"],
                "change": change,
                "volume": item["volume"],
                "value": item["value"],
                "score": score,
                "signals": signals
            })

    alerts.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return alerts


# ==========================================
# تقسیم پیام تلگرام
# ==========================================

def split_message(message):

    chunks = []
    current = ""

    for line in message.splitlines():

        candidate = (
            line if not current
            else current + "\n" + line
        )

        if len(candidate) > MAX_MESSAGE:

            if current:
                chunks.append(current)

            current = line[:MAX_MESSAGE]

        else:
            current = candidate

    if current:
        chunks.append(current)

    return chunks


# ==========================================
# ارسال تلگرام
# ==========================================

def send_telegram(message):

    if not BOT_TOKEN or not CHAT_ID:

        logging.error(
            "توکن یا شناسه چت تلگرام تنظیم نشده است."
        )

        return False

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendMessage"
    )

    try:

        for chunk in split_message(message):

            response = session.post(
                url,
                json={
                    "chat_id": CHAT_ID,
                    "text": chunk,
                    "disable_web_page_preview": True
                },
                timeout=25
            )

            response.raise_for_status()

            result = response.json()

            if not result.get("ok"):

                raise RuntimeError(
                    "تلگرام پیام را نپذیرفت: "
                    + str(result)[:300]
                )

            time.sleep(0.3)

        return True

    except Exception:

        logging.exception(
            "ارسال پیام تلگرام ناموفق بود."
        )

        return False


# ==========================================
# ساخت گزارش
# ==========================================

def create_report(symbols, alerts):

    now = datetime.now().strftime(
        "%Y-%m-%d %H:%M UTC"
    )

    total_value = sum(
        item["value"] for item in symbols
    )

    lines = [

        "🎯 شکارچی بورس ایران",
        "Shekar-bourse",
        "━━━━━━━━━━━━━━━━━━",

        f"🕒 زمان: {now}",

        f"📊 نمادهای دارای معامله: {len(symbols):,}",

        f"💰 ارزش معاملات ثبت شده: {total_value:,}",

        f"🚨 تعداد هشدارها: {len(alerts)}",

        "━━━━━━━━━━━━━━━━━━"
    ]

    if not alerts:

        lines.append(
            "در این نوبت هشدار قابل توجهی شناسایی نشد."
        )

    for item in alerts[:20]:

        lines.extend([

            "",

            f"🔔 نماد: {item['symbol']}",

            f"💵 آخرین قیمت: {item['last']:,}",

            f"📈 تغییر قیمت: {item['change']:.2f}٪",

            f"📦 حجم معاملات: {item['volume']:,}",

            f"⭐ امتیاز بررسی: {item['score']}",

            "نشانه ها:"
        ])

        for signal in item["signals"]:

            lines.append(
                f"▫️ {signal}"
            )

        lines.append(
            "━━━━━━━━━━━━━━━━━━"
        )

    lines.append(
        "⚠️ این گزارش سیگنال قطعی خرید یا فروش نیست."
    )

    lines.append(
        "ℹ️ نسبت حجم به حجم مبنا، میانگین تاریخی حجم نیست."
    )

    return "\n".join(lines)


# ==========================================
# اجرای اصلی
# ==========================================

def main():

    logging.info(
        "شروع اسکن Shekar-bourse"
    )

    if not BOT_TOKEN or not CHAT_ID:

        raise RuntimeError(
            "توکن یا شناسه چت تلگرام در Secrets تنظیم نشده است."
        )

    try:

        symbols, order_book = get_market_data()

        client_types = get_client_types()

        alerts = analyze_market(
            symbols,
            order_book,
            client_types
        )

        report = create_report(
            symbols,
            alerts
        )

        if not send_telegram(report):

            raise RuntimeError(
                "گزارش بازار به تلگرام ارسال نشد."
            )

        logging.info(
            "اسکن با موفقیت پایان یافت. "
            "نمادها: %s | هشدارها: %s",
            len(symbols),
            len(alerts)
        )

    except Exception as error:

        logging.exception(
            "اسکن بازار با خطا متوقف شد."
        )

        send_telegram(
            "⚠️ خطا در ربات شکارچی بورس\n"
            f"شرح خطا: {str(error)[:700]}\n"
            "لطفاً گزارش GitHub Actions را بررسی کنید."
        )

        raise


# ==========================================
# آخرین خط اجرای برنامه
# ==========================================

if __name__ == "__main__":
    main()
