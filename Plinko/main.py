# HUB-NAME: Plinko
# HUB-VERSION: 1.0
# HUB-INFO: Arcade peg-board ball drop with risk modes, multipliers and leaderboards
# HUB-MIN-HUB: 2.2.0
# HUB-HARDWARE: oled, joystick, taster, led, rgb, poti, summer
# =====================================================================
#  PLINKO v1.0 - Arcade peg-board game for BZTG espBoard (MicroPython)
# =====================================================================
#  CONTROLS
#    Joystick left/right (or S4): aim the ball dropper
#    S16 / Joystick button      : drop ball (up to 4 balls at once!)
#    S17 / Joystick up-down     : switch risk mode (LOW / MED / HI)
#    RP0 (right potentiometer)  : bet per ball
#    RP3 (left potentiometer)   : buzzer volume (fully left = mute)
#    S5                         : pause (title: leaderboard)
#    S4 on title screen         : help / controls
#
#  INDICATORS
#    8 LEDs (P7..P0) : match the 8 bottom buckets + show remaining balls
#    RGB LED         : status, peg hits, green win, gold jackpot, red miss
#    Piezo buzzer    : musical plink notes and win jingles (jumper XJ15)
#
#  Standalone install: copy main.py and ssd1306.py to the board root.
# =====================================================================

from machine import Pin, ADC, I2C, PWM
from ssd1306 import SSD1306_I2C
from time import sleep_ms, ticks_ms, ticks_diff, ticks_add
import math
import random

try:
    import hub
except ImportError:
    hub = None

# =====================================================================
#  SETTINGS
# =====================================================================
START_CREDITS = 100
START_BALLS = 15
MAX_ACTIVE_BALLS = 4
DROP_COOLDOWN_MS = 220
GRAVITY = 155.0          # px/s^2
BOUNCE = 0.50            # peg restitution
MAX_SPEED = 115.0        # terminal velocity (px/s)
DROPPER_SPEED = 52.0     # px/s
MAX_FPS = 50
I2C_FREQ = 400000
BUTTONS_ACTIVE_HIGH = True
DEADZONE = 8500

SCORE_FILE = "plinko_scores.txt"
NAME_LEN = 4
TOP_N = 5
CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"

# 8 buckets from left (0) to right (7) matching LEDs P7..P0
RISKS = (
    ("LOW", (3.0, 1.5, 1.0, 0.5, 0.5, 1.0, 1.5, 3.0), ("3x", "1.5", "1x", ".5", ".5", "1x", "1.5", "3x")),
    ("MED", (6.0, 2.5, 1.0, 0.3, 0.3, 1.0, 2.5, 6.0), ("6x", "2.5", "1x", ".3", ".3", "1x", "2.5", "6x")),
    ("HI", (15.0, 4.0, 0.8, 0.1, 0.1, 0.8, 4.0, 15.0), ("15", "4x", ".8", ".1", ".1", ".8", "4x", "15")),
)

# =====================================================================
#  HARDWARE (BZTG espBoard)
# =====================================================================
i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=I2C_FREQ)
oled = SSD1306_I2C(128, 64, i2c)

# LEDs from left (P7) to right (P0) -> matches buckets 0..7
LED_PINS = (13, 12, 14, 27, 26, 25, 33, 32)
leds = [Pin(p, Pin.OUT) for p in LED_PINS]

btn_up = Pin(17, Pin.IN)     # S17
btn_left = Pin(4, Pin.IN)    # S4
btn_down = Pin(16, Pin.IN)   # S16
btn_right = Pin(5, Pin.IN)   # S5
btn_joy = Pin(2, Pin.IN)     # S2


def _make_adc(pin_nr):
    a = ADC(Pin(pin_nr))
    a.atten(ADC.ATTN_11DB)
    return a


pot_vol = _make_adc(39)      # RP3 (left potentiometer)
pot_bet = _make_adc(36)      # RP0 (right potentiometer)
joy_x = _make_adc(34)        # RJ6
joy_y = _make_adc(35)        # RJ7

buzzer = PWM(Pin(15), freq=1000, duty_u16=0)
rgb_r = PWM(Pin(19), freq=5000, duty_u16=0)
rgb_g = PWM(Pin(23), freq=5000, duty_u16=0)
rgb_b = PWM(Pin(18), freq=5000, duty_u16=0)

# =====================================================================
#  BOARD GEOMETRY
# =====================================================================
BOARD_CX = 48
BOARD_LEFT = 8
BOARD_RIGHT = 88
BUCKET_W = 10
BUCKET_Y = 53
DROP_Y = 6
DROP_MIN_X = 34
DROP_MAX_X = 62

# 7 staggered rows: 3..9 pegs, bottom row aligns with the 9 bucket dividers
PEGS = []
for _r in range(7):
    _n = 3 + _r
    _y = 14 + _r * 6
    _x0 = BOARD_CX - (_n - 1) * 5
    for _c in range(_n):
        PEGS.append((_x0 + _c * 10, _y, _r))

# Pentatonic scale (Hz) for pleasant musical peg plinks
PLINK_NOTES = (523, 587, 659, 784, 880, 1047, 1175, 1319)

# =====================================================================
#  COMPACT 3x5 PIXEL FONT
# =====================================================================
FONT_3X5 = {
    "0": (7, 5, 5, 5, 7),
    "1": (2, 6, 2, 2, 7),
    "2": (7, 1, 7, 4, 7),
    "3": (7, 1, 7, 1, 7),
    "4": (5, 5, 7, 1, 1),
    "5": (7, 4, 7, 1, 7),
    "6": (7, 4, 7, 5, 7),
    "7": (7, 1, 2, 2, 2),
    "8": (7, 5, 7, 5, 7),
    "9": (7, 5, 7, 1, 7),
    "A": (2, 5, 7, 5, 5),
    "B": (6, 5, 6, 5, 6),
    "C": (3, 4, 4, 4, 3),
    "D": (6, 5, 5, 5, 6),
    "E": (7, 4, 6, 4, 7),
    "F": (7, 4, 6, 4, 4),
    "G": (3, 4, 5, 5, 3),
    "H": (5, 5, 7, 5, 5),
    "I": (7, 2, 2, 2, 7),
    "J": (1, 1, 1, 5, 2),
    "K": (5, 5, 6, 5, 5),
    "L": (4, 4, 4, 4, 7),
    "M": (5, 7, 7, 5, 5),
    "N": (5, 7, 7, 7, 5),
    "O": (2, 5, 5, 5, 2),
    "P": (6, 5, 6, 4, 4),
    "Q": (2, 5, 5, 7, 3),
    "R": (6, 5, 6, 5, 5),
    "S": (3, 4, 2, 1, 6),
    "T": (7, 2, 2, 2, 2),
    "U": (5, 5, 5, 5, 7),
    "V": (5, 5, 5, 5, 2),
    "W": (5, 5, 7, 7, 5),
    "X": (5, 5, 2, 5, 5),
    "Y": (5, 5, 2, 2, 2),
    "Z": (7, 1, 2, 4, 7),
    "x": (0, 5, 2, 5, 0),
    "+": (0, 2, 7, 2, 0),
    "-": (0, 0, 7, 0, 0),
    "!": (2, 2, 2, 0, 2),
    ":": (0, 2, 0, 2, 0),
    "/": (1, 1, 2, 4, 4),
}


def mini_width(text):
    w = 0
    for ch in text:
        if ch == ".":
            w += 2
        elif ch == " ":
            w += 2
        else:
            w += 4
    return max(0, w - 1)


def draw_mini(text, x, y, col=1):
    cx = int(x)
    cy = int(y)
    for ch in text:
        if ch == ".":
            oled.pixel(cx, cy + 4, col)
            cx += 2
            continue
        if ch == " ":
            cx += 2
            continue
        glyph = FONT_3X5.get(ch)
        if glyph is None:
            glyph = FONT_3X5.get(ch.upper())
        if glyph:
            for row_i in range(5):
                bits = glyph[row_i]
                if bits & 4:
                    oled.pixel(cx, cy + row_i, col)
                if bits & 2:
                    oled.pixel(cx + 1, cy + row_i, col)
                if bits & 1:
                    oled.pixel(cx + 2, cy + row_i, col)
        cx += 4


# =====================================================================
#  INPUT, AUDIO & LED HELPERS
# =====================================================================
_led_mask = -1
_rgb_state = (-1, -1, -1)
_joy_cx = 32768
_joy_cy = 32768

_sound_queue = []
_sound_end = 0
_sound_active = False


def calibrate_joystick():
    global _joy_cx, _joy_cy
    sx = 0
    sy = 0
    for _ in range(8):
        sx += joy_x.read_u16()
        sy += joy_y.read_u16()
        sleep_ms(4)
    _joy_cx = sx // 8
    _joy_cy = sy // 8


def pressed(pin):
    v = pin.value()
    return v == 1 if BUTTONS_ACTIVE_HIGH else v == 0


def read_joy_x():
    d = joy_x.read_u16() - _joy_cx
    if abs(d) < DEADZONE:
        return 0.0
    if d > 0:
        return min(1.0, (d - DEADZONE) / 22000.0)
    return max(-1.0, (d + DEADZONE) / 22000.0)


def read_joy_y():
    d = joy_y.read_u16() - _joy_cy
    if abs(d) < DEADZONE:
        return 0.0
    if d > 0:
        return min(1.0, (d - DEADZONE) / 22000.0)
    return max(-1.0, (d + DEADZONE) / 22000.0)


def read_volume():
    v = pot_vol.read_u16()
    if v < 2500:
        return 0
    return int((v - 2500) * 16000 // 63035)


def set_leds(mask):
    global _led_mask
    mask &= 0xFF
    if mask == _led_mask:
        return
    _led_mask = mask
    for i in range(8):
        leds[i].value(1 if (mask & (1 << (7 - i))) else 0)


def set_rgb(r, g, b):
    global _rgb_state
    state = (r, g, b)
    if state == _rgb_state:
        return
    _rgb_state = state
    rgb_r.duty_u16(r * 257)
    rgb_g.duty_u16(g * 257)
    rgb_b.duty_u16(b * 257)


def sound_clear():
    global _sound_active
    _sound_queue.clear()
    _sound_active = False
    buzzer.duty_u16(0)


def play_tone(freq, dur_ms, replace=False):
    global _sound_active, _sound_end
    if replace:
        _sound_queue.clear()
        _sound_active = False
    if len(_sound_queue) < 8:
        _sound_queue.append((freq, dur_ms))


def play_jingle(notes):
    _sound_queue.clear()
    global _sound_active
    _sound_active = False
    for f, d in notes:
        _sound_queue.append((f, d))


def sound_update(now):
    global _sound_active, _sound_end
    vol = read_volume()
    if vol == 0:
        buzzer.duty_u16(0)
        if _sound_active and ticks_diff(now, _sound_end) >= 0:
            _sound_active = False
        if not _sound_active and _sound_queue:
            _sound_queue.clear()
        return

    if _sound_active:
        if ticks_diff(now, _sound_end) >= 0:
            _sound_active = False
            buzzer.duty_u16(0)
        else:
            buzzer.duty_u16(vol)
            return

    if _sound_queue:
        freq, dur = _sound_queue.pop(0)
        if freq > 0:
            buzzer.freq(int(freq))
            buzzer.duty_u16(vol)
        else:
            buzzer.duty_u16(0)
        _sound_end = ticks_add(now, dur)
        _sound_active = True


def rand_f():
    return random.getrandbits(16) / 65535.0


def wait_release():
    while pressed(btn_up) or pressed(btn_down) or pressed(btn_left) or pressed(btn_right) or pressed(btn_joy):
        sleep_ms(15)


# =====================================================================
#  LEADERBOARD (LOCAL + HUB)
# =====================================================================
def load_scores():
    scores = []
    try:
        with open(SCORE_FILE, "r") as f:
            for line in f:
                parts = line.strip().split(",")
                if len(parts) != 2:
                    continue
                try:
                    scores.append((parts[0][:NAME_LEN], int(parts[1])))
                except ValueError:
                    pass
    except OSError:
        pass
    scores.sort(key=lambda item: item[1], reverse=True)
    return scores[:TOP_N]


def save_scores(scores):
    try:
        with open(SCORE_FILE, "w") as f:
            for name, pts in scores[:TOP_N]:
                f.write("%s,%d\n" % (name, pts))
    except OSError:
        pass


def enter_name(score):
    idx = [0] * NAME_LEN
    pos = 0
    wait_release()
    last_move = 0
    while True:
        now = ticks_ms()
        sound_update(now)
        jx = read_joy_x()
        jy = read_joy_y()
        if ticks_diff(now, last_move) > 150:
            if jy > 0.4 or pressed(btn_up):
                idx[pos] = (idx[pos] - 1) % len(CHARS)
                play_tone(660, 25, True)
                last_move = now
            elif jy < -0.4:
                idx[pos] = (idx[pos] + 1) % len(CHARS)
                play_tone(520, 25, True)
                last_move = now
            elif jx < -0.4 or pressed(btn_left):
                pos = (pos - 1) % NAME_LEN
                play_tone(587, 25, True)
                last_move = now
            elif jx > 0.4 or pressed(btn_right):
                pos = (pos + 1) % NAME_LEN
                play_tone(587, 25, True)
                last_move = now

        if pressed(btn_down) or pressed(btn_joy):
            play_jingle(((659, 60), (880, 90)))
            wait_release()
            return "".join(CHARS[i] for i in idx)

        oled.fill(0)
        oled.text("NEW HIGH SCORE!", 4, 4, 1)
        s_txt = "%d PTS" % score
        oled.text(s_txt, (128 - len(s_txt) * 8) // 2, 16, 1)
        x0 = (128 - NAME_LEN * 14) // 2
        for i in range(NAME_LEN):
            cx = x0 + i * 14
            ch = CHARS[idx[i]]
            if i == pos:
                oled.fill_rect(cx - 2, 30, 12, 12, 1)
                oled.text(ch, cx, 32, 0)
            else:
                oled.rect(cx - 2, 30, 12, 12, 1)
                oled.text(ch, cx, 32, 1)
        draw_mini("JOY:LETTER  S16:OK", 22, 54, 1)
        oled.show()
        sleep_ms(20)


def show_leaderboard(scores, highlight=None, heading="TOP 5 LOCAL"):
    wait_release()
    while True:
        now = ticks_ms()
        sound_update(now)
        oled.fill(0)
        oled.text(heading[:16], (128 - min(16, len(heading)) * 8) // 2, 1, 1)
        oled.hline(0, 10, 128, 1)
        if not scores:
            oled.text("NO SCORES YET", 12, 28, 1)
        else:
            for i, (name, pts) in enumerate(scores[:TOP_N]):
                y = 14 + i * 9
                row = "%d.%-4s %6d" % (i + 1, name[:NAME_LEN], pts)
                if highlight is not None and (name, pts) == highlight:
                    oled.fill_rect(0, y - 1, 128, 9, 1)
                    oled.text(row, 4, y, 0)
                else:
                    oled.text(row, 4, y, 1)
        draw_mini("ANY BUTTON: BACK", 28, 59, 1)
        oled.show()
        if pressed(btn_down) or pressed(btn_left) or pressed(btn_right) or pressed(btn_up) or pressed(btn_joy):
            play_tone(520, 30, True)
            wait_release()
            return
        sleep_ms(20)


def show_help():
    wait_release()
    while True:
        sound_update(ticks_ms())
        oled.fill(0)
        oled.text("PLINKO HELP", 20, 0, 1)
        oled.hline(0, 9, 128, 1)
        draw_mini("JOY X / S4 : AIM DROPPER", 2, 13, 1)
        draw_mini("S16 / BTN  : DROP BALL", 2, 21, 1)
        draw_mini("S17 / JOY Y: RISK MODE", 2, 29, 1)
        draw_mini("RP0 RIGHT  : BET SIZE", 2, 37, 1)
        draw_mini("RP3 LEFT   : VOLUME", 2, 45, 1)
        draw_mini("S5         : PAUSE", 2, 53, 1)
        oled.show()
        if pressed(btn_down) or pressed(btn_left) or pressed(btn_right) or pressed(btn_up) or pressed(btn_joy):
            play_tone(520, 30, True)
            wait_release()
            return
        sleep_ms(20)


# =====================================================================
#  TITLE SCREEN (WITH ANIMATED DEMO BALL)
# =====================================================================
def title_screen(scores):
    set_rgb(0, 35, 70)
    demo_x = 48.0
    demo_y = 10.0
    demo_vx = 18.0
    demo_vy = 0.0
    t_prev = ticks_ms()
    led_step = 0
    led_timer = t_prev

    while True:
        now = ticks_ms()
        dt = min(0.05, ticks_diff(now, t_prev) / 1000.0)
        t_prev = now
        sound_update(now)

        # Knight-rider LED sweep on title
        if ticks_diff(now, led_timer) > 95:
            led_timer = now
            pos = led_step % 14
            idx = pos if pos < 8 else 14 - pos
            set_leds(1 << (7 - idx))
            led_step += 1

        # Background bouncing demo ball
        demo_vy += 120.0 * dt
        demo_x += demo_vx * dt
        demo_y += demo_vy * dt
        if demo_x < 6 or demo_x > 122:
            demo_vx = -demo_vx
            demo_x = max(6.0, min(122.0, demo_x))
        if demo_y > 58:
            demo_y = 6.0
            demo_x = 34.0 + rand_f() * 60.0
            demo_vx = (rand_f() - 0.5) * 40.0
            demo_vy = 0.0

        oled.fill(0)
        # Decorative pegs in background
        for px in range(12, 120, 16):
            oled.pixel(px, 26, 1)
            oled.pixel(px + 8, 38, 1)
        oled.fill_rect(int(demo_x) - 1, int(demo_y) - 1, 3, 3, 1)

        # Title box
        oled.fill_rect(20, 4, 88, 17, 0)
        oled.rect(20, 4, 88, 17, 1)
        oled.text("P L I N K O", 24, 9, 1)

        best = scores[0][1] if scores else 0
        if hub:
            hb = hub.laden("best", 0)
            if isinstance(hb, int) and hb > best:
                best = hb
        best_s = "BEST: %d" % best
        draw_mini(best_s, (128 - mini_width(best_s)) // 2, 26, 1)

        draw_mini("S16 / BTN : PLAY", 32, 39, 1)
        draw_mini("S4:HELP   S5:TOP 5", 26, 51, 1)
        oled.show()

        if pressed(btn_down) or pressed(btn_joy):
            play_jingle(((523, 50), (659, 50), (784, 70)))
            wait_release()
            return "PLAY"
        if pressed(btn_left):
            play_tone(600, 35, True)
            show_help()
        if pressed(btn_right):
            play_tone(600, 35, True)
            show_leaderboard(scores, None, "TOP 5 LOCAL")
            if hub:
                world = [(n[:NAME_LEN], p, own) for n, p, own in hub.bestenliste("score", TOP_N)]
                own_entry = [(n, p) for n, p, own in world if own]
                title = "ONLINE TOP 5" if hub.online() else "ALL BOARDS"
                show_leaderboard([(n, p) for n, p, _ in world], own_entry[0] if own_entry else None, title)
        sleep_ms(20)


# =====================================================================
#  BET CALCULATION FROM RP0 POTENTIOMETER
# =====================================================================
def compute_bet(credits):
    if credits <= 0:
        return 0
    raw = pot_bet.read_u16()
    # Map RP0 to nice bet steps: 5, 10, 15, 20, 25, 35, 50, 75, 100
    steps = (5, 10, 15, 20, 25, 35, 50, 75, 100)
    idx = (raw * len(steps)) // 65536
    if idx >= len(steps):
        idx = len(steps) - 1
    bet = steps[idx]
    return min(bet, credits)


# =====================================================================
#  PAUSE SCREEN
# =====================================================================
def pause_screen():
    sound_clear()
    set_rgb(40, 40, 0)
    wait_release()
    oled.fill_rect(22, 16, 84, 32, 0)
    oled.rect(22, 16, 84, 32, 1)
    oled.text("PAUSED", 40, 21, 1)
    draw_mini("S5:RESUME", 46, 33, 1)
    draw_mini("S4:MENU", 50, 41, 1)
    oled.show()
    while True:
        if pressed(btn_right) or pressed(btn_down) or pressed(btn_joy):
            wait_release()
            return "RESUME"
        if pressed(btn_left):
            wait_release()
            return "MENU"
        sleep_ms(20)


# =====================================================================
#  MAIN GAME LOOP
# =====================================================================
def play_game():
    credits = START_CREDITS
    balls_left = START_BALLS
    risk_idx = 1  # Start on MED
    drop_x = float(BOARD_CX)

    # Each ball: [x, y, vx, vy, bet, tx1, ty1, tx2, ty2]
    balls = []
    peg_flash = [0] * len(PEGS)
    bucket_flash = [0] * 8
    popups = []  # [x, y, text, end_ms]

    best_hit = 0
    last_mult_txt = "--"
    last_drop_ms = 0
    last_risk_ms = 0
    rgb_flash_end = 0
    rgb_flash_col = (0, 35, 70)
    frame_ms = 1000 // MAX_FPS

    t_prev = ticks_ms()
    set_rgb(0, 35, 70)

    while True:
        now = ticks_ms()
        dt = ticks_diff(now, t_prev) / 1000.0
        if dt > 0.05:
            dt = 0.05
        if dt < 0.001:
            dt = 0.001
        t_prev = now

        sound_update(now)

        # --- Pause ---
        if pressed(btn_right):
            res = pause_screen()
            if res == "MENU":
                sound_clear()
                return None, 0
            t_prev = ticks_ms()
            continue

        # --- Risk mode switch (S17 or Joystick Y) ---
        jy = read_joy_y()
        if ticks_diff(now, last_risk_ms) > 220:
            if pressed(btn_up) or jy > 0.55:
                risk_idx = (risk_idx + 1) % len(RISKS)
                play_tone(700 + risk_idx * 150, 35, True)
                last_risk_ms = now
            elif jy < -0.55:
                risk_idx = (risk_idx - 1) % len(RISKS)
                play_tone(700 + risk_idx * 150, 35, True)
                last_risk_ms = now

        # --- Aim dropper (Joystick X or S4 nudge) ---
        jx = read_joy_x()
        if abs(jx) > 0.05:
            drop_x += jx * DROPPER_SPEED * dt
        elif pressed(btn_left):
            drop_x -= DROPPER_SPEED * 0.7 * dt
        if drop_x < DROP_MIN_X:
            drop_x = float(DROP_MIN_X)
        elif drop_x > DROP_MAX_X:
            drop_x = float(DROP_MAX_X)

        bet = compute_bet(credits)

        # --- Drop ball (S16 or Joystick button) ---
        if (pressed(btn_down) or pressed(btn_joy)) and ticks_diff(now, last_drop_ms) > DROP_COOLDOWN_MS:
            if balls_left > 0 and bet > 0 and len(balls) < MAX_ACTIVE_BALLS:
                credits -= bet
                balls_left -= 1
                # Tiny initial horizontal jitter so stacked drops diverge naturally
                init_vx = (rand_f() - 0.5) * 14.0
                balls.append([drop_x, float(DROP_Y + 3), init_vx, 4.0, bet, drop_x, float(DROP_Y + 3), drop_x, float(DROP_Y + 3)])
                last_drop_ms = now
                play_tone(440, 28)

        # --- Physics sub-steps (2 sub-steps per frame for crisp collisions) ---
        sub_dt = dt * 0.5
        risk_name, mults, mult_labels = RISKS[risk_idx]

        for _ in range(2):
            i = 0
            while i < len(balls):
                b = balls[i]
                b[3] += GRAVITY * sub_dt
                if b[3] > MAX_SPEED:
                    b[3] = MAX_SPEED
                b[0] += b[2] * sub_dt
                b[1] += b[3] * sub_dt

                # Angled pyramid side walls
                if b[1] < BUCKET_Y:
                    frac = max(0.0, min(1.0, (b[1] - 10.0) / 42.0))
                    left_wall = 31.0 - frac * 22.0
                    right_wall = 65.0 + frac * 22.0
                else:
                    left_wall = float(BOARD_LEFT + 1)
                    right_wall = float(BOARD_RIGHT - 1)

                if b[0] < left_wall:
                    b[0] = left_wall
                    b[2] = abs(b[2]) * 0.65 + 4.0
                elif b[0] > right_wall:
                    b[0] = right_wall
                    b[2] = -abs(b[2]) * 0.65 - 4.0

                # Peg collisions
                bx = b[0]
                by = b[1]
                for p_idx in range(len(PEGS)):
                    px, py, pr = PEGS[p_idx]
                    dy = by - py
                    if dy > 3.5 or dy < -3.5:
                        continue
                    dx = bx - px
                    if dx > 3.5 or dx < -3.5:
                        continue
                    d2 = dx * dx + dy * dy
                    if d2 < 10.24:  # 3.2^2
                        d = math.sqrt(d2) if d2 > 0.0001 else 0.01
                        nx = dx / d
                        ny = dy / d
                        # Push out
                        bx = px + nx * 3.25
                        by = py + ny * 3.25
                        # Reflect velocity
                        vn = b[2] * nx + b[3] * ny
                        if vn < 0:
                            b[2] -= (1.0 + BOUNCE) * vn * nx
                            b[3] -= (1.0 + BOUNCE) * vn * ny
                        # Gentle horizontal damping + organic nudge
                        b[2] = b[2] * 0.90 + (rand_f() - 0.5) * 18.0
                        if abs(b[2]) < 5.0:
                            b[2] += 7.0 if rand_f() > 0.5 else -7.0
                        b[0] = bx
                        b[1] = by
                        peg_flash[p_idx] = ticks_add(now, 120)
                        play_tone(PLINK_NOTES[pr % len(PLINK_NOTES)], 22)
                        rgb_flash_col = (60, 45, 0)
                        rgb_flash_end = ticks_add(now, 60)

                # Bucket landing
                if b[1] >= BUCKET_Y + 3:
                    slot = int((b[0] - BOARD_LEFT) // BUCKET_W)
                    if slot < 0:
                        slot = 0
                    elif slot > 7:
                        slot = 7
                    m = mults[slot]
                    payout = int(round(b[4] * m))
                    credits += payout
                    if payout > best_hit:
                        best_hit = payout
                    last_mult_txt = mult_labels[slot]
                    bucket_flash[slot] = ticks_add(now, 380)

                    # Bonus ball on outer jackpot slots!
                    bonus = (slot == 0 or slot == 7)
                    if bonus:
                        balls_left += 1
                        pop_txt = "+%d+B" % payout
                        play_jingle(((659, 55), (880, 55), (1047, 55), (1319, 110)))
                        rgb_flash_col = (140, 0, 140)
                        rgb_flash_end = ticks_add(now, 450)
                    elif m >= 1.5:
                        pop_txt = "+%d" % payout
                        play_jingle(((587, 50), (880, 80)))
                        rgb_flash_col = (0, 130, 20)
                        rgb_flash_end = ticks_add(now, 300)
                    elif m >= 1.0:
                        pop_txt = "+%d" % payout
                        play_tone(659, 60)
                        rgb_flash_col = (0, 80, 40)
                        rgb_flash_end = ticks_add(now, 200)
                    else:
                        pop_txt = "+%d" % payout
                        play_tone(220, 90)
                        rgb_flash_col = (120, 0, 0)
                        rgb_flash_end = ticks_add(now, 260)

                    if len(popups) >= 4:
                        popups.pop(0)
                    pop_x = BOARD_LEFT + slot * BUCKET_W + 1
                    popups.append([pop_x, float(BUCKET_Y - 6), pop_txt, ticks_add(now, 700)])
                    balls.pop(i)
                    continue

                i += 1

        # Update trails once per frame
        for b in balls:
            b[7] = b[5]
            b[8] = b[6]
            b[5] = b[0]
            b[6] = b[1]

        # --- Update LEDs (show flashed buckets, or remaining balls bar) ---
        led_m = 0
        any_bucket = False
        for s in range(8):
            if ticks_diff(bucket_flash[s], now) > 0:
                led_m |= (1 << (7 - s))
                any_bucket = True
        if not any_bucket:
            # Show active ball columns or remaining balls count (scaled to 8 LEDs)
            if balls:
                for b in balls:
                    col = int((b[0] - BOARD_LEFT) // BUCKET_W)
                    if 0 <= col <= 7:
                        led_m |= (1 << (7 - col))
            else:
                lit = min(8, (balls_left * 8 + START_BALLS - 1) // START_BALLS) if balls_left > 0 else 0
                for k in range(lit):
                    led_m |= (1 << (7 - k))
        set_leds(led_m)

        # --- Update RGB LED ---
        if ticks_diff(rgb_flash_end, now) > 0:
            set_rgb(rgb_flash_col[0], rgb_flash_col[1], rgb_flash_col[2])
        else:
            if risk_idx == 2:
                set_rgb(45, 10, 0)
            elif risk_idx == 1:
                set_rgb(0, 35, 60)
            else:
                set_rgb(0, 45, 25)

        # --- Check round end ---
        if not balls and (balls_left <= 0 or credits <= 0):
            return credits, best_hit

        # --- Render OLED ---
        oled.fill(0)

        # Pyramid side guides (subtle dotted lines)
        for y_w in range(12, BUCKET_Y, 4):
            frac = (y_w - 10.0) / 42.0
            lx = int(31.0 - frac * 22.0) - 2
            rx = int(65.0 + frac * 22.0) + 2
            oled.pixel(lx, y_w, 1)
            oled.pixel(rx, y_w, 1)

        # Dropper claw
        dx_i = int(drop_x)
        oled.hline(DROP_MIN_X, 1, DROP_MAX_X - DROP_MIN_X + 1, 1)
        oled.vline(dx_i, 1, 3, 1)
        oled.hline(dx_i - 2, 4, 5, 1)
        if balls_left > 0 and bet > 0:
            oled.fill_rect(dx_i - 1, 6, 3, 3, 1)

        # Pegs
        for p_idx in range(len(PEGS)):
            px, py, _ = PEGS[p_idx]
            if ticks_diff(peg_flash[p_idx], now) > 0:
                oled.hline(px - 1, py, 3, 1)
                oled.vline(px, py - 1, 3, 1)
            else:
                oled.pixel(px, py, 1)
                oled.pixel(px, py + 1, 1)

        # Buckets at bottom
        oled.hline(BOARD_LEFT, BUCKET_Y, BOARD_RIGHT - BOARD_LEFT + 1, 1)
        oled.hline(BOARD_LEFT, 63, BOARD_RIGHT - BOARD_LEFT + 1, 1)
        for s in range(9):
            oled.vline(BOARD_LEFT + s * BUCKET_W, BUCKET_Y, 11, 1)
        for s in range(8):
            bx0 = BOARD_LEFT + s * BUCKET_W + 1
            lbl = mult_labels[s]
            lw = mini_width(lbl)
            lx = bx0 + (BUCKET_W - 1 - lw) // 2
            if ticks_diff(bucket_flash[s], now) > 0:
                oled.fill_rect(bx0, BUCKET_Y + 1, BUCKET_W - 1, 9, 1)
                draw_mini(lbl, lx, BUCKET_Y + 3, 0)
            else:
                draw_mini(lbl, lx, BUCKET_Y + 3, 1)

        # Active balls + trails
        for b in balls:
            oled.pixel(int(b[7]), int(b[8]), 1)
            oled.pixel(int(b[5]), int(b[6]), 1)
            ix = int(b[0])
            iy = int(b[1])
            oled.fill_rect(ix - 1, iy - 1, 3, 3, 1)

        # Floating win popups
        pi = 0
        while pi < len(popups):
            pop = popups[pi]
            if ticks_diff(pop[3], now) <= 0:
                popups.pop(pi)
                continue
            pop[1] -= 12.0 * dt
            pw = mini_width(pop[2])
            px = max(1, min(88 - pw, int(pop[0])))
            py = max(10, int(pop[1]))
            oled.fill_rect(px - 1, py - 1, pw + 2, 7, 0)
            draw_mini(pop[2], px, py, 1)
            pi += 1

        # Right HUD panel (x = 91..127)
        oled.vline(90, 0, 64, 1)
        draw_mini("PTS", 93, 2, 1)
        draw_mini(str(credits), 93, 9, 1)

        oled.hline(92, 16, 35, 1)
        draw_mini("BALLS", 93, 19, 1)
        draw_mini("%d" % balls_left, 115, 19, 1)

        draw_mini("BET", 93, 27, 1)
        draw_mini("%d" % bet, 111, 27, 1)

        oled.hline(92, 34, 35, 1)
        draw_mini("RISK", 93, 37, 1)
        oled.fill_rect(93, 44, 32, 7, 1)
        draw_mini(risk_name, 93 + (32 - mini_width(risk_name)) // 2, 45, 0)

        draw_mini("HIT", 93, 55, 1)
        draw_mini(last_mult_txt, 111, 55, 1)

        oled.show()

        # Frame pacing
        elapsed = ticks_diff(ticks_ms(), now)
        if elapsed < frame_ms:
            sleep_ms(frame_ms - elapsed)


# =====================================================================
#  GAME OVER SCREEN
# =====================================================================
def game_over_screen(score, best_hit, scores):
    is_record = (score > 0) and (not scores or score > scores[0][1])
    if is_record:
        set_rgb(0, 140, 40)
        play_jingle(((523, 70), (659, 70), (784, 70), (1047, 150)))
    elif score >= START_CREDITS:
        set_rgb(0, 80, 60)
        play_jingle(((523, 60), (659, 60), (784, 110)))
    else:
        set_rgb(100, 10, 0)
        play_jingle(((392, 80), (330, 80), (262, 140)))

    wait_release()
    blink = 0
    while True:
        now = ticks_ms()
        sound_update(now)
        blink += 1
        set_leds(0xAA if (blink // 8) % 2 == 0 else 0x55)

        oled.fill(0)
        oled.text("ROUND OVER!", 20, 4, 1)
        if is_record:
            oled.fill_rect(14, 15, 100, 10, 1)
            oled.text("NEW RECORD!", 20, 16, 0)
        s_txt = "SCORE: %d" % score
        oled.text(s_txt, (128 - len(s_txt) * 8) // 2, 29, 1)
        h_txt = "BEST HIT: %d" % best_hit
        draw_mini(h_txt, (128 - mini_width(h_txt)) // 2, 42, 1)
        draw_mini("S16 / BTN : CONTINUE", 22, 55, 1)
        oled.show()

        if pressed(btn_down) or pressed(btn_joy) or pressed(btn_right):
            wait_release()
            break
        sleep_ms(25)

    # Save personal best to Hub
    if hub and score > 0:
        prev_best = hub.laden("best", 0)
        if not isinstance(prev_best, int) or score > prev_best:
            hub.speichern("best", score)

    # Check if score qualifies for local Top 5
    qualifies = score > 0 and (len(scores) < TOP_N or score > scores[-1][1])
    if qualifies:
        name = enter_name(score)
        scores.append((name, score))
        scores.sort(key=lambda item: item[1], reverse=True)
        scores = scores[:TOP_N]
        save_scores(scores)
        if hub:
            hub.eintragen("score", score, name)
        show_leaderboard(scores, (name, score), "TOP 5 LOCAL")
    elif hub and score > 0:
        hub.eintragen("score", score, "PLYR")

    return scores


# =====================================================================
#  ENTRY POINT
# =====================================================================
def main():
    calibrate_joystick()
    scores = load_scores()
    try:
        while True:
            action = title_screen(scores)
            if action == "PLAY":
                final_score, best_hit = play_game()
                if final_score is not None:
                    scores = game_over_screen(final_score, best_hit, scores)
    finally:
        sound_clear()
        set_leds(0)
        set_rgb(0, 0, 0)


main()
