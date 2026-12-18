# Plinko 1.0

![Plinko OLED preview](vorschau.svg)

An English-language arcade Plinko game for the BZTG espBoard. Aim the dropper
at the top of the 7-row peg pyramid, release up to four balls at once, switch
between three risk modes, and chase outer jackpot slots that award a bonus ball.
Uses OLED, joystick, buttons, both potentiometers, eight LEDs, RGB LED and the
piezo buzzer.

## Install

Install through the Hub store, or copy `main.py` and `ssd1306.py` into the board
root in Thonny. For standalone installation:

```powershell
mpremote connect COM3 cp main.py :main.py + cp ssd1306.py :ssd1306.py + reset
```

Local Top-5 scores are saved in `plinko_scores.txt`. When launched from ESP-Hub,
the game also records personal bests and online leaderboards through the `hub`
API.

## Controls and indicators

| Input | Action |
|---|---|
| Joystick left/right (or S4) | Aim the ball dropper |
| S16 or Joystick button (S2) | Drop ball (up to 4 active); start on title |
| S17 or Joystick up/down | Cycle risk mode (`LOW`, `MED`, `HI`) |
| RP0, right potentiometer | Select bet size per ball (`5`–`100`) |
| RP3, left potentiometer | Buzzer volume; fully left mutes |
| S5 | Pause during play; leaderboard on title screen |
| S4 on title screen | Controls / help screen |

The eight LEDs (`P7`–`P0`, left to right) mirror the eight multiplier buckets at
the bottom of the board, highlighting active ball columns and flashing the
landing slot. The RGB LED reflects risk mode, peg hits, wins, outer jackpots and
misses.

## Risk modes and scoring

Each round starts with `100` credits and `15` balls. Landing in either outer
jackpot bucket (`0` or `7`) awards **+1 bonus ball** in addition to the
multiplier payout.

| Risk | Multipliers (left to right) |
|---|---|
| `LOW` | `3x`, `1.5x`, `1x`, `0.5x`, `0.5x`, `1x`, `1.5x`, `3x` |
| `MED` | `6x`, `2.5x`, `1x`, `0.3x`, `0.3x`, `1x`, `2.5x`, `6x` |
| `HI` | `15x`, `4x`, `0.8x`, `0.1x`, `0.1x`, `0.8x`, `4x`, `15x` |

The buzzer requires jumper `XJ15`. See [board reference](../docs/espBoard.md)
for wiring, measurements and power requirements.
