"""Post-unlock "Please remove SD card" prompt."""
from unittest.mock import patch

from base import BaseTest

from seedsigner.controller import Controller
from seedsigner.decoy import sd_prompt
from seedsigner.decoy.sd_prompt import BUTTON, REMOVED, PostUnlockRemoveSDView, prompt_plan, wait_for_removal_or_button
from seedsigner.models.settings import Settings
from seedsigner.views.view import Destination, MainMenuView


class _StopLoop(BaseException):
    pass


class FakeLV:
    def __init__(self, results):
        self.results = list(results)
        self.cleared = 0

    def poll_for_result(self):
        return self.results.pop(0) if self.results else None

    def clear_result_queue(self):
        self.cleared += 1


class TestPlan:
    def test_inserted_shows_prompt(self):
        assert prompt_plan(True) == "prompt"

    def test_removed_shows_confirmation(self):
        assert prompt_plan(False) == "confirm"


class TestWait:
    def test_auto_advances_when_card_removed(self):
        states = iter([True, True, False])
        lv = FakeLV([])
        assert wait_for_removal_or_button(lv, is_inserted=lambda: next(states), sleep=lambda s: None) == REMOVED

    def test_button_is_fallback_while_card_still_inserted(self):
        lv = FakeLV([None, None, 0])
        assert wait_for_removal_or_button(lv, is_inserted=lambda: True, sleep=lambda s: None) == BUTTON

    def test_removal_wins_over_button_in_same_poll(self):
        lv = FakeLV([0])
        assert wait_for_removal_or_button(lv, is_inserted=lambda: False, sleep=lambda s: None) == REMOVED

    def test_waits_while_inserted_and_no_button(self):
        polls = {"n": 0}

        def inserted():
            polls["n"] += 1
            return polls["n"] < 5
        assert wait_for_removal_or_button(FakeLV([]), is_inserted=inserted, sleep=lambda s: None) == REMOVED
        assert polls["n"] == 5


class TestDetection:
    def test_detection_error_does_not_block(self):
        with patch("seedsigner.hardware.microsd.MicroSD.get_instance", side_effect=RuntimeError("x")):
            assert sd_prompt.card_inserted() is False


class TestView:
    def test_view_runs_prompt_then_goes_home(self):
        with patch.object(sd_prompt, "run_sd_prompt", return_value="button") as run:
            dest = PostUnlockRemoveSDView().run()
        run.assert_called_once()
        assert dest.View_cls == MainMenuView


class TestControllerStartup(BaseTest):
    def _first_view(self, hostname, initial=None):
        seen = []

        def fake_run_view(destination_self):
            seen.append(destination_self.View_cls)
            raise _StopLoop()

        controller = Controller.get_instance()
        with patch.object(Settings, "HOSTNAME", hostname), \
             patch("seedsigner.decoy.boot.run_boot_decoy", return_value=True), \
             patch("seedsigner.views.view.Destination._run_view", autospec=True, side_effect=fake_run_view):
            try:
                controller.start(initial_destination=initial)
            except _StopLoop:
                pass
        return seen

    def test_seedsigner_os_shows_sd_prompt_before_home(self):
        assert self._first_view("seedsigner-os")[0] == PostUnlockRemoveSDView

    def test_desktop_goes_straight_to_home(self):
        assert self._first_view("desktop")[0] == MainMenuView

    def test_explicit_initial_destination_is_not_replaced(self):
        from seedsigner.views.tools_views import ToolsMenuView
        assert self._first_view("seedsigner-os", Destination(ToolsMenuView))[0] == ToolsMenuView
