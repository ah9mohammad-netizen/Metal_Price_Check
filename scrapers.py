"""
Price fetching - ALL from livedata.ir + IME via BrsApi.ir API (primary) or SOCKS5 proxies (fallback)
===================================================================================================
Primary Source: livedata.ir (Iranian site with all metals + USD/Toman)
IME Primary Source: BrsApi.ir REST API (no proxy needed, uses IME_API_KEY env var)
IME Fallback Source: ime.co.ir via SOCKS5 proxies
Fallback: gold-api.com, TradingEconomics
"""

import requests
from bs4 import BeautifulSoup
import logging
from datetime import datetime, timedelta, timezone
import config
import re
import random
import json
import urllib3
import os

# Disable SSL verification warnings when using SOCKS5 proxies
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

# Cache
price_cache = {}
CACHE_TIME = timedelta(seconds=config.CACHE_DURATION)
IME_CACHE_TIME = timedelta(seconds=1800)  # 30 min cache for IME

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
}

# Tehran timezone (UTC+3:30)
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))


def gregorian_to_jalali(gy, gm, gd):
    """Convert Gregorian date to Jalali (Persian/Shamsi)"""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gm > 2:
        gy2 = gy + 1
    else:
        gy2 = gy
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + \
           ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def get_jalali_date_str(date_obj=None):
    """Get Jalali date string from datetime object"""
    if date_obj is None:
        date_obj = datetime.now(TEHRAN_TZ)
    jy, jm, jd = gregorian_to_jalali(date_obj.year, date_obj.month, date_obj.day)
    return f"{jy}/{jm:02d}/{jd:02d}"


def get_jalali_month_name(month_num):
    """Get Persian month name"""
    months = {
        1: 'فروردین', 2: 'اردیبهشت', 3: 'خرداد',
        4: 'تیر', 5: 'مرداد', 6: 'شهریور',
        7: 'مهر', 8: 'آبان', 9: 'آذر',
        10: 'دی', 11: 'بهمن', 12: 'اسفند'
    }
    return months.get(month_num, str(month_num))


def get_tehran_time():
    """Get current Tehran date and time in numeric Jalali format"""
    now = datetime.now(TEHRAN_TZ)
    jy, jm, jd = gregorian_to_jalali(now.year, now.month, now.day)
    time_str = now.strftime('%H:%M')
    return f"{jd:02d}/{jm:02d}/{jy} - {time_str}"


def get_jalali_date_from_str(date_str):
    """Convert date string (YYYY/MM/DD or 1405/03/31) to numeric Jalali format
    
    Handles both Gregorian and Jalali input formats
    Returns format: DD/MM/YYYY (e.g., 26/03/1405)
    """
    if not date_str:
        return date_str
    
    try:
        # Normalize separators (API may return 2026-08-17, HTML may use 2026/08/17)
        parts = re.split(r'[/-]', date_str.strip())
        if len(parts) == 3:
            year = int(parts[0])
            month = int(parts[1])
            day = int(parts[2])
            
            # Check if it's already Jalali (year between 1300-1500)
            if 1300 <= year <= 1500:
                # Already Jalali
                return f"{day:02d}/{month:02d}/{year}"
            else:
                # Gregorian - convert to Jalali
                jy, jm, jd = gregorian_to_jalali(year, month, day)
                return f"{jd:02d}/{jm:02d}/{jy}"
    except:
        pass
    
    return date_str

# SOCKS5 proxies for IME (auto-updated from hide.mn or configured via env)
IME_PROXIES_FILE = 'ime_proxies.json'
IME_PROXIES = []

def load_proxies():
    """Load proxies from environment variables, file, or default list"""
    proxies = []

    # 1. Environment variables (IME_PROXIES, IME_PROXY, SOCKS_PROXY, PROXY_URL)
    env_proxy = (
        os.environ.get('IME_PROXIES') or
        os.environ.get('IME_PROXY') or
        os.environ.get('SOCKS_PROXY') or
        os.environ.get('PROXY_URL')
    )
    if env_proxy:
        try:
            env_proxy = env_proxy.strip()
            if env_proxy.startswith('['):
                proxies = json.loads(env_proxy)
            else:
                proxies = [p.strip() for p in re.split(r'[\s,;]+', env_proxy) if p.strip()]
        except Exception as e:
            logger.error(f"Failed to parse proxies from environment variable: {e}")

    # 2. File storage
    if not proxies:
        try:
            with open(IME_PROXIES_FILE, 'r') as f:
                proxies = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    # 3. Default fallback proxies
    if not proxies:
        proxies = [
            'socks5://206.123.156.232:7617',
            'socks5://206.123.156.223:4407',
            'socks5://206.123.156.229:4961',
            'socks5://206.123.156.227:4463',
            'socks5://206.123.156.224:5028',
        ]

    # Normalize format (ensure protocol scheme present)
    normalized = []
    for p in proxies:
        p_str = str(p).strip()
        if not p_str:
            continue
        if not re.match(r'^(socks5|socks5h|http|https)://', p_str, re.IGNORECASE):
            p_str = f'socks5://{p_str}'
        normalized.append(p_str)

    return normalized

def save_proxies(proxies):
    """Save proxies to file"""
    try:
        with open(IME_PROXIES_FILE, 'w') as f:
            json.dump(proxies, f)
    except Exception as e:
        logger.error(f"Failed to save proxies: {e}")

def fetch_proxies_from_source():
    """Fetch fresh working proxies hourly from PROXY_SOURCE_URL or hide.mn"""
    source_url = os.environ.get('PROXY_SOURCE_URL') or os.environ.get('IME_PROXY_SOURCE') or getattr(config, 'PROXY_SOURCE_URL', '')

    if source_url:
        logger.info(f"Fetching fresh proxy list from configured source URL: {source_url}")
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            r = requests.get(source_url, headers=headers, timeout=15)
            if r.status_code == 200:
                extracted = []
                # Attempt JSON decoding
                try:
                    data = r.json()
                    if isinstance(data, list):
                        raw_list = data
                    elif isinstance(data, dict):
                        raw_list = data.get('proxies') or data.get('data') or data.get('list') or list(data.values())
                    else:
                        raw_list = []

                    for item in raw_list:
                        if isinstance(item, str):
                            extracted.append(item)
                        elif isinstance(item, dict):
                            ip = item.get('ip') or item.get('host') or item.get('address')
                            port = item.get('port')
                            proto = item.get('type') or item.get('protocol') or 'socks5'
                            if ip and port:
                                extracted.append(f"{proto}://{ip}:{port}")
                except Exception:
                    # Fallback to plain text line decoding
                    lines = r.text.splitlines()
                    for line in lines:
                        line = line.strip()
                        if line and not line.startswith('#'):
                            extracted.append(line)

                # Normalize proxies (ensure scheme present)
                normalized = []
                for p in extracted:
                    p_str = str(p).strip()
                    if not p_str:
                        continue
                    if not re.match(r'^(socks5|socks5h|http|https)://', p_str, re.IGNORECASE):
                        p_str = f'socks5://{p_str}'
                    normalized.append(p_str)

                if normalized:
                    logger.info(f"Successfully fetched {len(normalized)} fresh proxies from source URL")
                    return normalized
                else:
                    logger.warning("Proxy source URL returned empty list or unrecognizable format")
        except Exception as e:
            logger.error(f"Failed to fetch proxies from source URL ({source_url}): {e}")

    # Default fallback scraper
    return fetch_proxies_from_hidemn()

def fetch_proxies_from_geonix():
    """Fetch fresh Iranian proxies hourly from free.geonix.com"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'
        }
        r = requests.get('https://free.geonix.com/en/iran_islamic_republic_of/', 
                        headers=headers, timeout=15)
        if r.status_code == 200:
            soup = BeautifulSoup(r.content, 'html.parser')
            proxies = []
            tables = soup.find_all('table')
            for table in tables:
                rows = table.find_all('tr')
                for row in rows:
                    cells = row.find_all(['td', 'th'])
                    if not cells:
                        continue
                    row_text = row.get_text(strip=True, separator=' ')
                    ip_match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', row_text)
                    if not ip_match:
                        continue
                    ip = ip_match.group(1)
                    
                    # Extract port
                    port = None
                    port_match = re.search(r'(?::|\s)(\d{2,5})(?:\s|$)', row_text)
                    if port_match:
                        port = port_match.group(1)
                    else:
                        for cell in cells:
                            ctext = cell.get_text(strip=True)
                            if ctext.isdigit() and 20 <= int(ctext) <= 65535:
                                port = ctext
                                break
                    
                    if not port:
                        continue
                    
                    # Determine type
                    upper_text = row_text.upper()
                    if 'SOCKS5' in upper_text or 'SOCKS 5' in upper_text:
                        proto = 'socks5'
                    elif 'SOCKS4' in upper_text or 'SOCKS 4' in upper_text:
                        proto = 'socks4'
                    elif 'HTTPS' in upper_text:
                        proto = 'https'
                    else:
                        proto = 'http'
                    
                    proxies.append(f"{proto}://{ip}:{port}")
            
            if proxies:
                logger.info(f"Fetched {len(proxies)} proxies from geonix.com")
                return proxies
    except Exception as e:
        logger.error(f"Failed to fetch proxies from geonix.com: {e}")
    return []

def fetch_proxies_from_hidemn():
    """Fetch fresh SOCKS5 proxies from hide.mn"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        r = requests.get('https://hide.mn/en/proxy-list/countries/iran/', 
                        headers=headers, timeout=15)
        
        if r.status_code == 200:
            soup = BeautifulSoup(r.content, 'html.parser')
            
            # Find proxy table (first table on the page)
            proxies = []
            tables = soup.find_all('table')
            
            for table in tables:
                rows = table.find_all('tr')
                for row in rows[1:]:  # Skip header
                    cells = row.find_all('td')
                    if len(cells) >= 5:
                        ip = cells[0].get_text(strip=True)
                        port = cells[1].get_text(strip=True)
                        proxy_type = cells[4].get_text(strip=True)
                        
                        # Only get SOCKS5 and HTTP proxies
                        if 'SOCKS5' in proxy_type.upper():
                            proxies.append(f'socks5://{ip}:{port}')
                        elif 'HTTP' in proxy_type.upper():
                            proxies.append(f'http://{ip}:{port}')
                
                if proxies:  # Found proxies in first table
                    break
            
            if proxies:
                logger.info(f"Fetched {len(proxies)} proxies from hide.mn")
                return proxies
    except Exception as e:
        logger.error(f"Failed to fetch proxies from hide.mn: {e}")
    
    return []

def update_proxy_list():
    """Update proxy list from all sources hourly (free.geonix.com, hide.mn, and custom PROXY_SOURCE_URL)"""
    global IME_PROXIES
    combined = []

    # 1. Custom proxy source URL if configured
    custom_proxies = fetch_proxies_from_source()
    if custom_proxies:
        combined.extend(custom_proxies)

    # 2. free.geonix.com proxy source
    geonix_proxies = fetch_proxies_from_geonix()
    if geonix_proxies:
        combined.extend(geonix_proxies)

    # 3. hide.mn proxy source
    hidemn_proxies = fetch_proxies_from_hidemn()
    if hidemn_proxies:
        combined.extend(hidemn_proxies)

    # Deduplicate proxies while preserving order
    unique_proxies = list(dict.fromkeys(combined))

    if unique_proxies:
        save_proxies(unique_proxies)
        IME_PROXIES = unique_proxies
        ime_cache['proxy_update_date'] = datetime.now(TEHRAN_TZ)
        logger.info(f"Hourly proxy update: Loaded {len(unique_proxies)} unique working proxies across all sources")
        return unique_proxies

    logger.warning("Hourly proxy update returned no new proxies from active sources; keeping existing proxy list")
    return None

def check_and_update_proxies_hourly():
    """Ensure proxies are checked and refreshed from the source URL hourly (every 3600s)"""
    now = datetime.now(TEHRAN_TZ)
    last_update = ime_cache.get('proxy_update_date')

    # If never updated or > 3600s (1 hour) since last update, fetch fresh list
    if not last_update or (now - last_update).total_seconds() >= 3600:
        logger.info("Hourly trigger: Checking proxy source for fresh working proxies...")
        return update_proxy_list()
    return None

# Load proxies on startup
IME_PROXIES = load_proxies()


def fetch_with_proxy(url, timeout=12):
    """Try to fetch URL through SOCKS5 proxies"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 6.1; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json, text/plain, */*"
    }
    
    # Reload proxies dynamically
    active_proxies = load_proxies()
    random.shuffle(active_proxies)
    
    for proxy_url in active_proxies[:4]:  # Try max 4 proxies
        try:
            proxy_dict = {'http': proxy_url, 'https': proxy_url}
            r = requests.get(url, proxies=proxy_dict, headers=headers, 
                           timeout=timeout, verify=False)
            if r.status_code == 200:
                return r
        except:
            continue
    
    return None


def get_cached_or_fetch(key, fetch_function):
    """Cache mechanism"""
    now = datetime.now()
    if key in price_cache:
        data, timestamp = price_cache[key]
        if now - timestamp < CACHE_TIME:
            return data
    logger.info(f"Fetching: {key}")
    try:
        data = fetch_function()
        price_cache[key] = (data, now)
        return data
    except Exception as e:
        logger.error(f"Error fetching {key}: {e}")
        if key in price_cache:
            data, _ = price_cache[key]
            return data + "\n_(cached)_"
        return "❌ خطا در دریافت اطلاعات"


def fmt(price, currency='', decimals=2):
    """Format price"""
    try:
        num = float(price)
        if decimals == 0:
            return f"{num:,.0f} {currency}".strip()
        return f"{num:,.{decimals}f} {currency}".strip()
    except:
        return "N/A"


# ============================================
# LIVEDATA.IR - Primary source for ALL data
# ============================================
def fetch_livedata():
    """Fetch all prices from livedata.ir"""
    r = requests.get('https://livedata.ir/', headers=HEADERS, timeout=15)
    if r.status_code != 200:
        return {}
    
    soup = BeautifulSoup(r.content, 'html.parser')
    text = soup.get_text()
    
    data = {}
    
    # Gold (USD/oz)
    match = re.search(r'انس طلا\s*([\d,]+)', text)
    if match:
        data['gold_usd'] = match.group(1).replace(',', '')
    
    # Silver (USD/oz)
    match = re.search(r'نقره\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['silver_usd'] = match.group(1).replace(',', '')
    
    # Copper (USD/lb)
    match = re.search(r'مس هایگرید\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['copper_usd'] = match.group(1).replace(',', '')
    
    # Aluminum (USD/ton)
    match = re.search(r'آلومینیوم\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['aluminum_usd'] = match.group(1).replace(',', '')
    
    # Nickel (USD/ton)
    match = re.search(r'نیکل\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['nickel_usd'] = match.group(1).replace(',', '')
    
    # Zinc (USD/ton)
    match = re.search(r'روی\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['zinc_usd'] = match.group(1).replace(',', '')
    
    # Lead (USD/ton)
    match = re.search(r'سرب\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['lead_usd'] = match.group(1).replace(',', '')
    
    # Tin (USD/ton)
    match = re.search(r'قلع\s*\n\s*([\d,]+\.?\d*)', text)
    if match:
        data['tin_usd'] = match.group(1).replace(',', '')
    
    # USD/Toman (exchange rate)
    match = re.search(r'دلار\s*-\s*صرافی\s*\n\s*([\d,]+)', text)
    if match:
        data['usd_toman'] = match.group(1).replace(',', '')
    
    # Gold 18K Iran (Toman/gram) - text: "هر گرم 1816,724,000104.1"
    # Price format: 16,724,000 (with commas every 3 digits)
    match = re.search(r'هر گرم 18(\d{1,3}(?:,\d{3})+)', text)
    if match:
        data['gold_18k_toman'] = match.group(1).replace(',', '')
    
    # Gold 24K Iran (Toman/gram)
    match = re.search(r'هر گرم 24\s*([\d,]+)', text)
    if match:
        data['gold_24k_toman'] = match.group(1).replace(',', '')
    
    return data


def get_livedata():
    return get_cached_or_fetch('livedata', fetch_livedata)


# ============================================
# 1. USD TO TOMAN
# ============================================
def fetch_usd_price():
    data = get_livedata()
    if data.get('usd_toman'):
        return f"💵 **دلار آمریکا:** {fmt(data['usd_toman'], 'تومان', 0)}"
    
    # Fallback: Try TradingEconomics
    try:
        r = requests.get('https://tradingeconomics.com/commodity/iron-ore', headers=HEADERS, timeout=10)
        # ... fallback logic
    except:
        pass
    
    return "💵 **دلار آمریکا:** در حال بروزرسانی..."


def get_usd_price():
    return get_cached_or_fetch('usd', fetch_usd_price)


# ============================================
# 2. GOLD
# ============================================
def fetch_gold_price():
    data = get_livedata()
    result = ""
    
    if data.get('gold_usd'):
        result += f"🥇 **طلا (جهانی):** ${fmt(data['gold_usd'], 'USD/اونس')}\n"
    
    if data.get('gold_18k_toman'):
        result += f"🥇 **طلای ۱۸ عیار (ایران):** {fmt(data['gold_18k_toman'], 'تومان/گرم', 0)}"
    
    if not result:
        # Fallback to gold-api.com
        try:
            r = requests.get('https://api.gold-api.com/price/XAU', timeout=10)
            if r.status_code == 200:
                price = r.json().get('price', 0)
                result = f"🥇 **طلا (جهانی):** ${fmt(price, 'USD/اونس')}"
        except:
            pass
    
    return result.strip() if result else "🥇 **طلا:** خطا در دریافت اطلاعات"


def get_gold_price():
    return get_cached_or_fetch('gold', fetch_gold_price)


# ============================================
# 3. SILVER
# ============================================
def fetch_silver_price():
    """Silver: International USD + calculated Iran Toman/gram"""
    data = get_livedata()
    result = ""
    
    silver_usd = data.get('silver_usd', '0')
    usd_toman = data.get('usd_toman', '0')
    
    if silver_usd:
        result += f"⚪ **نقره (جهانی):** ${fmt(silver_usd, 'USD/اونس')}\n"
        
        # Calculate Iran price: (USD/oz × Toman/USD) ÷ 31.1035 grams/oz
        try:
            silver_usd_float = float(silver_usd)
            usd_toman_float = float(usd_toman)
            toman_per_gram = (silver_usd_float * usd_toman_float) / 31.1035
            result += f"⚪ **نقره (ایران):** {fmt(toman_per_gram, 'تومان/گرم', 0)}"
        except:
            pass
    
    if not result:
        try:
            r = requests.get('https://api.gold-api.com/price/XAG', timeout=10)
            if r.status_code == 200:
                price = r.json().get('price', 0)
                result = f"⚪ **نقره (جهانی):** ${fmt(price, 'USD/اونس')}"
        except:
            pass
    
    return result if result else "⚪ **نقره:** خطا در دریافت اطلاعات"


def get_silver_price():
    return get_cached_or_fetch('silver', fetch_silver_price)


# ============================================
# 4. COPPER
# ============================================
def fetch_copper_price():
    data = get_livedata()
    if data.get('copper_usd'):
        price_per_ton = float(data['copper_usd']) * 2204.62  # lb -> ton
        return f"🔶 **مس:** ${fmt(price_per_ton, 'USD/ton')}"
    return "🔶 **مس:** در حال بروزرسانی..."


def get_copper_price():
    return get_cached_or_fetch('copper', fetch_copper_price)


# ============================================
# 5. NICKEL
# ============================================
def fetch_nickel_price():
    data = get_livedata()
    if data.get('nickel_usd'):
        return f"🔘 **نیکل:** ${fmt(data['nickel_usd'], 'USD/ton')}"
    return "🔘 **نیکل:** در حال بروزرسانی..."


def get_nickel_price():
    return get_cached_or_fetch('nickel', fetch_nickel_price)


# ============================================
# 6. ZINC
# ============================================
def fetch_zinc_price():
    data = get_livedata()
    if data.get('zinc_usd'):
        return f"⚫ **روی:** ${fmt(data['zinc_usd'], 'USD/ton')}"
    return "⚫ **روی:** در حال بروزرسانی..."


def get_zinc_price():
    return get_cached_or_fetch('zinc', fetch_zinc_price)


# ============================================
# 7. ALUMINUM
# ============================================
def fetch_aluminum_price():
    data = get_livedata()
    if data.get('aluminum_usd'):
        return f"⚪ **آلومینیوم:** ${fmt(data['aluminum_usd'], 'USD/ton')}"
    return "⚪ **آلومینیوم:** در حال بروزرسانی..."


def get_aluminum_price():
    return get_cached_or_fetch('aluminum', fetch_aluminum_price)


# ============================================
# 8. LEAD
# ============================================
def fetch_lead_price():
    data = get_livedata()
    if data.get('lead_usd'):
        return f"🔩 **سرب:** ${fmt(data['lead_usd'], 'USD/ton')}"
    return "🔩 **سرب:** در حال بروزرسانی..."


def get_lead_price():
    return get_cached_or_fetch('lead', fetch_lead_price)


# ============================================
# 9. TIN
# ============================================
def fetch_tin_price():
    data = get_livedata()
    if data.get('tin_usd'):
        return f"🪙 **قلع:** ${fmt(data['tin_usd'], 'USD/ton')}"
    return "🪙 **قلع:** در حال بروزرسانی..."


def get_tin_price():
    return get_cached_or_fetch('tin', fetch_tin_price)


# ============================================
# 10. IRON ORE - from TradingEconomics
# ============================================
def fetch_iron_ore_price():
    try:
        r = requests.get('https://tradingeconomics.com/commodity/iron-ore', headers=HEADERS, timeout=10)
        if r.status_code == 200:
            match = re.search(r'Iron Ore.*?(\d{2,3}\.\d{1,2})', r.text)
            if match:
                return f"🟤 **سنگ آهن (CFR چین):** ${match.group(1)} USD/ton"
    except:
        pass
    return "🟤 **سنگ آهن:** در حال بروزرسانی..."


def get_iron_ore_price():
    return get_cached_or_fetch('iron', fetch_iron_ore_price)


# ============================================
# IME PRICES - Daily Proxy Fetch at 1:00 PM Tehran
# ============================================

# IME cache (persists until next successful fetch)
ime_cache = {'prices': {}, 'last_update': None, 'last_attempt': None, 'last_success_date': None, 'proxy_update_date': None}

# Manual IME prices - persisted to file
IME_MANUAL_FILE = 'ime_manual_prices.json'

def load_manual_prices():
    """Load manual prices from file"""
    try:
        import json
        with open(IME_MANUAL_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def save_manual_prices(prices):
    """Save manual prices to file"""
    try:
        import json
        with open(IME_MANUAL_FILE, 'w', encoding='utf-8') as f:
            json.dump(prices, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"Failed to save manual prices: {e}")

# Load manual prices on startup
ime_manual_prices = load_manual_prices()

# Price field name in IME JSON
PRICE_FIELD = 'قیمت پایانی میانگین   موزون'
SYMBOL_FIELD = 'نماد'
NAME_FIELD = 'نام کالا'
UNIT_FIELD = 'واحد'


def fetch_ime_via_api():
    """Fetch IME data from BrsApi.ir REST API (primary method, no proxy needed)
    
    Uses IME_API_KEY from config (set via environment variable).
    This is the recommended method — works without Iranian proxies.
    
    Returns:
        list of product dicts with keys matching parse_ime_data() expectations
        or None on failure
    """
    api_key = getattr(config, 'IME_API_KEY', '') or os.environ.get('IME_API_KEY', '')
    if not api_key:
        logger.info("IME_API_KEY not set, skipping API fetch")
        return None

    # Try today and yesterday in both Gregorian and Jalali formats
    # (BrsApi is an Iranian API — it may expect Jalali dates like 1405/05/27)
    now = datetime.now()
    yesterday = now - timedelta(days=1)
    today_greg = now.strftime('%Y-%m-%d')
    yest_greg = yesterday.strftime('%Y-%m-%d')
    jy, jm, jd = gregorian_to_jalali(now.year, now.month, now.day)
    today_jalali = f"{jy}/{jm:02d}/{jd:02d}"
    jy2, jm2, jd2 = gregorian_to_jalali(yesterday.year, yesterday.month, yesterday.day)
    yest_jalali = f"{jy2}/{jm2:02d}/{jd2:02d}"

    for attempt_date in [today_greg, today_jalali, yest_greg, yest_jalali]:
        url = f"https://Api.BrsApi.ir/IME/Physical.php?key={api_key}&date_start={attempt_date}&date_end={attempt_date}"
        logger.info(f"Fetching IME data via API: {attempt_date}")
        
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            if r.status_code != 200:
                logger.warning(f"BrsApi returned HTTP {r.status_code} for {attempt_date}")
                continue
            
            try:
                data = r.json()
            except Exception as e:
                logger.warning(f"BrsApi response not JSON for {attempt_date}: {e}")
                continue
            
            # Handle both list and dict responses
            items = []
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                # Try common container keys
                for key in ['data', 'items', 'results', 'records', 'list', 'products', 'physical']:
                    if key in data and isinstance(data[key], list):
                        items = data[key]
                        break
                if not items:
                    # Try any key that holds a list
                    for v in data.values():
                        if isinstance(v, list) and len(v) > 0:
                            items = v
                            break
            
            if not items:
                logger.warning(f"No product list found in BrsApi response for {attempt_date}")
                continue
            
            logger.info(f"BrsApi returned {len(items)} products for {attempt_date}")
            
            # Normalize API fields to match parse_ime_data() expected format
            normalized = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                norm = {}
                # Map BrsApi field names (various possible formats) to Persian headers
                # Symbol
                norm['نماد'] = (
                    item.get('Symbol') or item.get('symbol') or 
                    item.get('ProductSymbol') or item.get('product_symbol') or
                    item.get('نماد') or item.get('نام') or item.get('name') or ''
                )
                # Price (in Rial)
                price_raw = (
                    item.get('Price') or item.get('price') or 
                    item.get('FinalPrice') or item.get('final_price') or
                    item.get('قیمت پایانی میانگین   موزون') or 
                    item.get('قیمت') or item.get('price') or '0'
                )
                norm['قیمت پایانی میانگین   موزون'] = str(price_raw).replace(',', '')
                # Unit
                norm['واحد'] = (
                    item.get('Unit') or item.get('unit') or
                    item.get('واحد') or 'تن'
                )
                # Date
                norm['تاریخ معامله'] = (
                    item.get('Date') or item.get('date') or
                    item.get('TradeDate') or item.get('trade_date') or
                    item.get('تاریخ معامله') or attempt_date
                )
                # Name (optional, used for display)
                norm['نام کالا'] = (
                    item.get('Name') or item.get('name') or
                    item.get('ProductName') or item.get('product_name') or
                    item.get('نام کالا') or ''
                )
                
                if norm['نماد']:
                    normalized.append(norm)
            
            if normalized:
                logger.info(f"Normalized {len(normalized)} IME products from API data")
                return normalized
            
        except requests.exceptions.Timeout:
            logger.warning(f"BrsApi timeout for {attempt_date}")
            continue
        except Exception as e:
            logger.error(f"BrsApi fetch failed for {attempt_date}: {e}")
            continue
    
    logger.warning("All BrsApi attempts failed")
    return None


def fetch_ime_via_proxy():
    """Try to fetch IME data via SOCKS5/HTTP proxies and export as JSON"""
    import time
    
    global IME_PROXIES
    
    # Check and update proxy list hourly from proxy source
    check_and_update_proxies_hourly()
    
    # Reload active proxies dynamically
    current_proxies = load_proxies()
    if current_proxies:
        IME_PROXIES = current_proxies
    
    proxy_list = list(IME_PROXIES)
    random.shuffle(proxy_list)
    
    for proxy_url in proxy_list[:6]:
        try:
            proxy_dict = {'http': proxy_url, 'https': proxy_url}
            headers_proxy = {
                "User-Agent": "Mozilla/5.0 (Windows NT 6.1; Win64; x64) AppleWebKit/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            }
            
            # Step 1: Get the page
            r = requests.get('https://www.ime.co.ir/arze.html', 
                           proxies=proxy_dict, headers=headers_proxy, timeout=12, verify=False)
            
            if r.status_code != 200 or len(r.content) < 5000:
                continue
            
            soup = BeautifulSoup(r.content, 'html.parser')
            
            # Extract form fields
            viewstate = soup.find('input', {'id': '__VIEWSTATE'})
            if not viewstate:
                continue
            
            viewstate_gen = soup.find('input', {'id': '__VIEWSTATEGENERATOR'})
            event_validation = soup.find('input', {'id': '__EVENTVALIDATION'})
            
            # Get the default dates from the form (server sets latest dates)
            from_date_input = soup.find('input', {'id': 'ctl05_ReportsHeaderControl_FromDate'})
            to_date_input = soup.find('input', {'id': 'ctl05_ReportsHeaderControl_ToDate'})
            
            from_date = from_date_input.get('value', '') if from_date_input else ''
            to_date = to_date_input.get('value', '') if to_date_input else ''
            
            # Step 2: Submit form to load data
            time.sleep(1)
            
            form_data = {
                '__VIEWSTATE': viewstate.get('value', ''),
                '__VIEWSTATEGENERATOR': viewstate_gen.get('value', '') if viewstate_gen else '',
                '__EVENTVALIDATION': event_validation.get('value', '') if event_validation else '',
                'ctl05$ReportsHeaderControl$FromDate': from_date,
                'ctl05$ReportsHeaderControl$ToDate': to_date,
                'ctl05$ReportsHeaderControl$FillGrid': 'نمایش',
                'mainCat': '',
                'Cats': '',
                'SubCat': '',
                'Producers': '',
                'PageSizeDD': '200',
            }
            
            r2 = requests.post('https://www.ime.co.ir/arze.html',
                             data=form_data, proxies=proxy_dict, headers=headers_proxy,
                             timeout=15, verify=False)
            
            if r2.status_code == 200 and len(r2.content) > 10000:
                # Parse the HTML table and extract data
                return parse_ime_html_to_json(r2.text)
                
        except Exception as e:
            logger.debug(f"Proxy attempt with {proxy_url} failed: {e}")
            continue
    
    return None


def parse_ime_html_to_json(html_text):
    """Parse IME HTML table and extract product data"""
    soup = BeautifulSoup(html_text, 'html.parser')
    
    # Find the main data table
    tables = soup.find_all('table')
    products = []
    
    for table in tables:
        rows = table.find_all('tr')
        if len(rows) < 5:
            continue
        
        # Get headers from first row
        header_row = rows[0]
        headers = [th.get_text(strip=True) for th in header_row.find_all(['th', 'td'])]
        
        # Check if this is the data table (has symbol column)
        if 'نماد' not in headers and 'نام کالا' not in headers:
            continue
        
        # Parse data rows
        for row in rows[1:]:
            cells = row.find_all('td')
            if len(cells) >= 6:
                row_data = {}
                for i, cell in enumerate(cells):
                    if i < len(headers):
                        row_data[headers[i]] = cell.get_text(strip=True)
                
                if row_data.get(SYMBOL_FIELD):
                    products.append(row_data)
    
    return products if products else None


def parse_ime_data(items):
    """Parse IME items and extract prices for tracked symbols"""
    if not items:
        return {}
    
    prices = {}
    
    for item in items:
        symbol = item.get(SYMBOL_FIELD, '')
        
        if symbol in config.IME_PRODUCTS:
            price_str = item.get(PRICE_FIELD, '0')
            
            try:
                # Price is in Rial, convert to Toman
                price_rial = int(float(str(price_str).replace(',', '')))
                price_toman = price_rial // 10
                
                if price_toman > 0:
                    product = config.IME_PRODUCTS[symbol]
                    prices[symbol] = {
                        'price_toman': price_toman,
                        'price_rial': price_rial,
                        'name_fa': product['name_fa'],
                        'name_en': product['name_en'],
                        'supplier': product['supplier'],
                        'category': product['category'],
                        'unit': item.get(UNIT_FIELD, 'تن'),
                        'date': item.get('تاریخ معامله', ''),
                    }
            except:
                pass
    
    return prices


def update_ime_cache():
    """Update IME cache by fetching data via BrsApi.ir API (primary) or proxy scraping (fallback)
    
    Logic:
    - Try BrsApi.ir REST API first (no proxy needed, uses IME_API_KEY)
    - If API fails, try ime.co.ir via SOCKS5 proxies (fallback)
    - Check if any of our 5 tracked symbols are in the export
    - For symbols found: update price in cache AND manual JSON
    - For symbols NOT found: keep using manual JSON price
    """
    logger.info("Attempting IME data fetch via BrsApi.ir API...")
    
    # PRIMARY: Try API (no proxy needed)
    items = fetch_ime_via_api()
    
    # FALLBACK: If API fails, try proxy scraping
    if not items:
        logger.info("API fetch returned no data, trying proxy-based scraping...")
        items = fetch_ime_via_proxy()
        if items:
            logger.info("Proxy-based scraping succeeded")
        else:
            logger.warning("Both API and proxy IME fetch failed, using cached data")
            return False
    else:
        logger.info("API fetch succeeded")
    
    # Parse found items
    found_prices = parse_ime_data(items)
    
    if found_prices:
        logger.info(f"Found {len(found_prices)} of our symbols in today's export")
        
        # Update cache with found prices
        ime_cache['prices'].update(found_prices)
        ime_cache['last_update'] = datetime.now(TEHRAN_TZ)
        
        # Update manual JSON with found prices (keep others)
        for symbol, data in found_prices.items():
            ime_manual_prices[symbol] = data
        save_manual_prices(ime_manual_prices)
        
        # Add any manual prices that weren't in today's export
        for symbol, data in ime_manual_prices.items():
            if symbol not in ime_cache['prices']:
                ime_cache['prices'][symbol] = data
        
        logger.info(f"IME cache updated: {len(found_prices)} new, {len(ime_manual_prices)} total")
        return True
    else:
        logger.info("No tracked symbols in today's export, keeping cached prices")
        # Keep existing cache
        return False


def should_update_ime():
    """Check if we should attempt IME update (hourly)"""
    now = datetime.now(TEHRAN_TZ)
    
    # If we have no last attempt, try now
    if not ime_cache['last_attempt']:
        return True
    
    # Try every hour (3600 seconds)
    time_since_last = (now - ime_cache['last_attempt']).total_seconds()
    if time_since_last < 3600:  # Less than 1 hour
        return False
    
    # Only try during market hours (8 AM to 5 PM Tehran time)
    # This saves proxy resources when market is closed
    if 8 <= now.hour <= 17:
        return True
    
    # Outside market hours, try only once every 4 hours
    if time_since_last < 14400:  # Less than 4 hours
        return False
    
    return True


def fetch_ime_prices():
    """Fetch IME prices - try proxy if it's update time, otherwise use cache"""
    now = datetime.now(TEHRAN_TZ)
    
    # Check if we should try to update
    if should_update_ime():
        ime_cache['last_attempt'] = now
        update_ime_cache()
    
    # Use fresh cache if available
    prices = ime_cache.get('prices', {})
    
    # Fallback to manual prices if no fresh data
    if not prices and ime_manual_prices:
        prices = ime_manual_prices
    
    # Build result
    if prices:
        result = "📊 **بورس کالای ایران (IME):**\n\n"
        
        iron_products = []
        steel_products = []
        
        for symbol, data in prices.items():
            price_str = f"{data['price_toman']:,} تومان/تن"
            supplier = data.get('supplier', '')
            line = f"🔹 **{data['name_fa']}** ({supplier})\n   {price_str}"
            
            if data.get('category') == 'iron':
                iron_products.append(line)
            else:
                steel_products.append(line)
        
        if iron_products:
            result += "**🔸 محصولات آهنی:**\n"
            result += "\n".join(iron_products) + "\n\n"
        
        if steel_products:
            result += "**🔹 محصولات فولادی:**\n"
            result += "\n".join(steel_products) + "\n"
        
        # Show data date in Jalali format
        data_date = None
        for d in prices.values():
            if d.get('date'):
                data_date = d['date']
                break
        
        if data_date:
            # Convert to Jalali display format
            data_date = get_jalali_date_from_str(data_date)
            result += f"\n📅 تاریخ: {data_date}"
        
        if ime_cache.get('last_update'):
            update_time = ime_cache['last_update'].strftime('%H:%M')
            result += f" | ⏰ {update_time}"
        
        return result
    
    # No cached data
    return """📊 **بورس کالای ایران (IME):**

⏳ داده‌ای موجود نیست
🔄 در حال تلاش برای دریافت...

💡 ربات هر ساعت تلاش می‌کند
   قیمت‌ها پس از اولین موفقیت ذخیره می‌شوند"""


def set_manual_ime_price(symbol, price_toman):
    """Admin function: Manually set IME price (invisible to users)
    
    Args:
        symbol: Product symbol (e.g., 'GHZ-OAIOC-00')
        price_toman: Price in Toman per ton
    
    Returns:
        bool: True if successful
    """
    if symbol in config.IME_PRODUCTS:
        product = config.IME_PRODUCTS[symbol]
        ime_manual_prices[symbol] = {
            'price_toman': price_toman,
            'price_rial': price_toman * 10,
            'name_fa': product['name_fa'],
            'name_en': product['name_en'],
            'supplier': product['supplier'],
            'category': product['category'],
            'unit': 'تن',
            'date': datetime.now(TEHRAN_TZ).strftime('%Y/%m/%d'),
            'source': 'manual'
        }
        # Save to file for persistence
        save_manual_prices(ime_manual_prices)
        # Also update cache so it shows immediately
        ime_cache['prices'] = dict(ime_manual_prices)
        ime_cache['last_update'] = datetime.now(TEHRAN_TZ)
        return True
    return False


def set_multiple_manual_ime_prices(prices_dict):
    """Admin function: Set multiple IME prices at once
    
    Args:
        prices_dict: {symbol: price_toman, ...}
    
    Returns:
        int: Number of prices set successfully
    """
    success_count = 0
    for symbol, price_toman in prices_dict.items():
        if set_manual_ime_price(symbol, price_toman):
            success_count += 1
    return success_count


def clear_manual_prices():
    """Admin function: Clear all manual prices"""
    global ime_manual_prices
    ime_manual_prices = {}
    save_manual_prices({})
    logger.info("Manual IME prices cleared")


def start_ime_scheduler(interval_minutes=15):
    """Start a background daemon thread that periodically fetches IME prices.
    
    The bot/dashboard previously only fetched IME data when a user pressed a
    button — if nobody interacted, prices never updated. This scheduler makes
    the IME fetch truly automatic: it runs every `interval_minutes` (default 15)
    and fetches whenever `should_update_ime()` allows (hourly during Tehran
    market hours).
    
    Returns:
        threading.Thread: the started daemon thread (or None if already running)
    """
    import threading
    global _ime_scheduler_thread
    if globals().get('_ime_scheduler_thread') and _ime_scheduler_thread.is_alive():
        return _ime_scheduler_thread

    def _run():
        logger.info("🔄 IME background scheduler started (every %s min)", interval_minutes)
        while True:
            try:
                if should_update_ime():
                    ime_cache['last_attempt'] = datetime.now(TEHRAN_TZ)
                    ok = update_ime_cache()
                    if ok:
                        logger.info("IME background fetch succeeded")
            except Exception as e:
                logger.error(f"IME background fetch error: {e}")
            threading.Event().wait(interval_minutes * 60)

    _ime_scheduler_thread = threading.Thread(target=_run, daemon=True, name='ime-scheduler')
    _ime_scheduler_thread.start()
    return _ime_scheduler_thread


def get_ime_prices():
    return get_cached_or_fetch('ime', fetch_ime_prices)


# ============================================
# ALL PRICES
# ============================================
def get_all_prices():
    timestamp = get_tehran_time()
    return f"""
📊 **گزارش کامل قیمت‌ها**
🕐 {timestamp}

━━━━━━━━━━━━━━━━━━━━
**💱 نرخ ارز:**
{get_usd_price()}

━━━━━━━━━━━━━━━━━━━━
**✨ فلزات گرانبها:**
{get_gold_price()}

{get_silver_price()}

━━━━━━━━━━━━━━━━━━━━
**🏭 فلزات صنعتی (USD/ton):**
{get_copper_price()}
{get_nickel_price()}
{get_zinc_price()}
{get_aluminum_price()}
{get_lead_price()}
{get_tin_price()}
{get_iron_ore_price()}

━━━━━━━━━━━━━━━━━━━━
{get_ime_prices()}

━━━━━━━━━━━━━━━━━━━━
🔄 /all برای بروزرسانی
"""
