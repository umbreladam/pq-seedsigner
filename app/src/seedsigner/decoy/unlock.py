"""Sequential unlock matcher for the side buttons KEY1, KEY2, KEY3.

The combo is a sequence of side-button presses. Only side-button presses are fed to the
matcher; joystick directions and the joystick press never reach it, so steering the snake
cannot disturb or reset the combo. The combo can therefore be entered at any time: on the
title screen, during play, or on the game-over screen.

A press that does not continue the current progress does not simply reset to zero. The
matcher falls back to the longest suffix of what has been entered so far (including the
new press) that is also a prefix of the combo, the same idea as the KMP failure function.
For the combo 1,2,3,1,1,2,2,3,3:
  - after 1,2,3,1 the press 2 gives 1,2 (the trailing 1,2 is a prefix of the combo);
  - after 1 the press 3 gives nothing;
  - a wrong press never gives any visible or audible feedback.
"""

KEY1 = "KEY1"
KEY2 = "KEY2"
KEY3 = "KEY3"
SIDE_KEYS = (KEY1, KEY2, KEY3)

DEFAULT_SEQUENCE = (KEY1, KEY2, KEY3, KEY1, KEY1, KEY2, KEY2, KEY3, KEY3)


class UnlockMatcher:
    def __init__(self, sequence=DEFAULT_SEQUENCE):
        self.sequence = tuple(sequence)
        if not self.sequence:
            raise ValueError("unlock sequence must not be empty")
        self.progress = 0
        self.unlocked = False
        self._failure = self._build_failure(self.sequence)

    @staticmethod
    def _build_failure(seq):
        """failure[i] = length of the longest proper prefix of seq[:i+1] that is also its suffix."""
        failure = [0] * len(seq)
        k = 0
        for i in range(1, len(seq)):
            while k > 0 and seq[i] != seq[k]:
                k = failure[k - 1]
            if seq[i] == seq[k]:
                k += 1
            failure[i] = k
        return failure

    def reset(self):
        self.progress = 0
        self.unlocked = False

    def press(self, key) -> bool:
        """Feed one key event. Returns True once the combo has been completed.

        Keys other than KEY1/KEY2/KEY3 (joystick directions, joystick press) are ignored
        and leave the progress unchanged. After unlocking, further presses are ignored.
        """
        if self.unlocked:
            return True
        if key not in SIDE_KEYS:
            return False

        seq = self.sequence
        k = self.progress
        while k > 0 and key != seq[k]:
            k = self._failure[k - 1]
        if key == seq[k]:
            k += 1
        self.progress = k
        if k == len(seq):
            self.unlocked = True
            self.progress = 0
        return self.unlocked
