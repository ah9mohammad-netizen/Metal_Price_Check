"""
Metal & Commodity Price Dashboard
==================================
A Flask-based web dashboard that reuses the existing Telegram bot scrapers
to display live prices for metals, currencies, and Iran Mercantile Exchange.

Usage:
    python dashboard.py                  # runs on http://localhost:5000
    PORT=8080 python dashboard.py        # custom port
"""

import os
import json
import logging
from datetime import datetime, timedelta, timezone
from flask import Flask, render_template, jsonify

# We need BOT_TOKEN for config.py to not exit — set a dummy if missing
if not os.environ.get('BOT_TOKEN'):
    os.environ['BOT_TOKEN'] = 'dashboard-mode'

import config
import scrapers

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
app = Flask(__name__)

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
)
logger = logging.getLogger('dashboard')

TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def safe_float(val, default=0.0):
    try:
        return float(str(val).replace(',', ''))
    except (ValueError, TypeError):
        return default


def fmt_number(val, decimals=2):
    """Format a number with commas."""
    try:
        num = float(val)
        if decimals == 0:
            return f"{num:,.0f}"
        return f"{num:,.{decimals}f}"
    except (ValueError, TypeError):
        return "N/A"


# ---------------------------------------------------------------------------
# API: /api/prices  — single JSON with every price the dashboard needs
# ---------------------------------------------------------------------------
@app.route('/api/prices')
def api_prices():
    """Return all prices as structured JSON for the frontend."""
    now = datetime.now(TEHRAN_TZ)
    jy, jm, jd = scrapers.gregorian_to_jalali(now.year, now.month, now.day)

    data = get_livedata_safe()

    # --- Currency -------------------------------------------------------
    usd_toman = safe_float(data.get('usd_toman'))

    # --- Precious metals ------------------------------------------------
    gold_usd = safe_float(data.get('gold_usd'))
    gold_18k = safe_float(data.get('gold_18k_toman'))
    gold_24k = safe_float(data.get('gold_24k_toman'))
    silver_usd = safe_float(data.get('silver_usd'))
    silver_iran = (silver_usd * usd_toman / 31.1035) if silver_usd and usd_toman else 0

    # --- Industrial metals (convert copper from USD/lb → USD/ton) ------
    copper_usd_lb = safe_float(data.get('copper_usd'))
    copper_usd_ton = copper_usd_lb * 2204.62 if copper_usd_lb else 0
    nickel = safe_float(data.get('nickel_usd'))
    zinc = safe_float(data.get('zinc_usd'))
    aluminum = safe_float(data.get('aluminum_usd'))
    lead = safe_float(data.get('lead_usd'))
    tin = safe_float(data.get('tin_usd'))

    # --- Iron ore (TradingEconomics) ------------------------------------
    iron_text = scrapers.get_iron_ore_price()
    iron_match = __import__('re').search(r'\$([\d.]+)', iron_text)
    iron_ore = float(iron_match.group(1)) if iron_match else 0

    # --- IME prices -----------------------------------------------------
    ime_prices = build_ime_prices()

    payload = {
        'timestamp': now.strftime('%Y-%m-%d %H:%M:%S'),
        'jalali': f'{jy}/{jm:02d}/{jd:02d}',
        'tehran_time': now.strftime('%H:%M'),
        'currency': {
            'usd_toman': usd_toman,
            'usd_toman_fmt': fmt_number(usd_toman, 0),
        },
        'precious': [
            {
                'id': 'gold_intl',
                'name_en': 'Gold (International)',
                'name_fa': 'طلا (جهانی)',
                'icon': '🥇',
                'price': gold_usd,
                'price_fmt': fmt_number(gold_usd, 2),
                'unit': 'USD/oz',
            },
            {
                'id': 'gold_18k',
                'name_en': 'Gold 18K (Iran)',
                'name_fa': 'طلای ۱۸ عیار',
                'icon': '🥇',
                'price': gold_18k,
                'price_fmt': fmt_number(gold_18k, 0),
                'unit': 'Toman/g',
            },
            {
                'id': 'gold_24k',
                'name_en': 'Gold 24K (Iran)',
                'name_fa': 'طلای ۲۴ عیار',
                'icon': '🥇',
                'price': gold_24k,
                'price_fmt': fmt_number(gold_24k, 0),
                'unit': 'Toman/g',
            },
            {
                'id': 'silver_intl',
                'name_en': 'Silver (International)',
                'name_fa': 'نقره (جهانی)',
                'icon': '⚪',
                'price': silver_usd,
                'price_fmt': fmt_number(silver_usd, 2),
                'unit': 'USD/oz',
            },
            {
                'id': 'silver_iran',
                'name_en': 'Silver (Iran)',
                'name_fa': 'نقره (ایران)',
                'icon': '⚪',
                'price': silver_iran,
                'price_fmt': fmt_number(silver_iran, 0),
                'unit': 'Toman/g',
            },
        ],
        'industrial': [
            {
                'id': 'copper',
                'name_en': 'Copper',
                'name_fa': 'مس',
                'icon': '🔶',
                'price': copper_usd_ton,
                'price_fmt': fmt_number(copper_usd_ton, 0),
                'unit': 'USD/ton',
            },
            {
                'id': 'nickel',
                'name_en': 'Nickel',
                'name_fa': 'نیکل',
                'icon': '🔘',
                'price': nickel,
                'price_fmt': fmt_number(nickel, 0),
                'unit': 'USD/ton',
            },
            {
                'id': 'zinc',
                'name_en': 'Zinc',
                'name_fa': 'روی',
                'icon': '⚫',
                'price': zinc,
                'price_fmt': fmt_number(zinc, 0),
                'unit': 'USD/ton',
            },
            {
                'id': 'aluminum',
                'name_en': 'Aluminum',
                'name_fa': 'آلومینیوم',
                'icon': '⚪',
                'price': aluminum,
                'price_fmt': fmt_number(aluminum, 0),
                'unit': 'USD/ton',
            },
            {
                'id': 'lead',
                'name_en': 'Lead',
                'name_fa': 'سرب',
                'icon': '🔩',
                'price': lead,
                'price_fmt': fmt_number(lead, 0),
                'unit': 'USD/ton',
            },
            {
                'id': 'tin',
                'name_en': 'Tin',
                'name_fa': 'قلع',
                'icon': '🪙',
                'price': tin,
                'price_fmt': fmt_number(tin, 0),
                'unit': 'USD/ton',
            },
            {
                'id': 'iron_ore',
                'name_en': 'Iron Ore (CFR China)',
                'name_fa': 'سنگ آهن (CFR چین)',
                'icon': '🟤',
                'price': iron_ore,
                'price_fmt': fmt_number(iron_ore, 2),
                'unit': 'USD/ton',
            },
        ],
        'ime': ime_prices,
    }
    return jsonify(payload)


def get_livedata_safe():
    """Wrapper that catches errors from the livedata scraper.
    
    The scraper's get_cached_or_fetch returns a string error message on failure,
    not a dict, so we need to handle both cases.
    """
    try:
        result = scrapers.get_livedata()
        # Check if result is a dict (success) or string (error message)
        if isinstance(result, dict):
            return result
        else:
            logger.warning('livedata returned non-dict: %s', result)
            return {}
    except Exception as exc:
        logger.error('livedata fetch failed: %s', exc)
        return {}


def build_ime_prices():
    """Build a list of IME product dicts for the frontend."""
    prices = scrapers.ime_cache.get('prices') or scrapers.ime_manual_prices or {}
    result = []
    for symbol, d in prices.items():
        result.append({
            'symbol': symbol,
            'name_fa': d.get('name_fa', ''),
            'name_en': d.get('name_en', ''),
            'supplier': d.get('supplier', ''),
            'category': d.get('category', ''),
            'price_toman': d.get('price_toman', 0),
            'price_fmt': fmt_number(d.get('price_toman', 0), 0),
            'date': d.get('date', ''),
            'source': d.get('source', 'proxy' if scrapers.ime_cache.get('last_update') else 'manual'),
        })
    # Sort: iron first, then steel
    result.sort(key=lambda x: (0 if x['category'] == 'iron' else 1, x['name_en']))

    # Data date
    data_date = ''
    for d in prices.values():
        if d.get('date'):
            data_date = scrapers.get_jalali_date_from_str(d['date'])
            break

    is_live = bool(scrapers.ime_cache.get('last_update'))

    return {
        'products': result,
        'data_date': data_date,
        'last_update': scrapers.ime_cache['last_update'].strftime('%H:%M')
            if scrapers.ime_cache.get('last_update') else '',
        'proxy_count': len(scrapers.IME_PROXIES),
        'mode': 'live_proxy' if is_live else 'manual_fallback',
    }


# ---------------------------------------------------------------------------
# HTML route
# ---------------------------------------------------------------------------
@app.route('/')
def index():
    return render_template('dashboard.html')


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    logger.info('🚀 Starting dashboard on port %s', port)
    scrapers.start_ime_scheduler()
    app.run(host='0.0.0.0', port=port, debug=os.environ.get('DEBUG', '0') == '1')
