"""Pure Snake game logic for a 240x240 screen. No hardware or drawing code here.

Layout: a status strip at the top (score), and below it a grid of CELL px cells.
Coordinates are (x, y) cells, x to the right, y down.

States: TITLE (waiting for joystick press), PLAYING, GAME_OVER (joystick press restarts).
"""
import random

UP = "UP"
DOWN = "DOWN"
LEFT = "LEFT"
RIGHT = "RIGHT"
PRESS = "PRESS"
DIRECTIONS = (UP, DOWN, LEFT, RIGHT)

_DELTA = {UP: (0, -1), DOWN: (0, 1), LEFT: (-1, 0), RIGHT: (1, 0)}
_OPPOSITE = {UP: DOWN, DOWN: UP, LEFT: RIGHT, RIGHT: LEFT}

TITLE = "title"
PLAYING = "playing"
GAME_OVER = "game_over"

SCREEN = 240
CELL = 10
TOP = 20                      # height of the score strip
COLS = SCREEN // CELL         # 24
ROWS = (SCREEN - TOP) // CELL # 22


class SnakeGame:
    def __init__(self, cols=COLS, rows=ROWS, rng=None, start_length=4):
        self.cols = cols
        self.rows = rows
        self.rng = rng or random.Random()
        self.start_length = start_length
        self.high_score = 0
        self.state = TITLE
        self._reset_board()

    # -- board ---------------------------------------------------------------
    def _reset_board(self):
        cx, cy = self.cols // 2, self.rows // 2
        # head first; the snake starts heading right
        self.snake = [(cx - i, cy) for i in range(self.start_length)]
        self.direction = RIGHT
        self._pending = []
        self.score = 0
        self.food = None
        self._place_food()

    def _place_food(self):
        free = [(x, y) for x in range(self.cols) for y in range(self.rows) if (x, y) not in self.snake]
        self.food = self.rng.choice(free) if free else None

    @property
    def head(self):
        return self.snake[0]

    # -- input ---------------------------------------------------------------
    def press(self, key):
        """Handle one key event (a press edge). Side keys do nothing to the game."""
        if key == PRESS:
            if self.state in (TITLE, GAME_OVER):
                self.start()
            return
        if key in DIRECTIONS and self.state == PLAYING:
            self.turn(key)

    def start(self):
        self._reset_board()
        self.state = PLAYING

    def turn(self, new_dir):
        """Queue a turn. A 180-degree reversal (relative to the last queued direction) is ignored.

        Up to two turns are queued so two quick presses between steps both apply, one per step.
        """
        if new_dir not in DIRECTIONS:
            return
        last = self._pending[-1] if self._pending else self.direction
        if new_dir == last or new_dir == _OPPOSITE[last]:
            return
        if len(self._pending) < 2:
            self._pending.append(new_dir)

    # -- time ----------------------------------------------------------------
    def step(self):
        """Advance one cell. Returns True if the snake moved, False if the game is not playing."""
        if self.state != PLAYING:
            return False
        if self._pending:
            self.direction = self._pending.pop(0)
        dx, dy = _DELTA[self.direction]
        hx, hy = self.head
        new_head = (hx + dx, hy + dy)

        if not (0 <= new_head[0] < self.cols and 0 <= new_head[1] < self.rows):
            return self._die()

        grows = new_head == self.food
        # the tail cell frees up this step unless the snake grows
        body = self.snake if grows else self.snake[:-1]
        if new_head in body:
            return self._die()

        self.snake.insert(0, new_head)
        if grows:
            self.score += 10
            self.high_score = max(self.high_score, self.score)
            self._place_food()
            if self.food is None:      # board full: won, treat as game over
                return self._die()
        else:
            self.snake.pop()
        return True

    def _die(self):
        self.state = GAME_OVER
        self.high_score = max(self.high_score, self.score)
        return False
