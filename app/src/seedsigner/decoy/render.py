"""Draws the Snake game into a 240x240 PIL image. Shared by the Pi boot decoy and the
desktop preview. Deliberately plain: score strip, grid, snake, food, and a title or
game-over box. Nothing here shows unlock progress or anything about the signer."""
import os

from PIL import Image, ImageDraw, ImageFont

from seedsigner.decoy.snake import CELL, COLS, GAME_OVER, PLAYING, ROWS, SCREEN, TITLE, TOP

BG = "#050A06"
STRIP = "#0A140C"
GRID = "#081108"
SNAKE = "#30D158"
HEAD = "#7CF29A"
FOOD = "#FFD60A"
TEXT = "#7CF29A"
DIM = "#1F7A3A"

_FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources", "fonts")


def _font(size):
    try:
        return ImageFont.truetype(os.path.join(_FONT_DIR, "Inconsolata-SemiBold.ttf"), size)
    except OSError:
        return ImageFont.load_default()


def render(game) -> Image.Image:
    im = Image.new("RGB", (SCREEN, SCREEN), BG)
    d = ImageDraw.Draw(im)

    d.rectangle((0, 0, SCREEN - 1, TOP - 1), fill=STRIP)
    d.text((6, TOP / 2), "SCORE %04d" % game.score, font=_font(13), fill=SNAKE, anchor="lm")
    d.text((SCREEN - 6, TOP / 2), "HI %04d" % game.high_score, font=_font(13), fill=DIM, anchor="rm")

    for x in range(0, COLS * CELL + 1, CELL):
        d.line((x, TOP, x, TOP + ROWS * CELL), fill=GRID)
    for y in range(TOP, TOP + ROWS * CELL + 1, CELL):
        d.line((0, y, COLS * CELL, y), fill=GRID)

    if game.food is not None:
        fx, fy = game.food
        x, y = fx * CELL, TOP + fy * CELL
        d.rectangle((x + 2, y + 2, x + CELL - 3, y + CELL - 3), fill=FOOD)

    for i, (cx, cy) in enumerate(game.snake):
        x, y = cx * CELL, TOP + cy * CELL
        d.rectangle((x + 1, y + 1, x + CELL - 2, y + CELL - 2), fill=HEAD if i == 0 else SNAKE)

    if game.state in (TITLE, GAME_OVER):
        d.rectangle((30, 150, 210, 196), fill=BG, outline=SNAKE)
        if game.state == TITLE:
            d.text((120, 173), "PRESS TO PLAY", font=_font(16), fill=TEXT, anchor="mm")
        else:
            d.text((120, 164), "GAME OVER", font=_font(16), fill=TEXT, anchor="mm")
            d.text((120, 184), "PRESS TO RETRY", font=_font(13), fill=DIM, anchor="mm")
    return im
