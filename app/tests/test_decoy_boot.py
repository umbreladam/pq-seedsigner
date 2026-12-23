"""Controller startup: boot decoy replaces the opening splash."""
from unittest.mock import patch

from base import BaseTest

from seedsigner.controller import Controller
from seedsigner.views.view import MainMenuView


class _StopLoop(BaseException):
    pass


class TestDecoyBoot(BaseTest):
    def _run_start(self, decoy):
        seen = []

        def fake_run_view(destination_self):
            seen.append(destination_self.View_cls)
            raise _StopLoop()

        controller = Controller.get_instance()
        with patch('seedsigner.decoy.boot.run_boot_decoy', side_effect=decoy) as decoy_mock, \
             patch('seedsigner.views.view.OpeningSplashView') as splash_mock, \
             patch('seedsigner.views.view.Destination._run_view', autospec=True, side_effect=fake_run_view):
            try:
                controller.start()
            except _StopLoop:
                pass
        return seen, decoy_mock, splash_mock

    def test_boots_into_snake_decoy_and_skips_splash(self):
        seen, decoy_mock, splash_mock = self._run_start(lambda: True)
        decoy_mock.assert_called_once()
        splash_mock.assert_not_called()
        assert seen[0] == MainMenuView

    def test_main_menu_only_after_decoy_returns(self):
        order = []

        def decoy():
            order.append("decoy")
            return True

        seen = []

        def fake_run_view(destination_self):
            order.append(destination_self.View_cls.__name__)
            raise _StopLoop()

        controller = Controller.get_instance()
        with patch('seedsigner.decoy.boot.run_boot_decoy', side_effect=decoy), \
             patch('seedsigner.views.view.Destination._run_view', autospec=True, side_effect=fake_run_view):
            try:
                controller.start()
            except _StopLoop:
                pass
        assert order[0] == "decoy"
        assert order[1] == "MainMenuView"

    def test_decoy_done_event_set_even_if_decoy_raises(self):
        controller = Controller.get_instance()
        Controller.decoy_done.clear()

        def boom():
            raise RuntimeError("decoy failed")

        with patch('seedsigner.decoy.boot.run_boot_decoy', side_effect=boom):
            try:
                controller.start()
            except RuntimeError:
                pass
        assert Controller.decoy_done.is_set()

    def test_decoy_done_event_set_after_unlock(self):
        Controller.decoy_done.clear()
        self._run_start(lambda: True)
        assert Controller.decoy_done.is_set()


def test_decoy_skips_instead_of_hanging_when_hardware_missing():
    """On a machine without the HAT (desktop, CI) the decoy returns False immediately."""
    from seedsigner.decoy.boot import run_boot_decoy
    assert run_boot_decoy() is False


def test_pi_pins_match_waveshare_hat():
    from seedsigner.decoy import boot
    assert boot.PINS["KEY1"] == 21 and boot.PINS["KEY2"] == 20 and boot.PINS["KEY3"] == 16
    assert (boot.PINS["UP"], boot.PINS["DOWN"], boot.PINS["LEFT"], boot.PINS["RIGHT"], boot.PINS["PRESS"]) == (6, 19, 5, 26, 13)


# ---- hardware handoff to native LVGL ---------------------------------------------------
import sys
import types
from unittest.mock import MagicMock


class _FakeButtons:
    instances = []

    def __init__(self, fail=False):
        self.closed = False
        _FakeButtons.instances.append(self)

    def close(self):
        self.closed = True


class _FakeDisp:
    def __init__(self):
        self.cleaned = False

    def show_image(self, image, x, y):
        pass

    def cleanup(self):
        self.cleaned = True


def _install_fake_renderer(monkeypatch, disp):
    mod = types.ModuleType("seedsigner.gui.renderer")

    class Renderer:
        @staticmethod
        def get_instance():
            return types.SimpleNamespace(disp=disp)
    mod.Renderer = Renderer
    monkeypatch.setitem(sys.modules, "seedsigner.gui.renderer", mod)


def test_handoff_releases_buttons_spi_and_display_gpio_after_unlock(monkeypatch):
    from seedsigner.decoy import boot
    disp = _FakeDisp()
    _install_fake_renderer(monkeypatch, disp)
    made = []

    def factory():
        b = _FakeButtons()
        made.append(b)
        return b
    monkeypatch.setattr(boot, "GpioButtons", factory)
    monkeypatch.setattr(boot, "run_loop", lambda *a, **k: True)
    assert boot.run_boot_decoy() is True
    assert made[0].closed
    assert disp.cleaned


def test_handoff_releases_when_game_loop_raises(monkeypatch):
    from seedsigner.decoy import boot
    disp = _FakeDisp()
    _install_fake_renderer(monkeypatch, disp)
    made = []
    monkeypatch.setattr(boot, "GpioButtons", lambda: made.append(_FakeButtons()) or made[-1])

    def boom(*a, **k):
        raise RuntimeError("loop failed")
    monkeypatch.setattr(boot, "run_loop", boom)
    try:
        boot.run_boot_decoy()
    except RuntimeError:
        pass
    assert made[0].closed
    assert disp.cleaned


def test_handoff_releases_display_when_buttons_cannot_open(monkeypatch):
    from seedsigner.decoy import boot
    disp = _FakeDisp()
    _install_fake_renderer(monkeypatch, disp)

    def fail():
        raise OSError("no gpiochip")
    monkeypatch.setattr(boot, "GpioButtons", fail)
    assert boot.run_boot_decoy() is False
    assert disp.cleaned


def test_st7789_cleanup_closes_spi_and_gpio_lines():
    import importlib
    spi_mod = types.ModuleType("spidev")
    gpio_mod = types.ModuleType("RPi.GPIO")
    gpio_mod.BOARD = 10
    calls = {"spi_closed": 0, "gpio_cleaned": []}

    class SpiDev:
        def __init__(self, *a):
            self.max_speed_hz = 0

        def close(self):
            calls["spi_closed"] += 1
    spi_mod.SpiDev = SpiDev
    gpio_mod.setmode = lambda *a: None
    gpio_mod.setwarnings = lambda *a: None
    gpio_mod.setup = lambda *a: None
    gpio_mod.output = lambda *a: None
    gpio_mod.OUT = 0
    gpio_mod.HIGH = 1
    gpio_mod.cleanup = lambda pins: calls["gpio_cleaned"].append(list(pins))
    saved = {k: sys.modules.get(k) for k in ("spidev", "RPi", "RPi.GPIO")}
    sys.modules["spidev"] = spi_mod
    sys.modules["RPi"] = types.ModuleType("RPi")
    sys.modules["RPi.GPIO"] = gpio_mod
    try:
        sys.modules.pop("seedsigner.hardware.displays.ST7789", None)
        st = importlib.import_module("seedsigner.hardware.displays.ST7789")
        drv = object.__new__(st.ST7789)
        drv._dc, drv._rst, drv._bl = 22, 13, 18
        drv._spi = SpiDev()
        drv.cleanup()
        drv.cleanup()   # second call is harmless
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        sys.modules.pop("seedsigner.hardware.displays.ST7789", None)
    assert calls["spi_closed"] == 1
    assert calls["gpio_cleaned"][0] == [22, 13, 18]
