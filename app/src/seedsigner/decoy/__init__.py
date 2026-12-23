"""Boot-time decoy: a plain Snake game shown before the signer UI.

The game logic (snake.py) and the unlock matcher (unlock.py) are pure Python with no
hardware imports, so they run and are tested on any desktop. boot.py wires them to the
Pi's display and buttons.
"""
