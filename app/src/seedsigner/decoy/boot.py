"""Runs the Snake boot decoy on the Pi until the unlock combo is entered.

Runs from Controller.start() in place of the opening splash, BEFORE the native LVGL
runtime starts. The background import thread that normally warms LVGL is held back until
the decoy ends (see controller.py), so nothing else touches the panel or the buttons.

Display: the app's own Python ST7789 driver (the Renderer already opened it at startup),
drawn with PIL.
Buttons: read straight from /dev/gpiochip0 with the Linux GPIO character-device API
(active-low, same pins as the native LVGL input in gpio_input.cpp). Every key is tracked
separately, so each press edge is reported even though the LVGL keypad path only reports
one key at a time. Lines are released before returning, so LVGL can claim them.

If the hardware cannot be opened, the decoy is skipped with a log warning and the signer
starts normally, so a driver problem cannot lock the owner out of the device.
"""
import ctypes
import fcntl
import logging
import os
import time

from seedsigner.decoy.snake import DOWN, LEFT, PRESS, RIGHT, UP, SnakeGame
from seedsigner.decoy.unlock import KEY1, KEY2, KEY3, UnlockMatcher

logger = logging.getLogger(__name__)

# BCM pin numbers, as in seedsigner-raspi-lvgl native/python_bindings/gpio_input.cpp
PINS = {UP: 6, DOWN: 19, LEFT: 5, RIGHT: 26, PRESS: 13, KEY1: 21, KEY2: 20, KEY3: 16}

STEP_SECONDS = 0.16      # time between snake moves
POLL_SECONDS = 0.01


# --- Linux GPIO character device (uapi v1 handles) ------------------------------------
_GPIOHANDLE_REQUEST_INPUT = 1 << 0
_GPIOHANDLE_REQUEST_BIAS_PULL_UP = 1 << 5


class _HandleRequest(ctypes.Structure):
    _fields_ = [
        ("lineoffsets", ctypes.c_uint32 * 64),
        ("flags", ctypes.c_uint32),
        ("default_values", ctypes.c_uint8 * 64),
        ("consumer_label", ctypes.c_char * 32),
        ("lines", ctypes.c_uint32),
        ("fd", ctypes.c_int),
    ]


class _HandleData(ctypes.Structure):
    _fields_ = [("values", ctypes.c_uint8 * 64)]


def _iowr(type_char, nr, size):
    return (3 << 30) | (size << 16) | (ord(type_char) << 8) | nr


_GET_HANDLE = _iowr("B", 0x03, ctypes.sizeof(_HandleRequest))
_GET_VALUES = _iowr("B", 0x08, ctypes.sizeof(_HandleData))


class GpioButtons:
    """Edge-detecting reader for the HAT's buttons. poll() returns the keys newly pressed."""

    def __init__(self, chip="/dev/gpiochip0"):
        self.chip_fd = os.open(chip, os.O_RDWR | os.O_CLOEXEC)
        self.lines = {}     # key -> line fd
        self.down = {}      # key -> currently pressed
        try:
            for key, pin in PINS.items():
                req = _HandleRequest()
                req.lineoffsets[0] = pin
                req.flags = _GPIOHANDLE_REQUEST_INPUT
                req.consumer_label = b"decoy-snake"
                req.lines = 1
                try:
                    fcntl.ioctl(self.chip_fd, _GET_HANDLE, req)
                except OSError:
                    req.flags = _GPIOHANDLE_REQUEST_INPUT | _GPIOHANDLE_REQUEST_BIAS_PULL_UP
                    fcntl.ioctl(self.chip_fd, _GET_HANDLE, req)
                self.lines[key] = req.fd
                self.down[key] = False
        except Exception:
            self.close()
            raise

    def _read(self, fd) -> bool:
        data = _HandleData()
        fcntl.ioctl(fd, _GET_VALUES, data)
        return data.values[0] == 0   # active-low

    def poll(self):
        pressed = []
        for key, fd in self.lines.items():
            now = self._read(fd)
            if now and not self.down[key]:
                pressed.append(key)
            self.down[key] = now
        return pressed

    def close(self):
        for fd in self.lines.values():
            try:
                os.close(fd)
            except OSError:
                pass
        self.lines = {}
        if self.chip_fd is not None:
            os.close(self.chip_fd)
            self.chip_fd = None


# --- main loop -------------------------------------------------------------------------
def run_loop(display_show, buttons, game=None, matcher=None, clock=time.monotonic, sleep=time.sleep):
    """Runs until the unlock combo completes. Hardware-independent, so tests can drive it."""
    game = game or SnakeGame()
    matcher = matcher or UnlockMatcher()
    display_show(game)
    last_step = clock()
    dirty = False
    while True:
        for key in buttons.poll():
            if matcher.press(key):
                return True
            game.press(key)
            dirty = True
        now = clock()
        if now - last_step >= STEP_SECONDS:
            last_step = now
            if game.step():
                dirty = True
            elif game.state == "game_over":
                dirty = True
        if dirty:
            display_show(game)
            dirty = False
        sleep(POLL_SECONDS)


def release_hardware(buttons, disp) -> None:
    """Give the buttons, SPI bus and display GPIO lines back before LVGL starts.

    The native LVGL runtime requests the display lines (BCM 25, 27, 24) and the eight
    button lines from /dev/gpiochip0. A line that is still held by this process's Python
    drivers would make that request fail with EBUSY, so everything the decoy used is
    closed here.
    """
    if buttons is not None:
        try:
            buttons.close()
        except Exception as e:
            logger.warning("Boot decoy: closing buttons failed: %s", e)
    if disp is not None and hasattr(disp, "cleanup"):
        try:
            disp.cleanup()
        except Exception as e:
            logger.warning("Boot decoy: releasing the display failed: %s", e)


def run_boot_decoy() -> bool:
    """Shows Snake until unlocked. Returns True if unlocked, False if the decoy was skipped."""
    buttons = None
    try:
        from seedsigner.decoy.render import render
        from seedsigner.gui.renderer import Renderer
        disp = Renderer.get_instance().disp
        if disp is None:
            raise RuntimeError("no display driver")
        buttons = GpioButtons()
    except Exception as e:
        logger.warning("Boot decoy skipped: %s", e)
        release_hardware(buttons, locals().get("disp"))
        return False

    def show(game):
        disp.show_image(render(game), 0, 0)

    try:
        return run_loop(show, buttons)
    finally:
        release_hardware(buttons, disp)
