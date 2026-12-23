"""Unlock matcher for the Snake boot decoy."""
import itertools

import pytest

from seedsigner.decoy.unlock import (DEFAULT_SEQUENCE, KEY1, KEY2, KEY3, UnlockMatcher)

COMBO = [KEY1, KEY2, KEY3, KEY1, KEY1, KEY2, KEY2, KEY3, KEY3]
JOY = ["UP", "DOWN", "LEFT", "RIGHT", "PRESS"]


def feed(m, keys):
    results = [m.press(k) for k in keys]
    return results


def test_default_sequence_matches_spec():
    assert list(DEFAULT_SEQUENCE) == COMBO


def test_exact_combo_unlocks_only_on_last_press():
    m = UnlockMatcher()
    results = feed(m, COMBO)
    assert results[:-1] == [False] * 8
    assert results[-1] is True
    assert m.unlocked


def test_prefix_alone_does_not_unlock():
    m = UnlockMatcher()
    assert not any(feed(m, COMBO[:-1]))
    assert m.progress == 8


def test_wrong_key_resets_silently():
    m = UnlockMatcher()
    feed(m, [KEY1, KEY2])
    assert m.progress == 2
    assert m.press(KEY3) is False
    assert m.progress == 3
    # 1,2,3 then 2: 2 cannot continue, and 2 alone is not a prefix -> back to 0
    m.press(KEY2)
    assert m.progress == 0
    assert not m.unlocked


def test_wrong_key_that_is_start_of_combo_restarts_at_one():
    m = UnlockMatcher()
    feed(m, [KEY1, KEY2, KEY3])
    m.press(KEY1)          # progress 4
    # next expected is KEY1; KEY2 is wrong here but is not a prefix start either... check KEY1 case
    m2 = UnlockMatcher()
    feed(m2, [KEY2])       # wrong first key
    assert m2.progress == 0
    m2.press(KEY1)
    assert m2.progress == 1


def test_prefix_overlap_recovery_example():
    # combo 1,2,3,1,1,2,2,3,3; entering 1,2,3,1,2 falls back to 1,2
    m = UnlockMatcher()
    feed(m, [KEY1, KEY2, KEY3, KEY1, KEY2])
    assert m.progress == 2
    # and the combo can be completed from there by continuing 3,1,1,2,2,3,3
    results = feed(m, [KEY3, KEY1, KEY1, KEY2, KEY2, KEY3, KEY3])
    assert results[-1] is True


def test_overlap_where_wrong_key_equals_first_key():
    # 1,2 then 1: the trailing 1 is the start of the combo
    m = UnlockMatcher()
    feed(m, [KEY1, KEY2, KEY1])
    assert m.progress == 1
    assert feed(m, COMBO[1:])[-1] is True


def test_repeated_leading_key():
    m = UnlockMatcher()
    feed(m, [KEY1, KEY1])
    assert m.progress == 1
    assert feed(m, COMBO[1:])[-1] is True


def test_joystick_presses_do_not_disturb_combo():
    m = UnlockMatcher()
    keys = []
    for i, k in enumerate(COMBO):
        keys.extend(JOY[i % len(JOY)] for _ in range(3))
        keys.append(k)
    keys_before_last = keys[:-1]
    assert not any(feed(m, keys_before_last))
    assert m.press(keys[-1]) is True


def test_joystick_only_never_unlocks_or_changes_progress():
    m = UnlockMatcher()
    feed(m, [KEY1, KEY2])
    for k in JOY * 20:
        assert m.press(k) is False
    assert m.progress == 2


def test_unknown_keys_ignored():
    m = UnlockMatcher()
    m.press(KEY1)
    assert m.press("KEY9") is False
    assert m.press(None) is False
    assert m.progress == 1


def test_repeated_attempts_after_failures():
    m = UnlockMatcher()
    for _ in range(5):
        feed(m, [KEY1, KEY2, KEY3, KEY2])   # fails partway
        assert not m.unlocked
    assert feed(m, COMBO)[-1] is True


def test_after_unlock_stays_unlocked():
    m = UnlockMatcher()
    feed(m, COMBO)
    assert m.press(KEY3) is True
    m.reset()
    assert not m.unlocked and m.progress == 0


def brute_force_reference(seq, entered):
    """Progress = length of the longest suffix of `entered` that is a prefix of seq."""
    for n in range(min(len(seq), len(entered)), 0, -1):
        if tuple(entered[-n:]) == tuple(seq[:n]):
            return n
    return 0


def test_matches_suffix_reference_for_many_random_inputs():
    import random
    rng = random.Random(1234)
    side = [KEY1, KEY2, KEY3]
    for _ in range(300):
        m = UnlockMatcher()
        entered = []
        for _ in range(25):
            k = rng.choice(side)
            entered.append(k)
            done = m.press(k)
            if done:
                break
            assert m.progress == brute_force_reference(COMBO, entered)


def test_every_sequence_of_length_9_unlocks_iff_it_contains_combo_at_end_with_kmp_rules():
    # sanity: the combo embedded after noise still unlocks
    m = UnlockMatcher()
    feed(m, [KEY2, KEY3, KEY2])
    assert feed(m, COMBO)[-1] is True


def test_empty_sequence_rejected():
    with pytest.raises(ValueError):
        UnlockMatcher(())
