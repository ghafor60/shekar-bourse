
import os
import json
import time
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

# SHEKAR-BOURSE | شکارچی بورس ایران
# Data source: unofficial public TSETMC CDN API.
# No Codal, no old.tsetmc.com, no paid server.

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
CHAT_ID = os.getenv("CHAT_ID", "").strip()

API_HOSTS = [
    "https://cdn.tsetmc.com",
    "https://cdn10.tsetmc.com",
]

MARKET_PATH = (
    "/api/ClosingPrice/GetMarketWatch"
    "?market=0&paperTypes[0]=1&paperTypes[1]=2&paperTypes[2]=3"
    "&paperTypes[3]=4&paperTypes[4]=5&paperTypes[5]=6"
    "&paperTypes[6]=7&paperTypes[7]=8&paperTypes[8]=9"
    "&withBestLimits=true&hEven=0&RefID=0"
)

CLIENT_TYPE_PATH = "/api/ClientType/GetClientTypeAll"

STATE_FILE = Path("state.json")
TIMEOUT = (12, 25)
MAX_TELEGRAM = 3900
MIN_VALUE_RIAL = 2_000_000_000
VOLUME_MULTIPLIER = 2.0
QUEUE_DROP_RATIO = 0.40
ACTOR_RATIO = 2.0

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

session = requests.Session()
session.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
    "Referer": "https://www.tsetmc.com/",
    "Connection": "keep-alive",
})


def telegram(text):
    if not BOT_TOKEN or not CHAT_ID:
        logging.error("BOT_TOKEN or CHAT_ID is missing.")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    try:
        response = requests.post(
            url,
            json={
                "chat_id": CHAT_ID,
                "text": text[:MAX_TELEGRAM],
                "disable_web_page_preview": True,
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json().get("ok", False)

    except Exception:
        logging.exception("Telegram send failed")
        return False


def load_state():
    try:
        if STATE_FILE.exists():
            return json.loads(
                STATE_FILE.read_text(encoding="utf-8")
            )
    except Exception:
        logging.exception("Could not read state file")

    return {
        "symbols": {},
        "last_source_error_notice": 0
    }


def save_state(state):
    STATE_FILE.write_text(
        json.dumps(
            state,
            ensure_ascii=False,
            separators=(",", ":")
        ),
        encoding="utf-8",
    )


def get_json(path):
    errors = []

    for host in API_HOSTS:
        url = host + path

        for attempt in range(2):
            try:
                response = session.get(
                    url,
                    timeout=TIMEOUT
                )
                response.raise_for_status()

                data = response.json()

                if not isinstance(data, dict):
                    raise ValueError(
                        "Unexpected JSON response type"
                    )

                return data, host

            except Exception as exc:
                errors.append(
                    f"{host}: {type(exc).__name__}: {exc}"
                )
                time.sleep(1.5 * (attempt + 1))

    raise RuntimeError(
        "All TSETMC API hosts failed. "
        + " | ".join(errors)
    )


def unwrap(payload, preferred_keys):
    for key in preferred_keys:
        value = payload.get(key)

        if isinstance(value, list):
            return value

        if isinstance(value, dict):
            for nested in value.values():
                if isinstance(nested, list):
                    return nested

    for value in payload.values():
        if isinstance(value, list):
            return value

    return []


def number(row, *keys):
    for key in keys:
        value = row.get(key)

        if value is None:
            continue

        try:
            if isinstance(value, str):
                value = value.replace(",", "").strip()

            return float(value)

        except (TypeError, ValueError):
            continue

    return 0.0


def text_value(row, *keys):
    for key in keys:
        value = row.get(key)

        if value not in (None, ""):
            return str(value).strip()

    return ""


def normalise_symbol(value):
    return value.replace("ي", "ی").replace("ك", "ک").strip()

def parse_market_rows(payload):
    rows = unwrap(
        payload,
        ["marketwatch", "marketWatch", "marketWatchData"]
    )

    parsed = []

    for row in rows:
        if not isinstance(row, dict):
            continue

        symbol = normalise_symbol(
            text_value(row, "lVal18AFC", "symbol", "lVal30")
        )

        ins_code = text_value(row, "insCode", "inscode")

        if not symbol or not ins_code:
            continue

        last_price = number(
            row, "pDrCotVal", "pl", "lastPrice"
        )

        close_price = number(
            row, "pClosing", "pc", "closingPrice"
        )

        yesterday = number(
            row, "priceYesterday", "py", "yesterdayPrice"
        )

        volume = number(
            row, "qTotTran5J", "volume", "qTotTran"
        )

        value = number(
            row, "qTotCap", "value"
        )

        low = number(
            row, "priceMin", "pMin"
        )

        high = number(
            row, "priceMax", "pMax"
        )

        book = row.get(
            "blDs",
            row.get("bestLimits", [])
        )

        if isinstance(book, str):
            try:
                book = json.loads(book)
            except Exception:
                book = []

        buy_queue = 0.0
        sell_queue = 0.0

        if isinstance(book, list):
            for level in book:
                if not isinstance(level, dict):
                    continue

                buy_queue += number(
                    level,
                    "qTitMeDem",
                    "buyVolume",
                    "demVolume"
                )

                sell_queue += number(
                    level,
                    "qTitMeOf",
                    "sellVolume",
                    "ofVolume"
                )

        parsed.append({
            "symbol": symbol,
            "ins_code": ins_code,
            "last": last_price,
            "close": close_price,
            "yesterday": yesterday,
            "volume": volume,
            "value": value,
            "low": low,
            "high": high,
            "buy_queue": buy_queue,
            "sell_queue": sell_queue,
            "raw": row,
        })

    return parsed


def parse_client_rows(payload):
    rows = unwrap(
        payload,
        ["clientTypeAllDto", "clientTypeAll", "clientType"]
    )

    result = {}

    for row in rows:
        if not isinstance(row, dict):
            continue

        ins_code = text_value(
            row, "insCode", "inscode"
        )

        if not ins_code:
            continue

        buy_i = number(
            row,
            "buy_I_Volume",
            "buyIVolume",
            "buy_I_Vol"
        )

        sell_i = number(
            row,
            "sell_I_Volume",
            "sellIVolume",
            "sell_I_Vol"
        )

        buy_n = number(
            row,
            "buy_N_Volume",
            "buyNVolume",
            "buy_N_Vol"
        )

        sell_n = number(
            row,
            "sell_N_Volume",
            "sellNVolume",
            "sell_N_Vol"
        )

        result[ins_code] = {
            "buy_i": buy_i,
            "sell_i": sell_i,
            "buy_n": buy_n,
            "sell_n": sell_n,
        }

    return result


def fmt_price(value):
    return f"{value:,.0f}" if value else "نامشخص"


def build_alerts(rows, client_data, state):
    old_symbols = state.get("symbols", {})
    new_symbols = {}
    alerts = []

    for item in rows:
        symbol = item["symbol"]
        code = item["ins_code"]

        old = old_symbols.get(code, {})

        last = item["last"] or item["close"]
        yesterday = item["yesterday"]

        change_pct = (
            ((last / yesterday) - 1) * 100
            if last and yesterday else 0
        )

        previous_volume = number(old, "volume")
        previous_delta = number(old, "delta_volume")

        delta_volume = (
            max(0.0, item["volume"] - previous_volume)
            if previous_volume > 0 else 0.0
        )

        volume_ratio = (
            delta_volume / previous_delta
            if previous_delta > 0 else 0.0
        )

        if (
            previous_delta > 0
            and volume_ratio >= VOLUME_MULTIPLIER
        ):
            alerts.append(
                f"📊 افزایش شتاب حجم: {symbol}\n"
                f"حجم معامله‌شده در این بازه نسبت به "
                f"بازه قبل: {volume_ratio:.1f} برابر"
            )

        if yesterday and last and change_pct <= -2:
            alerts.append(
                f"🔻 افت قیمت: {symbol}\n"
                f"آخرین قیمت: {fmt_price(last)} ریال\n"
                f"تغییر نسبت به دیروز: {change_pct:.2f}%"
            )

        previous_sell_queue = number(
            old, "sell_queue"
        )

        current_sell_queue = item["sell_queue"]

        if (
            previous_sell_queue > 0
            and current_sell_queue >= 0
            and item["low"] > 0
            and last <= item["low"] * 1.005
            and (
                previous_sell_queue - current_sell_queue
            ) / previous_sell_queue >= QUEUE_DROP_RATIO
        ):
            alerts.append(
                f"🟠 کاهش صف فروش احتمالی: {symbol}\n"
                f"صف فروش قبلی: "
                f"{fmt_price(previous_sell_queue)} سهم\n"
                f"صف فروش فعلی: "
                f"{fmt_price(current_sell_queue)} سهم"
            )

        flow = client_data.get(code)

        if flow:
            individual_net = (
                flow["buy_i"] - flow["sell_i"]
            )

            legal_net = (
                flow["buy_n"] - flow["sell_n"]
            )

            if individual_net > 0 and flow["sell_i"] > 0:
                ratio = (
                    flow["buy_i"] / flow["sell_i"]
                )

                if (
                    ratio >= ACTOR_RATIO
                    and individual_net >= 100_000
                ):
                    alerts.append(
                        f"🟢 ورود پول حقیقی: {symbol}\n"
                        f"خرید حقیقی: "
                        f"{fmt_price(flow['buy_i'])} سهم\n"
                        f"فروش حقیقی: "
                        f"{fmt_price(flow['sell_i'])} سهم\n"
                        f"قدرت خرید حجمی: {ratio:.2f}"
                    )

            if legal_net > 0 and flow["sell_n"] > 0:
                legal_ratio = (
                    flow["buy_n"] / flow["sell_n"]
                )

                if (
                    legal_ratio >= ACTOR_RATIO
                    and legal_net >= 100_000
                ):
                    alerts.append(
                        f"👤 خرید خالص حقوقی: {symbol}\n"
                        f"خرید حقوقی: "
                        f"{fmt_price(flow['buy_n'])} سهم\n"
                        f"فروش حقوقی: "
                        f"{fmt_price(flow['sell_n'])} سهم"
                    )

        new_symbols[code] = {
            "volume": item["volume"],
            "delta_volume": delta_volume,
            "sell_queue": current_sell_queue,
            "buy_queue": item["buy_queue"],
            "last": last,
            "symbol": symbol,
            "updated": datetime.now(
                timezone.utc
            ).isoformat(),
        }

    state["symbols"] = new_symbols

    return alerts

def market_is_open():
    # Tehran exchange session:
    # Saturday to Wednesday, 09:00-12:30

    now = datetime.now(
        timezone.utc
    ) + timedelta(hours=3, minutes=30)

    return now.weekday() in (5, 6, 0, 1, 2) and (
        (now.hour > 9 or (
            now.hour == 9 and now.minute >= 0
        ))
        and
        (now.hour < 12 or (
            now.hour == 12 and now.minute <= 30
        ))
    )


def main():
    if not BOT_TOKEN or not CHAT_ID:
        raise RuntimeError(
            "GitHub Secrets BOT_TOKEN and CHAT_ID are required."
        )

    state = load_state()

    if not market_is_open():
        logging.info(
            "Outside Tehran trading hours. Nothing to scan."
        )
        return

    market_payload, market_host = get_json(
        MARKET_PATH
    )

    rows = parse_market_rows(
        market_payload
    )

    if not rows:
        raise RuntimeError(
            "TSETMC market-watch response had no recognised symbols."
        )

    client_data = {}

    try:
        client_payload, _ = get_json(
            CLIENT_TYPE_PATH
        )

        client_data = parse_client_rows(
            client_payload
        )

    except Exception as exc:
        logging.warning(
            "Client-type data unavailable: %s",
            exc
        )

    alerts = build_alerts(
        rows,
        client_data,
        state
    )

    state["last_success"] = datetime.now(
        timezone.utc
    ).isoformat()

    state["last_host"] = market_host

    save_state(state)

    if alerts:
        header = (
            "🎯 SHEKAR-BOURSE | شکارچی بورس\n"
            f"نمادهای بررسی‌شده: {len(rows)}\n"
            f"منبع داده: {market_host}\n\n"
        )

        current = header

        for alert in alerts:
            if (
                len(current) + len(alert) + 2
                > MAX_TELEGRAM
            ):
                telegram(current)

                current = (
                    "🎯 ادامه هشدارهای شکارچی بورس\n\n"
                )

            current += alert + "\n\n"

        if current.strip():
            telegram(current)

    else:
        logging.info(
            "Scan completed; no alert conditions met."
        )

    logging.info(
        "Scan completed. symbols=%s client_records=%s alerts=%s",
        len(rows),
        len(client_data),
        len(alerts)
    )


if __name__ == "__main__":
    try:
        main()

    except Exception as error:
        logging.exception(
            "Scanner failed"
        )

        state = load_state()
        now = time.time()

        # Avoid repeated error messages.
        if (
            now - float(
                state.get(
                    "last_source_error_notice", 0
                )
            ) > 21600
        ):
            telegram(
                "⚠️ شکارچی بورس نتوانست داده بازار را دریافت کند.\n"
                "احتمال محدودیت دسترسی شبکه یا تغییر API وجود دارد.\n"
                f"جزئیات: {str(error)[:900]}"
            )

            state["last_source_error_notice"] = now

            save_state(state)

        raise SystemExit(0)
