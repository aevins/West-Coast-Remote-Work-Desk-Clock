# West Coast Remote Work Desk Clock

![Desk clock build](img/build.jpg)

A MicroPython desk clock running on a **Waveshare ESP32-S3-Zero** with a **1.69" ST7789 LCD**. The clock syncs time over WiFi via NTP, automatically handles Pacific Daylight Time, and fetches live weather from the Open-Meteo API — all rendered into a custom framebuffer with bitmap fonts and hand-rasterized weather icons.

---

## Features

- **Large-format time display** — 80 pt NotoSans digits with AM/PM indicator
- **Date line** — full month name, day, and year at the bottom of the screen
- **Live weather** — current temperature and a weather icon (sun, partly cloudy, cloud, rain, snow, storm, fog) fetched from [Open-Meteo](https://open-meteo.com/)
- **NTP time sync** — syncs on boot and every 10 minutes
- **Pacific Time with automatic DST** — correct UTC offset year-round, computed on-device without a timezone library
- **Power-conscious design** — CPU throttled to 80 MHz, WiFi radio shut off between syncs, display updated only once per minute

---

## Hardware

| Component | Details |
|---|---|
| Microcontroller | [Waveshare ESP32-S3-Zero](https://www.waveshare.com/esp32-s3-zero.htm) |
| Display | 1.69" IPS LCD, 240×280, ST7789 driver |
| Connection | SPI (piggybacked directly onto the MCU) |

### Pin Mapping

| Signal | GPIO |
|--------|------|
| SCK    | 1    |
| MOSI   | 2    |
| RST    | 3    |
| DC     | 4    |
| CS     | 5    |
| BL (backlight) | 6 |

---

## Project Structure

```
TE_Desk_Clock/
├── main.py             # Application entry point — all clock logic
├── secrets.py          # WiFi credentials (gitignored — never committed)
├── secrets.py.example  # Template to share with others
├── .gitignore
└── lib/
    ├── st7789py.py     # ST7789 display driver (MicroPython)
    ├── requests.py     # Lightweight HTTP client for MicroPython
    ├── NotoSans_80.py  # 80 pt bitmap font  — time digits
    ├── NotoSans_24.py  # 24 pt bitmap font  — date / weather line
    └── NotoSans_20.py  # 20 pt bitmap font  — AM/PM indicator
```

---

## Configuration

Copy `secrets.py.example` to `secrets.py` and fill in your credentials:

```python
# secrets.py
WIFI_SSID = "your-network-name"
WIFI_PASS = "your-password"
```

`secrets.py` is listed in `.gitignore` and will not be committed to the repository.

The weather coordinates default to **Midtown Manhattan, NY**. To change the location, update the latitude and longitude in `WEATHER_URL`:

```python
WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=40.7484&longitude=-73.9967"   # ← change these
    "&current=temperature_2m,weather_code"
    "&temperature_unit=fahrenheit"
)
```

---

## How It Works

1. **Boot** — Display initializes and shows "Syncing..." while the first NTP sync completes.
2. **NTP + Weather** — WiFi connects, `ntptime.settime()` sets the RTC, and a single GET request fetches current conditions from Open-Meteo. The radio is then turned off.
3. **Clock loop** — `draw_face()` renders the time, date, and weather into a `bytearray` framebuffer and blits it to the display in one SPI transfer. The loop sleeps until just before the next minute tick to minimize CPU wake-ups.
4. **Periodic sync** — Every 10 minutes the WiFi reconnects, NTP and weather are refreshed, and the radio shuts off again.

### Display Layout

```
┌──────────────────────────────┐
│    ☀  72°          ← weather │
│                              │
│      3:47  PM      ← time    │
│                              │
│  March 6, 2026     ← date    │
└──────────────────────────────┘
```

All rendering is done in a software framebuffer (no per-pixel SPI writes) using custom bitmap font renderers and 18×18 weather icons sampled from the OpenWeatherMap night-mode icon set.

---

## Dependencies

All dependencies are bundled in `lib/` — no package manager required.

| Library / Asset | Source |
|-----------------|--------|
| `st7789py.py` | [russhughes/st7789py_mpy](https://github.com/russhughes/st7789py_mpy) |
| `requests.py` | MicroPython standard library |
| `NotoSans_*.py` | Pre-converted bitmap fonts |
| Weather icons | [OpenWeatherMap](https://openweathermap.org/) night-mode PNG set, downsampled to 18×18 RGB565 |
| WMO code → icon mapping | [@stellasphere](https://gist.github.com/stellasphere/9490c195ed2b53c707087c8c2db4ec0c) — *WMO weather interpretation code descriptions & images* |

---

## Flashing to the Device

Use [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html) or [Thonny](https://thonny.org/) to copy the files onto the ESP32-S3-Zero running MicroPython:

```bash
# Copy everything with mpremote
mpremote connect /dev/tty.usbmodem* cp main.py :main.py
mpremote connect /dev/tty.usbmodem* cp lib/st7789py.py :lib/st7789py.py
mpremote connect /dev/tty.usbmodem* cp lib/requests.py :lib/requests.py
mpremote connect /dev/tty.usbmodem* cp lib/NotoSans_80.py :lib/NotoSans_80.py
mpremote connect /dev/tty.usbmodem* cp lib/NotoSans_24.py :lib/NotoSans_24.py
mpremote connect /dev/tty.usbmodem* cp lib/NotoSans_20.py :lib/NotoSans_20.py
```

`main.py` runs automatically on boot.

---

## Next Steps

### Battery Power

Add a [Adafruit bq25185 USB / DC / Solar Charger with 5V Boost Board](https://www.adafruit.com/product/6106) to run the clock from a LiPo battery with USB or solar charging.

![Adafruit bq25185 USB / DC / Solar Charger with 5V Boost Board](https://cdn-shop.adafruit.com/970x728/6106-00.jpg)

### Potential Improvements

- [ ] Configurable timezone (beyond Pacific Time)
- [ ] Add day-of-week to display
- [ ] Support for additional weather data (humidity, UV index)
- [ ] On-device WiFi config portal (no hardcoded credentials)
