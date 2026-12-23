""""Please remove SD card" prompt shown right after the Snake boot decoy unlocks.

SeedSigner OS runs entirely from RAM (the root filesystem is an initramfs built into the
kernel), so the microSD card can be removed once the device has booted. This prompt asks
the owner to do that before any seed is handled.

Flow (Pi only, after the decoy and before MainMenuView):
  * card already removed -> brief "SD card removed" confirmation, then Home;
  * card still inserted  -> "Please remove SD card" screen. It moves on by itself as soon
    as the card is removed (MicroSD detection), or when any button is pressed. The button
    is a fallback so nobody gets stuck if detection behaves differently on some hardware.

Card detection uses MicroSD.is_inserted (on SeedSigner OS: is /mnt/microsd mounted).
"""
import logging
import time

from seedsigner.compat.l10n import gettext as _

logger = logging.getLogger(__name__)

REMOVED = "removed"
BUTTON = "button"

CONFIRM_SECONDS = 1.5     # how long "SD card removed" stays up when the card is already out
POLL_SECONDS = 0.1


def card_inserted() -> bool:
    from seedsigner.hardware.microsd import MicroSD
    try:
        return bool(MicroSD.get_instance().is_inserted)
    except Exception as e:  # detection failure must not block the owner
        logger.warning("SD card detection failed: %s", e)
        return False


def prompt_plan(inserted: bool) -> str:
    """Which screen to show: 'confirm' (already removed) or 'prompt' (still inserted)."""
    return "prompt" if inserted else "confirm"


def wait_for_removal_or_button(lv, is_inserted=card_inserted, sleep=time.sleep,
                              poll_seconds=POLL_SECONDS) -> str:
    """Polls until the card is removed or a button/screen result arrives."""
    while True:
        if not is_inserted():
            return REMOVED
        if lv.poll_for_result() is not None:
            return BUTTON
        sleep(poll_seconds)


def _show_status(lv, runner, **attrs):
    cfg = runner._assemble_cfg(attrs)
    lv.clear_result_queue()
    lv.large_icon_status_screen(cfg)


def run_sd_prompt() -> str:
    """Shows the prompt. Returns 'confirm', 'removed' or 'button' (what ended it)."""
    from seedsigner.gui import lvgl_screen_runner as runner
    from seedsigner.gui.constants import GUIConstants, SeedSignerIconConstants, StatusType
    from seedsigner.views.view import ButtonOption

    try:
        runner.ensure_lvgl_runtime()
        lv = runner._lv
    except Exception as e:
        logger.warning("SD card prompt skipped, LVGL unavailable: %s", e)
        return "skipped"

    if prompt_plan(card_inserted()) == "confirm":
        _show_status(
            lv, runner,
            status_type=StatusType.SUCCESS,
            title=_("SD card removed"),
            text=_("Ready. The signing software is running from memory."),
            show_back_button=False,
            allow_screensaver=False,
        )
        time.sleep(CONFIRM_SECONDS)
        return "confirm"

    _show_status(
        lv, runner,
        status_type=StatusType.CUSTOM,
        icon=SeedSignerIconConstants.MICROSD,
        icon_color=GUIConstants.WARNING_COLOR,
        title=_("Please remove SD card"),
        text=_("The signing software is loaded in memory. Remove the microSD card before handling seeds."),
        button_data=[ButtonOption("Continue")],
        show_back_button=False,
        warning_edges=True,
        allow_screensaver=False,
    )
    outcome = wait_for_removal_or_button(lv)
    if outcome == REMOVED:
        _show_status(
            lv, runner,
            status_type=StatusType.SUCCESS,
            title=_("SD card removed"),
            text=_("Ready. The signing software is running from memory."),
            show_back_button=False,
            allow_screensaver=False,
        )
        time.sleep(CONFIRM_SECONDS)
    return outcome


from seedsigner.views.view import Destination, MainMenuView, View  # noqa: E402


class PostUnlockRemoveSDView(View):
    """Controller destination: shows the SD prompt once, then goes to Home."""
    def run(self):
        run_sd_prompt()
        return Destination(MainMenuView, clear_history=True)
