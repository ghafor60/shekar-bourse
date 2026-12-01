
import os
import requests
import logging
from datetime import datetime

# Shekar Bourse - Iran Stock Market Scanner

BOT_TOKEN = os.getenv("BOT_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(message)s"
)

def send_telegram(message):
    if not BOT_TOKEN or not CHAT_ID:
        logging.error("Telegram settings are missing")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    try:
        response = requests.post(
            url,
            data={
                "chat_id": CHAT_ID,
                "text": message
            },
            timeout=20
        )
        response.raise_for_status()
        return True
    except requests.RequestException as error:
        logging.error(f"Telegram error: {error}")
        return False


def detect_signals(stock):
    signals = []

    if stock["volume_ratio"] >= 2:
        signals.append("افزایش غیرعادی حجم")

    if stock["buy_power"] >= 2:
        signals.append("قدرت خرید بالا")

    if stock["real_money"] > 0:
        signals.append("ورود پول حقیقی")

    if stock["sell_queue_reduction"] >= 50:
        signals.append("کاهش قابل توجه صف فروش")

    if stock["price_change"] < 0 and stock["volume_ratio"] >= 2:
        signals.append("افت قیمت همراه با افزایش حجم")

    return signals


def main():
    logging.info("Shekar Bourse started")

    message = (
        "شکارچی بورس ایران فعال شد!\n"
        "نسخه اولیه سیستم\n"
        f"زمان اجرا: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
        "مرحله بعد: اتصال به داده های واقعی بازار"
    )

    send_telegram(message)


if __name__ == "__main__":
    main()
