"""
Price fetching - ALL from livedata.ir + IME via BrsApi.ir API (primary) or SOCKS5 proxies (fallback)
===================================================================================================
Primary Source: livedata.ir (Iranian site with all metals + USD/Toman)
IME Primary Source: BrsApi.ir REST API (no proxy needed, uses IME_API_KEY env var)
IME Fallback Source: ime.co.ir via SOCKS5 proxies
Fallback: gold-api.com, TradingEconomics
"""

import re
import random
import json
import urllib3
import os

# Disable SSL verification warnings when using SOCKS5 proxies
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

        return date_str
    
    try:
        # Normalize separators (API may return 2026-08-17, HTML may use 2026/08/17)
        parts = re.split(r'[/-]', date_str.strip())
        if len(parts) == 3:
            year = int(parts[0])
            month = int(parts[1])
    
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
        "Accept": "application/json, text/plain, */*"
    }
    
    # Reload proxies dynamically
    active_proxies = load_proxies()
    random.shuffle(active_proxies)
    
    for proxy_url in active_proxies[:4]:  # Try max 4 proxies
        try:
            proxy_dict = {'http': proxy_url, 'https': proxy_url}
            r = requests.get(url, proxies=proxy_dict, headers=headers, 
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
            
            # Step 1: Get the page
            r = requests.get('https://www.ime.co.ir/arze.html', 
                           proxies=proxy_dict, headers=headers_proxy, timeout=12, verify=False)
            
            if r.status_code != 200 or len(r.content) < 5000:
                continue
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
