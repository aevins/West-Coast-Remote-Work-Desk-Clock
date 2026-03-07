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
    "?latitude=40.748382&longitude=-73.980412"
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

# ── Weather icon bitmaps (18×18 px, 36 bytes/row, big-endian RGB565) ──────────
# Source images: OpenWeatherMap night-mode PNG icons (01n/02n/03n/09n/10n/11n/13n/50n).
# WMO code → icon mapping adapted from the Stellasphere gist:
#   https://gist.github.com/stellasphere/9490c195ed2b53c707087c8c2db4ec0c
# Images were alpha-composited on black and downsampled to 18×18 with LANCZOS
# anti-aliasing using Pillow (see gen_icons.py, not included in device image).
_ICON = {
    'clear':   bytes.fromhex('00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000020108210a20021000000000000000000000000000000000000000000000000000018e342084a494a49422929450000000000000000000000000000000000000000000018e34a6a4a49422942294a494a6a2965000000000000000000000000000000000000002042084a4942294a494a494a4942294a4908610000000000000000000000000000000010824a4942294a494a494a494a4942294a6921040000000000000000000000000000000010a24a6942294a494a494a494a4942294a69210400000000000000000000000000000000084142294a494a494a494a494a4942294a6910a20000000000000000000000000000000000002945528a42294229422942294a6a31a70000000000000000000000000000000000000000000029654a494a694a694a6931a7002000000000000000000000000000000000000000000000000008622104210410a20000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'pcloud':  bytes.fromhex('0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000210431a73186108200000000000000000000000000000000000000005acbbdf79cd342084a494a694a694a4910a20000000000000000000000000020000039e7ffffffffffffc6384208422942284a6939c7000000000000000000000000000000208430ffffef5df79def7de71cce594a49422942080000000000000000000000002965d69aef7df79ef79ef79ef79ef7beffff8430422831a6000000000000000000000000ad54ffffef7df79ef79ef79ef79def7def7dffdfb5b608410000000000000000000000009cf3fffff7beffdeffdeffdeffdeffdef7befffff79e108200000000000000000000000018e3bdd7defbdedbdedbdedbdedbdedbdedbe71c7bef0000000000000000000000000000000000000841084108410841084108410841084100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'cloud':   bytes.fromhex('000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000018e331860000000000200000000000000000000000000000000000000000002000005acbf79dffdfb59600200000000000000000000000000000000000000000000000000000dedbffffef7dffff84105aeb108200200000000000000000000000000000000021048c51ef5df79ef79eef7df7beffff8410000000000000000000000000000000001082d6bafffff79ef79ef79ef79eef7df79edefb73ae002000000000000000000000000031a6ffffef5def7def7def7def7def7def7df79dffff52aa0000002000000000000000000841c618ffffffffffffffffffffffffffffffffffff4208000000000000000000000000000008615aeb630c630c630c630c630c630c632c39e70000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000020002000200020002000200020002000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'fog':     bytes.fromhex('00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000020002000200000000000000000000000000000000000000000000000000000000000202104210421040020000000000000000000000000000000000000000000000841210418e318e318c318e310a20000000000000000000000000000000000000000000000000000002018e318e318e318e318e4210418c30000000000000000000000000000000018c318e318c3210418e418e42104084100000020000000000000000000000000000000000020108221242104210421042104210410a200000000000000000000000000000000000000000000108221242104210421241082084100000000000000000000000000000000000000000000000008410841084108410000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'drizzle': bytes.fromhex('000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000200000000000000000000000000000000000000000000000000000000000000000000000000000210418c3000000000000000000000000000000000000000000000000000039c79492630c42284a4918e3084100000000000000000000000000000000000000001081ef7dffffffdf73ae528a4a6939e700000000000000000000000000000000000018c39492f7beef7df79df7bee71c4229420839e700000000000000000000000000000020c638ffffef7def7def7def7df79ec6185aeb31a600000000000000000000000000000861e71cffffffffffffffffffffffdfffff84300000000000000000000000000000000000004228b5b69cd3a514b5b6b5b6b5b6ad5421040000000000000000000000000000000000000000000000200020000008410000000000000000000000000000000000000000000000000000084118c318c31082084100000000000000000000000000000000000000000000000000000000000008410861084100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'rain':    bytes.fromhex('000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000018e3210408410000000000000000000000000000000000000000002018e39cd38c5139c742284a6a422908610000000000000000000000000000000000000000ad55ffffffffb5b65aeb4a49526a29650000000000000000000000000000000000206b4de73cf79eef7df79effff843039c73186000000000000000000000000000000007befffffef7def7def7def7df79ee71c8c710861000000000000000000000000002000009492ffffffffffffffffffffffffffffe73c00200000000000000000000000000000000010a294b2a5148c71ad55ad55a534ad7552aa0000000000000000000000000000000000000000000000000000002000000000000000000000000000000000000000000000000000000000002018c310a210a2108200000000000000000000000000000000000000000000000000000000000008410821108200000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'snow':    bytes.fromhex('000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000001082108200000000000000000000000000000000000000000000000000000000084118c339c739e718e3084100000000000000000000000000000000000000000000084139e82945210421042124420808410000000000000000000000000000000000000000086129662965318629662965296610820000000000000000000000000000000000000000108221042124318631862124210410820000000000000000000000000000000000000000084142282966210421042965422908410000000000000000000000000000000000000000000010a218e339c739c718e310a20000000000000000000000000000000000000000000000000000084118c318e308410000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
    'storm':   bytes.fromhex('00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000039c731a7084100000000000000000000000000000000000000000000108294b2bdd77bcf42084a6931a718c300200000000000000000000000000000002000009492ffffffffffff738e4a694229528a2124000000000000000000000000000000003185d699f7beef5df79eef7df79e6b6d31a74a69294500000000000000000000000073aefffff79ef79ef7dff79ef79effffc6185aeb4a494208000000000000000000000000defbf7beef7df75cee99ef7def7def5df7beef7d39c708610000000000000000000000009cd3ffffffffecaff511fffffffffffffffff79d18c3000000000000000000000000000008416b4d942feb69bb8b7bef7bef7bef841039e7000000000000000000000000000000000000000000009a46182000000000000000000000000000000000000000000000000000000000002028a228a100000020002000200020000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'),
}
_ICON_W = _ICON_H = 18

def _wmo_icon(code):
    """Map a WMO weather interpretation code to an _ICON key.

    Distinguishes drizzle/light-showers (09n) from heavier rain (10n) so
    each category gets its own icon.  Uses night-mode icons throughout
    since the display sits against a black background.
    """
    if code in (0, 1):                            return 'clear'    # clear / mainly clear
    if code == 2:                                 return 'pcloud'   # partly cloudy
    if code == 3:                                 return 'cloud'    # overcast
    if code in (45, 48):                          return 'fog'      # fog / rime fog
    if code in (51, 53, 55, 56, 57, 80, 81, 82): return 'drizzle'  # drizzle / light showers
    if code in (61, 63, 65, 66, 67):              return 'rain'     # rain / freezing rain
    if code in (71, 73, 75, 77, 85, 86):          return 'snow'     # snow / snow grains
    if code in (95, 96, 99):                      return 'storm'    # thunderstorm
    return 'cloud'


# ── Framebuffer renderer ──────────────────────────────────────────────────────

def _text_width(font, text):
    """Calculate the pixel width of a string rendered in the given font.

    Parameters:
        font (module): Font module exposing MAP (character list) and WIDTHS (per-char pixel widths).
        text (str):    String to measure.

    Returns:
        int: Total pixel width of the rendered string (unmapped characters contribute 0).
    """
    return sum(font.WIDTHS[font.MAP.index(c)] for c in text if c in font.MAP)

def _render(buf, font, text, x, y, color):
    """Draw a text string directly into a raw RGB565 framebuffer.

    Iterates over each character's bitmap, testing individual bits and writing
    the 2-byte RGB565 color into the correct framebuffer position.  Characters
    not present in font.MAP are silently skipped.

    Parameters:
        buf   (bytearray): W×H×2-byte RGB565 framebuffer to draw into.
        font  (module):    Font module with BITMAPS, OFFSETS, WIDTHS, OFFSET_WIDTH, HEIGHT, and MAP.
        text  (str):       String to render.
        x     (int):       Left edge pixel coordinate.
        y     (int):       Top edge pixel coordinate.
        color (int):       RGB565 color value.

    Returns:
        None: Modifies buf in place.
    """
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

def _render_icon(buf, key, x, y):
    """Blit an 18×18 full-colour RGB565 weather icon into the framebuffer.

    Each icon in _ICON is 18×18×2 = 648 bytes of big-endian RGB565, already
    composited on black.  This just copies rows directly into the framebuffer.

    Parameters:
        buf (bytearray): W×H×2-byte RGB565 framebuffer to draw into.
        key (str):       Icon key; falls back to 'cloud' if not found.
        x   (int):       Left edge pixel coordinate.
        y   (int):       Top edge pixel coordinate.

    Returns:
        None: Modifies buf in place.
    """
    data   = _ICON.get(key, _ICON['cloud'])
    stride = _ICON_W * 2          # bytes per icon row (36)
    for row in range(_ICON_H):
        src = row * stride
        dst = ((y + row) * W + x) * 2
        buf[dst:dst + stride] = data[src:src + stride]


# ── Time / DST ────────────────────────────────────────────────────────────────

def _weekday(year, month, day):
    """Return day-of-week (0=Monday … 6=Sunday) using Tomohiko Sakamoto's algorithm.
    The lookup table t[] encodes a month-specific correction so that the final
    modular arithmetic lands on the right weekday.  The +6 at the end rotates
    the result from a Sunday-based (0=Sun) to a Monday-based (0=Mon) numbering.

    Parameters:
        year  (int): Full 4-digit year (e.g. 2026).
        month (int): Month number, 1–12.
        day   (int): Day of the month, 1–31.

    Returns:
        int: Day of week where 0=Monday and 6=Sunday.
    """
    t = [0,3,2,5,0,3,5,1,4,6,2,4]
    if month < 3: year -= 1   # January/February are treated as months 13/14 of the prior year
    return ((year + year//4 - year//100 + year//400 + t[month-1] + day) % 7 + 6) % 7

def _eastern_offset(year, month, day, hour):
    """Return the UTC offset (hrs) for US Eastern time, accounting for DST.

    US DST rules:
      • DST starts: 2:00 AM on the 2nd Sunday of March   → clocks spring forward to -4
      • DST ends:   2:00 AM on the 1st Sunday of November → clocks fall back to -5

    The 'nth Sunday of month M' formula used here:
        1 + (6 - weekday(year, M, 1)) % 7          ← day-of-month of the 1st Sunday
        + 7 (for the 2nd Sunday, March only)
    Subtracting the weekday of the 1st of the month from 6 (Sunday's index) gives
    how many days to advance from the 1st to reach the first Sunday, mod 7 to
    wrap around if the 1st is already a Sunday.

    Parameters:
        year  (int): Full 4-digit year (e.g. 2026).
        month (int): Month number, 1–12.
        day   (int): Day of the month, 1–31.
        hour  (int): UTC hour of day, 0–23 (used to detect the 2:00 AM transition).

    Returns:
        int: UTC offset in whole hours; -5 during EST, -4 during EDT.
    """
    if month < 3 or month > 11:  return -5   # Nov 1st Sunday onward through Feb: EST
    if 3 < month < 11:           return -4   # April through October: EDT
    if month == 3:
        # Find the day-of-month of the 2nd Sunday in March
        sun2 = 1 + (6 - _weekday(year, 3, 1)) % 7 + 7
        # Before 2:00 AM on that Sunday → still EST; at/after → EDT
        return -5 if (day < sun2 or (day == sun2 and hour < 2)) else -4
    # month == 11: find the day-of-month of the 1st Sunday in November
    sun1 = 1 + (6 - _weekday(year, 11, 1)) % 7
    # Before 2:00 AM on that Sunday → still EDT; at/after → back to EST
    return -4 if (day < sun1 or (day == sun1 and hour < 2)) else -5

def get_eastern_time():
    """Convert the current UTC time (from RTC) to US Eastern time.
    time.mktime(utc) gives seconds since epoch; adding the offset in seconds
    shifts to Eastern, and time.gmtime() converts back to a broken-down tuple.

    Parameters:
        None — reads the hardware RTC directly via time.gmtime().

    Returns:
        tuple: Broken-down local time as (year, month, mday, hour, minute,
               second, weekday, yearday), identical in structure to time.gmtime().
    """
    utc = time.gmtime()
    return time.gmtime(time.mktime(utc) + _eastern_offset(utc[0],utc[1],utc[2],utc[3]) * 3600)


# ── WiFi / NTP / Weather ──────────────────────────────────────────────────────

def connect_wifi():
    """Activate the WiFi station interface and connect using credentials from secrets.py.

    Polls for a successful connection up to 20 seconds (40 × 0.5 s) before giving up.

    Parameters:
        None

    Returns:
        bool: True if connected (or already connected), False if the connection timed out.
    """
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if wlan.isconnected(): return True
    wlan.connect(WIFI_SSID, WIFI_PASS)
    for _ in range(40):
        if wlan.isconnected(): return True
        time.sleep(0.5)
    return False

def sync_ntp():
    """Synchronise the hardware RTC to UTC via NTP.

    Parameters:
        None

    Returns:
        bool: True if the RTC was updated successfully, False on any network or timeout error.
    """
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
    """Initialise the SPI bus and ST7789 display driver, then clear the screen.

    Configures the display for rotation=3 (USB connector at top) using the
    custom rotation table for the 240×280 panel.

    Parameters:
        None

    Returns:
        st7789.ST7789: Initialised display object ready for blit_buffer() calls.
    """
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
    """Render the clock face (time, date, weather) to the display if the minute has changed.

    Skips rendering entirely when the current minute matches prev_minute, so the
    display is only redrawn once per minute.  All text and icons are composited
    into an in-memory RGB565 framebuffer first, then sent to the panel in a single
    blit_buffer() call to avoid visible tearing.

    Parameters:
        tft        (st7789.ST7789): Initialised display object.
        prev_minute (int):          Minute value from the previous draw call (or -1 to force a redraw).
        weather    (tuple | None):  (icon_key, temp_str) from the last fetch_weather() call,
                                    or None if weather data is unavailable.

    Returns:
        tuple(int, int): (current_minute, current_second) so the caller can detect
                         the next minute boundary and schedule sleep accordingly.
    """
    et      = get_eastern_time()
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
        _render_icon(fb, icon_key,       wx,     icon_y)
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
    """Entry point: set up hardware, sync time, then run the clock loop.

    Start-up sequence:
      1. Lower CPU frequency to 80 MHz to reduce power draw.
      2. Initialise the display and attempt WiFi connection + NTP sync.
      3. Spin on draw_syncing() until NTP succeeds (RTC default is year 2000).
      4. Fetch initial weather, then drop WiFi radio.
      5. Loop: redraw the clock face each minute, re-sync NTP + weather every
         SYNC_INTERVAL_MS milliseconds, and sleep for the remainder of each minute.

    Parameters:
        None

    Returns:
        None: Runs indefinitely.
    """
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
            cur_second = get_eastern_time()[5]

        # Sleep until just before the next minute tick — avoids per-second
        # wake-ups and doesn't disturb GPIO/display state.
        # Uses the same time snapshot as draw_face so a minute boundary
        # during the blit can't cause a skipped or double-rolled update.
        secs_remaining = 59 - cur_second
        time.sleep(max(1, secs_remaining))


main()
