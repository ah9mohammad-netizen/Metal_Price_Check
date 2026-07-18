# Metal & Commodity Price Dashboard

A beautiful, responsive web dashboard for tracking precious metals, industrial metals, and Iran Mercantile Exchange (IME) prices. Built with Flask and reuses the existing Telegram bot scrapers.

![Dashboard Preview](https://img.shields.io/badge/status-active-success) ![Python](https://img.shields.io/badge/python-3.8+-blue) ![Flask](https://img.shields.io/badge/flask-3.0-green)

## 🌟 Features

- **Live Price Tracking**: Real-time prices for metals and commodities
- **Beautiful UI**: Modern dark theme with gradient backgrounds and smooth animations
- **Responsive Design**: Works perfectly on desktop, tablet, and mobile
- **Auto-Refresh**: Automatically updates every 5 minutes
- **Bilingual Support**: English and Persian (Farsi) labels
- **IME Integration**: Iran Mercantile Exchange prices with supplier information
- **Multi-Source Data**: Aggregates from livedata.ir, gold-api.com, TradingEconomics, and IME

## 📊 Tracked Commodities

### 💱 Currency
- USD to Toman (Iranian Rial)

### ✨ Precious Metals
- Gold (International) - USD/oz
- Gold 18K (Iran) - Toman/gram
- Gold 24K (Iran) - Toman/gram
- Silver (International) - USD/oz
- Silver (Iran) - Toman/gram

### 🏭 Industrial Metals
- Copper - USD/ton
- Nickel - USD/ton
- Zinc - USD/ton
- Aluminum - USD/ton
- Lead - USD/ton
- Tin - USD/ton
- Iron Ore (CFR China) - USD/ton

### 📊 Iran Mercantile Exchange (IME)
- Iron Ore Concentrate (گهر زمین)
- Iron Ore Pellet (گهر زمین)
- Steel Bloom/Billet (فولاد خوزستان)
- Hot Rolled Sheet (فولاد مبارکه)
- Rebar 18 (ذوب آهن اصفهان)

## 🚀 Quick Start

### Prerequisites
- Python 3.8 or higher
- pip (Python package manager)

### Installation

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd Metal_Price_Check
   ```

2. **Create a virtual environment**
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set environment variables** (optional)
   ```bash
   export BOT_TOKEN="your-telegram-bot-token"  # Required for config.py
   export IME_API_KEY="your-brsapi-key"        # Optional, for IME data
   ```

5. **Run the dashboard**
   ```bash
   python dashboard.py
   ```

6. **Open your browser**
   ```
   http://localhost:5000
   ```

## 📖 Usage

### Running the Dashboard

**Basic usage:**
```bash
python dashboard.py
```

**Custom port:**
```bash
PORT=8080 python dashboard.py
```

**Enable debug mode:**
```bash
DEBUG=1 python dashboard.py
```

### API Endpoints

The dashboard provides a JSON API for programmatic access:

**Get all prices:**
```bash
curl http://localhost:5000/api/prices
```

**Example response:**
```json
{
  "timestamp": "2026-07-18 08:30:00",
  "jalali": "1405/04/29",
  "tehran_time": "12:00",
  "currency": {
    "usd_toman": 585000,
    "usd_toman_fmt": "585,000"
  },
  "precious": [
    {
      "id": "gold_intl",
      "name_en": "Gold (International)",
      "name_fa": "طلا (جهانی)",
      "icon": "🥇",
      "price": 2345.67,
      "price_fmt": "2,345.67",
      "unit": "USD/oz"
    }
  ],
  "industrial": [...],
  "ime": {
    "products": [...],
    "data_date": "31/03/1405",
    "last_update": "13:00"
  }
}
```

## 🛠️ Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `BOT_TOKEN` | Telegram bot token (required by config.py) | None |
| `IME_PROXIES` | SOCKS5/HTTP proxy list for IME (e.g., `socks5://ip:port,socks5://user:pass@ip:port` or JSON) | None |
| `IME_API_KEY` | BrsApi.ir API key for IME data | None |
| `CACHE_DURATION` | Cache duration in seconds | 300 (5 min) |
| `PORT` | Dashboard port | 5000 |
| `DEBUG` | Enable Flask debug mode | 0 |
| `LOG_LEVEL` | Logging level (DEBUG, INFO, WARNING, ERROR) | INFO |

### IME Proxy Configuration for US/Cloud Deployments (Railway)

Iran Mercantile Exchange (`ime.co.ir`) blocks direct traffic from US cloud servers (such as Railway's US datacenters). The system includes built-in SOCKS5 proxy rotation to route IME requests through Iranian proxies.

You can configure proxy URLs directly in Railway environment variables:

```bash
# Single or comma-separated list of SOCKS5 or HTTP proxies
IME_PROXIES="socks5://206.123.156.232:7617, socks5://206.123.156.223:4407"
```

If no proxies are set, the system automatically uses built-in proxy rotation and daily proxy scraping from hide.mn, with fallback to `ime_manual_prices.json`.

### IME Manual Prices

IME prices can be manually set in `ime_manual_prices.json`. The dashboard will use these prices when live data is unavailable.

**Example:**
```json
{
  "GHZ-OAIOC-00": {
    "price_toman": 9912000,
    "name_fa": "کنسانتره سنگ آهن",
    "name_en": "Iron Ore Concentrate",
    "supplier": "معدنی و صنعتی گهر زمین",
    "category": "iron",
    "date": "1405/03/31"
  }
}
```

## 📁 Project Structure

```
Metal_Price_Check/
├── dashboard.py              # Flask web server (NEW)
├── templates/
│   └── dashboard.html       # Dashboard UI (NEW)
├── bot.py                   # Telegram bot
├── scrapers.py              # Price scrapers
├── config.py                # Configuration
├── ime_manual_prices.json   # Manual IME prices
├── requirements.txt         # Python dependencies
└── README.md               # This file
```

## 🎨 Dashboard Features

### Visual Design
- **Dark Theme**: Easy on the eyes with gradient backgrounds
- **Card Layout**: Clean, organized price cards
- **Hover Effects**: Interactive cards with smooth animations
- **Color Coding**: Different colors for different categories
- **Responsive Grid**: Adapts to any screen size

### Functionality
- **Auto-Refresh**: Updates every 5 minutes automatically
- **Loading States**: Shows spinner while fetching data
- **Error Handling**: Graceful degradation when data sources fail
- **Timestamps**: Shows both Gregorian and Jalali (Persian) dates
- **Tehran Time**: Displays time in Tehran timezone (UTC+3:30)

## 🔧 Deployment

### Railway (Recommended)

The dashboard is Railway-ready. Add to your `Procfile`:

```procfile
web: python dashboard.py
```

Or run both bot and dashboard:

```procfile
bot: python bot.py
web: python dashboard.py
```

### Docker

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 5000
CMD ["python", "dashboard.py"]
```

### Production WSGI Server

For production, use Gunicorn:

```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 dashboard:app
```

## 📊 Data Sources

| Source | Data | Update Frequency |
|--------|------|------------------|
| livedata.ir | All metals + USD/Toman | Every 5 minutes |
| gold-api.com | Gold, Silver, Copper (fallback) | Every 5 minutes |
| TradingEconomics | Iron Ore | Every 5 minutes |
| ime.co.ir | Iran Mercantile Exchange | Hourly (market hours) |
| ime_manual_prices.json | Manual IME prices | Manual updates |

## 🐛 Troubleshooting

### Dashboard shows 0 prices

**Cause**: Data sources are unreachable from your network.

**Solution**: 
- Check your internet connection
- Some sources (livedata.ir, TGJU) may be geo-blocked
- The dashboard will show manual IME prices if available

### IME prices not showing

**Cause**: No manual prices set and live IME data unavailable.

**Solution**:
- Add manual prices to `ime_manual_prices.json`
- Ensure IME_API_KEY is set for live data
- Check proxy configuration in scrapers.py

### Port already in use

**Solution**:
```bash
PORT=8080 python dashboard.py
```

## 🤝 Contributing

Contributions are welcome! Areas for improvement:

- [ ] Add historical price charts
- [ ] Implement price alerts/notifications
- [ ] Add more commodity types (oil, gas, agricultural)
- [ ] Improve mobile experience
- [ ] Add export functionality (CSV, PDF)
- [ ] Implement WebSocket for real-time updates

## 📝 License

This project is for educational purposes. Please respect the terms of service of all data sources.

## 🙏 Acknowledgments

- Data from livedata.ir, gold-api.com, TradingEconomics, and Iran Mercantile Exchange
- Built with Flask and vanilla JavaScript
- Icons from emoji sets

## 📞 Support

For issues or questions:
1. Check the troubleshooting section above
2. Review the logs: `tail -f /tmp/dashboard.log`
3. Test API endpoint: `curl http://localhost:5000/api/prices`

---

**Made with ❤️ for metal and commodity traders**
