# PQ SeedSigner: Pi Zero v1.3 post-quantum signer with a Snake boot decoy

A stateless, air-gapped Bitcoin signing device for the **Raspberry Pi Zero (v1.3) / Pi Zero W**
SeedSigner hardware. It signs **post-quantum P2MR** transactions (stateless SHRINCS +
P-521, and their hybrids) as well as **standard Bitcoin** transactions (Legacy, Nested
SegWit, Native SegWit, Taproot, and message signing).

At power-on the device looks and plays like a handheld **Snake** game. Entering a private
sequence on the three right-hand buttons (KEY1, KEY2, KEY3) unlocks the signer. After
unlocking, a **"Please remove SD card"** screen appears; it moves on by itself when the
card is pulled out (or when you press Continue). The whole system runs from RAM, so the
card can stay out while seeds are handled.

The interface uses a **Bitcoin orange (`#FF9416`)** accent.

> **Experimental. Test with a throwaway seed first.** The P2MR signature schemes are
> drafts, the code is unreviewed, and key derivation may change. Do not use real funds
> until you have tested the flow end to end with a seed you do not care about.

## Download and flash

The prebuilt image is on the [Releases](https://github.com/umbreladam/pq-seedsigner/releases) page:
`seedsigner_os.custom-pq-snake.pi0.img.xz`, with checksums in
`seedsigner_os.custom-pq-snake.pi0.sha256`.

1. Check the download (optional but recommended):
   - Linux: `sha256sum -c seedsigner_os.custom-pq-snake.pi0.sha256`
   - macOS: `shasum -a 256 seedsigner_os.custom-pq-snake.pi0.img.xz`
   - Windows (PowerShell): `Get-FileHash .\seedsigner_os.custom-pq-snake.pi0.img.xz -Algorithm SHA256`
2. Flash it to a spare microSD card with [balenaEtcher](https://etcher.balena.io/) or
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/) (Choose OS -> *Use custom*).
   Select the `.img.xz` directly; there is no need to decompress it.
3. Put the card in the Pi Zero and power on. Snake starts. Enter the unlock sequence on
   KEY1/KEY2/KEY3, then remove the SD card when asked.

The published image contains the unlock sequence that is in the source (see below).
If you want your own sequence, change it and rebuild.

## Changing the unlock sequence

The sequence is one line in [`app/src/seedsigner/decoy/unlock.py`](app/src/seedsigner/decoy/unlock.py):

```python
DEFAULT_SEQUENCE = (KEY1, KEY2, KEY3, KEY1, KEY1, KEY2, KEY2, KEY3, KEY3)
```

Replace it with your own presses of the three right-hand buttons, for example:

```python
DEFAULT_SEQUENCE = (KEY3, KEY1, KEY3, KEY2, KEY2, KEY1)
```

Only `KEY1`, `KEY2` and `KEY3` are used. Joystick moves and the joystick press never reach
the matcher, so playing Snake cannot disturb the sequence, and it can be entered on the
title screen, during play, or on the game-over screen. A wrong press gives no feedback.
The sequence can be any length (it must not be empty). Pick something you can remember
and that is not guessable from watching someone play.

The tests in `app/tests/test_decoy_unlock.py` use the shipped sequence, so update them if
you change it and want them to pass.

After editing, rebuild the image (below) and flash the new image.

## Try it in a browser

[`preview/pq-signer-demo.html`](preview/pq-signer-demo.html) is an offline demo of the
Snake decoy, unlock and signing screens. Download it and open it in a browser; it needs
no network.

## Repository layout

| Path | What it is |
|---|---|
| `app/` | The SeedSigner app, from the `custom-pq-snake` branch (commit `e2ac3c1`) of the P2MR prototype app. The Snake decoy, unlock matcher and SD card prompt are in `app/src/seedsigner/decoy/`. |
| `native/`, `p2mr/` | The P2MR signer in C (with GPU SHRINCS for the Pi Zero) and its Python package, from the P2MR prototype. |
| `firmware/` | The P2MR prototype's patches to the LVGL screens and bindings. |
| `scripts/` | Build scripts from the P2MR prototype. |
| `patches/` | This fork's extra patches: Bitcoin orange LVGL accent, and `/dev/vcio` in the production `pi0` kernel. |
| `preview/` | The offline HTML demo. |
| `README-p2mr-prototype.md` | The P2MR prototype's own README (signature options, addresses, tests). |

## Building the image yourself

This produces the production (non-dev) `pi0` image: no SSH, no Wi-Fi, root filesystem in
RAM. You need Linux with Docker, git and rsync, and plenty of disk space. A full
Buildroot build takes a long time.

```bash
git clone https://github.com/umbreladam/pq-seedsigner.git
cd pq-seedsigner

# 1. Fetch dependencies (app/ is already included, so make_app.sh leaves it alone)
scripts/fetch_builder.sh
scripts/fetch_deps.sh

# 2. Optional: set your own unlock sequence in app/src/seedsigner/decoy/unlock.py

# 3. Build the Pi Zero signer library and the LVGL display module
scripts/build_pi.sh

# 4. Bitcoin orange accent in the native LVGL screens, then rebuild the display module
git -C build/pi/seedsigner-lvgl-screens apply "$PWD/patches/lvgl-bitcoin-orange.patch"
scripts/build_pi.sh display

# 5. Get seedsigner-os and the language packs (this script builds a dev image; that is fine)
scripts/build_pi_image.sh

# 6. Production kernel: enable /dev/vcio for GPU SHRINCS
git -C build/pi-image/seedsigner-os apply "$PWD/patches/seedsigner-os-pi0-vcio.patch"

# 7. Stage this fork's app into the OS overlay
scripts/stage_pi.sh build/pi-image/seedsigner-os/opt/rootfs-overlay/opt/src
cp -a build/pi-image/lang-packs build/pi-image/seedsigner-os/opt/rootfs-overlay/opt/src/

# 8. Build the production pi0 image from scratch
cd build/pi-image/seedsigner-os
docker compose build
docker compose run --rm -T build-images --pi0 --skip-repo
ls images/
```

The result is `images/seedsigner_os.<branch>.pi0.img`. Check that the kernel has
`/dev/vcio` (`grep BCM_VCIO output/build/linux-custom/.config` should show
`CONFIG_BCM_VCIO=y`).

## Air-gapped properties of the released image

- One FAT32 boot partition; the root filesystem is an initramfs built into the kernel, so
  the system runs entirely in RAM.
- No SSH server (no Dropbear or OpenSSH) and no Wi-Fi tools (no wpa_supplicant).
- `CONFIG_BCM_VCIO=y`, so `/dev/vcio` is available for GPU-accelerated SHRINCS signing.

## Credits and licence

- Based on [SeedSigner](https://github.com/SeedSigner/seedsigner) (MIT).
- Based on the P2MR prototype by
  [kdmukAI-bot/seedsigner-p2mr-prototype](https://github.com/kdmukAI-bot/seedsigner-p2mr-prototype) (MIT),
  whose app is the `p2mr-prototype` branch of
  [kdmukAI-bot/seedsigner](https://github.com/kdmukAI-bot/seedsigner).
- SeedSigner OS: [kdmukAI-bot/seedsigner-os](https://github.com/kdmukAI-bot/seedsigner-os).

Licensed under the MIT License; see [LICENSE](LICENSE) and [app/LICENSE.md](app/LICENSE.md).
