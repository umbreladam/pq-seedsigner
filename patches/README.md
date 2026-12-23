# Patches for reproducing the Pi Zero v1.3 image

The P2MR prototype's own changes to the LVGL screens and bindings are already in
`firmware/builder.patch` and `firmware/raspi-lvgl.patch`, which `scripts/build_pi.sh`
applies. The two patches here are the extra changes this fork needs.

| Patch | Apply to | Base commit | What it does |
|---|---|---|---|
| `lvgl-bitcoin-orange.patch` | `build/pi/seedsigner-lvgl-screens` (after `scripts/build_pi.sh` has applied the prototype's screens patch) | `ec4ef60` | Sets the native LVGL `ACCENT_COLOR` to Bitcoin orange `0xff9416` (was `0xff9f0a`). The Python side is already changed in `app/src/seedsigner/gui/constants.py`. |
| `seedsigner-os-pi0-vcio.patch` | `build/pi-image/seedsigner-os` | `ae9288f` | Turns on `CONFIG_BRCM_CHAR_DRIVERS=y` and `CONFIG_BCM_VCIO=y` in the production `pi0` kernel config (and the `pi0-dev` fragment), so `/dev/vcio` exists and SHRINCS signing can run on the Pi's GPU. |

See the "Building the image yourself" section of the top-level README.
