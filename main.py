import network
import ntptime
import time
import requests
from machine import Pin, SPI, freq
import st7789py as st7789
import NotoSans_80 as font_time    # 80pt – time digits
import NotoSans_20 as font_ampm    # 20pt – tiny AM/PM indicator
import NotoSans_24 as font_date    # 24pt – date / weather line
from secrets import WIFI_SSID, WIFI_PASS

# ── Pin mapping: Waveshare ESP32-S3-Zero + 1.69" LCD piggybacked ─────────────
PIN_SCK = 1; PIN_MOSI = 2; PIN_RST = 3; PIN_DC = 4; PIN_CS = 5; PIN_BL = 6

SYNC_INTERVAL_MS    = 10 * 60 * 1000   # 10 minutes – NTP + weather together
WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=40.7484&longitude=-73.9967"
    "&current=temperature_2m,weather_code"
    "&temperature_unit=fahrenheit"
)

# ── Display ───────────────────────────────────────────────────────────────────
_ROTATIONS_240x280 = (
    (0x00, 240, 280,  0, 20, False),
    (0x60, 280, 240, 20,  0, False),
    (0xC0, 240, 280,  0, 20, False),
    (0xA0, 280, 240, 20,  0, False),   # ← rotation=3, USB at top
)
W, H = 280, 240

# ── Colors ────────────────────────────────────────────────────────────────────
GRAY     = st7789.color565(150, 150, 150)
DIM_GRAY = st7789.color565(100, 100, 100)

MONTHS = ("January","February","March","April","May","June",
          "July","August","September","October","November","December")

# ── Weather icon bitmaps (18×18 px, 3 bytes/row, left-justified) ──────────────
# Rasterised from Font Awesome 6 Free solid icons at 18×18 via rsvg-convert.
_ICON = {
    'sun':    bytes.fromhex('0618000738000ffc000ffc003fff00fc0fc0f9e7c07bf7803bf7003bf7007bf780f9e7c0fc0fc03fff000ffc000ffc00073800061800'),
    'pcloud': bytes.fromhex('1980001f80001f80003fc000f9f000f6e0006fe0006f00006e7000f6fe00fcff003dff001bff801fffc017ffc007ffc003ffc003ff80'),
    'cloud':  bytes.fromhex('0000000780000fc0001ffc001ffe001ffe001ffe003ffe007fff00ffff80ffffc0ffffc0ffffc0ffffc0ffffc07fff803fff00000000'),
    'rain':   bytes.fromhex('0f00001fb8003ffc003ffe003fff007fff80ffffc0ffffc0ffffc0ffffc07fff8000000000000010c20038c70039e70039e70038c700'),
    'snow':   bytes.fromhex('00c00003f00007f8001bf600f9e7c0f8c7c07fff80ffffc007f80007f800ffffc07fff80f8c7c0f9e7c01bf60007f80003f00000c000'),
    'storm':  bytes.fromhex('0f00001fb8003ffc003ffe003fff007fff80ffffc0ffcfc0ffb7c0fe6fc07cef8003c00007f80007f80001f00001c000038000030000'),
    'fog':    bytes.fromhex('1ef0003ff8007ffe007fff007fff807fff807fff807fff803fff801fff0000f8000000000000003dffc03dffc0000000ffef00ffef00'),
}
_ICON_W = _ICON_H = 18

def _wmo_icon(code):
    """Map WMO weather code to icon key."""
    if code == 0:               return 'sun'
    if code in (1, 2):          return 'pcloud'
    if code == 3:               return 'cloud'
    if code in (45, 48):        return 'fog'
    if code in (51,53,55,61,63,65,66,67,80,81,82):  return 'rain'
    if code in (71,73,75,77,85,86):                  return 'snow'
    if code in (95,96,99):      return 'storm'
    return 'cloud'


# ── Framebuffer renderer ──────────────────────────────────────────────────────

def _text_width(font, text):
    return sum(font.WIDTHS[font.MAP.index(c)] for c in text if c in font.MAP)

def _render(buf, font, text, x, y, color):
    hi = color >> 8;  lo = color & 0xFF
    bitmaps = font.BITMAPS;  offsets = font.OFFSETS
    widths  = font.WIDTHS;   ow = font.OFFSET_WIDTH;  fh = font.HEIGHT
    for ch in text:
        try:  ci = font.MAP.index(ch)
        except ValueError:  continue
        oi = ci * ow
        bs = offsets[oi]
        if ow > 1: bs = (bs << 8) | offsets[oi+1]
        if ow > 2: bs = (bs << 8) | offsets[oi+2]
        cw = widths[ci]
        for row in range(fh):
            p = ((y + row) * W + x) * 2
            for col in range(cw):
                if bitmaps[bs >> 3] & (0x80 >> (bs & 7)):
                    buf[p] = hi;  buf[p+1] = lo
                p += 2;  bs += 1
        x += cw

def _render_icon(buf, key, x, y, color):
    """Blit an 18×18 weather icon into the framebuffer."""
    data = _ICON.get(key, _ICON['cloud'])
    hi = color >> 8;  lo = color & 0xFF
    for row in range(_ICON_H):
        base = row * 3
        bits = (data[base] << 16) | (data[base+1] << 8) | data[base+2]
        bits >>= (24 - _ICON_W)   # right-shift padding back out
        p = ((y + row) * W + x) * 2
        for col in range(_ICON_W):
            if bits & (1 << (_ICON_W - 1 - col)):
                buf[p] = hi;  buf[p+1] = lo
            p += 2


# ── Time / DST ────────────────────────────────────────────────────────────────

def _weekday(year, month, day):
    t = [0,3,2,5,0,3,5,1,4,6,2,4]
    if month < 3: year -= 1
    return ((year + year//4 - year//100 + year//400 + t[month-1] + day) % 7 + 6) % 7

def _pacific_offset(year, month, day, hour):
    if month < 3 or month > 11:  return -8
    if 3 < month < 11:           return -7
    if month == 3:
        sun2 = 1 + (6 - _weekday(year, 3, 1)) % 7 + 7
        return -8 if (day < sun2 or (day == sun2 and hour < 2)) else -7
    sun1 = 1 + (6 - _weekday(year, 11, 1)) % 7
    return -7 if (day < sun1 or (day == sun1 and hour < 2)) else -8

def get_pacific_time():
    utc = time.gmtime()
    return time.gmtime(time.mktime(utc) + _pacific_offset(utc[0],utc[1],utc[2],utc[3]) * 3600)


# ── WiFi / NTP / Weather ──────────────────────────────────────────────────────

def connect_wifi():
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected(): return True
    wlan.connect(WIFI_SSID, WIFI_PASS)
    for _ in range(40):
        if wlan.isconnected(): return True
        time.sleep(0.5)
    return False

def sync_ntp():
    try: ntptime.settime(); return True
    except Exception: return False

def fetch_weather():
    """Return (icon_key, temp_str) or None on failure."""
    try:
        r = requests.get(WEATHER_URL, timeout=10)
        d = r.json()
        r.close()
        code = d['current']['weather_code']
        temp = round(d['current']['temperature_2m'])
        return _wmo_icon(code), "{}°".format(temp)
    except Exception:
        return None

def _wifi_off():
    """Turn off the WiFi radio to save power."""
    network.WLAN(network.STA_IF).active(False)

def sync_all():
    """Connect WiFi, sync NTP + fetch weather, then disconnect. Returns weather tuple or None."""
    connected = connect_wifi()
    weather = None
    if connected:
        sync_ntp()
        weather = fetch_weather()
    _wifi_off()
    return weather


# ── Display setup ─────────────────────────────────────────────────────────────

def setup_display():
    spi = SPI(1, baudrate=40_000_000, sck=Pin(PIN_SCK), mosi=Pin(PIN_MOSI))
    tft = st7789.ST7789(
        spi, 240, 280,
        reset=Pin(PIN_RST, Pin.OUT),
        cs=Pin(PIN_CS, Pin.OUT),
        dc=Pin(PIN_DC, Pin.OUT),
        backlight=Pin(PIN_BL, Pin.OUT),
        rotation=3,
        custom_rotations=_ROTATIONS_240x280,
    )
    tft.fill(st7789.BLACK)
    return tft


# ── Clock + weather face ──────────────────────────────────────────────────────

def draw_face(tft, prev_minute, weather):
    et      = get_pacific_time()
    minute  = et[4]
    second  = et[5]
    if minute == prev_minute:
        return prev_minute, second

    year, month, day, hour = et[0], et[1], et[2], et[3]
    h12      = hour % 12 or 12
    ampm     = "AM" if hour < 12 else "PM"
    time_str = "{:d}:{:02d}".format(h12, minute)
    date_str = "{} {}, {}".format(MONTHS[month-1], day, year)

    # ── Vertical layout ───────────────────────────────────────────────────────
    #   weather row  – top, centered
    #   time + ampm  – vertically centered on full display height
    #   date row     – bottom, centered

    weather_row_h = max(_ICON_H, font_date.HEIGHT)   # 24px
    weather_y     = 8
    date_y        = H - font_date.HEIGHT - 12         # 204

    # Center time on the full display height (not in sub-region)
    time_y  = (H - font_time.HEIGHT) // 2             # 80
    ampm_y  = time_y + (font_time.HEIGHT - font_ampm.HEIGHT) // 2

    # ── Horizontal layout ─────────────────────────────────────────────────────
    tw    = _text_width(font_time, time_str)
    aw    = _text_width(font_ampm, ampm)
    tx    = (W - (tw + 6 + aw)) // 2
    ax    = tx + tw + 6

    dx    = (W - _text_width(font_date, date_str)) // 2

    # Weather: icon + space + temp, centered as a group
    if weather:
        icon_key, temp_str = weather
        ww = _ICON_W + 6 + _text_width(font_date, temp_str)
        wx = (W - ww) // 2
        icon_y = weather_y + (weather_row_h - _ICON_H) // 2
        temp_x = wx + _ICON_W + 6
        temp_y = weather_y + (weather_row_h - font_date.HEIGHT) // 2

    # ── Render everything into framebuffer, blit once ─────────────────────────
    fb = bytearray(W * H * 2)
    _render(fb, font_time, time_str, tx,    time_y, GRAY)
    _render(fb, font_ampm, ampm,     ax,    ampm_y, DIM_GRAY)
    _render(fb, font_date, date_str, dx,    date_y, DIM_GRAY)
    if weather:
        _render_icon(fb, icon_key,       wx,     icon_y, DIM_GRAY)
        _render(fb, font_date, temp_str, temp_x, temp_y, DIM_GRAY)
    tft.blit_buffer(fb, 0, 0, W, H)

    return minute, second


# ── Main loop ─────────────────────────────────────────────────────────────────

def draw_syncing(tft):
    """Show a 'Syncing...' placeholder until NTP time is available."""
    fb = bytearray(W * H * 2)
    msg = "Syncing..."
    mx = (W - _text_width(font_date, msg)) // 2
    my = (H - font_date.HEIGHT) // 2
    _render(fb, font_date, msg, mx, my, GRAY)
    tft.blit_buffer(fb, 0, 0, W, H)


def main():
    freq(80_000_000)          # reduce CPU from 240 MHz to 80 MHz
    tft        = setup_display()
    connected  = connect_wifi()
    ntp_synced = False

    if connected:
        ntp_synced = sync_ntp()

    # MicroPython's default RTC is 2000-01-01 00:00 UTC, which renders as
    # 1999-12-31 4 PM Pacific.  Keep retrying until we have a real time.
    while not ntp_synced:
        draw_syncing(tft)
        time.sleep(2)
        if not connected:
            connected = connect_wifi()
        if connected:
            ntp_synced = sync_ntp()

    weather   = fetch_weather() if connected else None
    _wifi_off()                    # radio off after initial sync
    last_sync   = time.ticks_ms()
    prev_minute = -1

    while True:
        prev_minute, cur_second = draw_face(tft, prev_minute, weather)

        if time.ticks_diff(time.ticks_ms(), last_sync) >= SYNC_INTERVAL_MS:
            w = sync_all()         # connects, syncs NTP + weather, disconnects
            if w:
                weather = w
                prev_minute = -1   # force redraw with new weather
            last_sync = time.ticks_ms()
            # Re-read seconds after sync to avoid a stale sleep duration.
            cur_second = get_pacific_time()[5]

        # Sleep until just before the next minute tick — avoids per-second
        # wake-ups and doesn't disturb GPIO/display state.
        # Uses the same time snapshot as draw_face so a minute boundary
        # during the blit can't cause a skipped or double-rolled update.
        secs_remaining = 59 - cur_second
        time.sleep(max(1, secs_remaining))


main()
