# Jasper Lake ES8336 Audio Fix

Fix analog audio (headphone jack) on Intel Jasper Lake boards with ESS ES8336 codec running Ubuntu 22.04.

## The Problem

Ubuntu 22.04 ships `firmware-sof-signed` (SOF v2.0) which is **missing the topology file** `sof-jsl-es8336-ssp0.tplg`. Without it the Sound Open Firmware driver fails to bind, and you get no analog audio — the device shows up, volume controls work, but nothing comes out of the headphone jack.

Even after adding the topology, the DAPM path `DAC → Headphone Mixer → Headphone amp` is left OFF by default, and the UCM profile that would enable it doesn't load on the shipped `alsa-lib 1.2.6.1`.

## What This Fixes

1. **Missing topology** — installs matching SOF v2.2.5 firmware + all 9 JSL ES8336 topology variants
2. **Dead DAPM path** — runtime script enables the headphone mixer path on every login via a systemd user service
3. **UCM profile** — installed for forward compatibility (harmless on older alsa-lib)

## Quick Install

```bash
git clone https://github.com/pmus/es8336-audio.git
cd es8336-audio
sudo python3 install.py
```

That's it. Sound should work at next login (or immediately if PulseAudio is already running).

## Options

| Flag | Effect |
|------|--------|
| `--force` | Skip hardware detection — install on any machine |
| `--apply` | Re-apply runtime fix only (used by the .deb postinst) |

### .deb Package

```bash
sudo dpkg -i jasperlake-es8336-audio-fix_1.0_all.deb
```

## Uninstall

```bash
# Remove installed files
sudo rm -f /lib/firmware/intel/sof/sof-jsl.{ri,ldc}
sudo rm -f /lib/firmware/intel/sof/intel-signed/sof-jsl.ri
sudo rm -f /lib/firmware/intel/sof-tplg/sof-jsl-es8336-*.tplg
sudo rm -rf /usr/share/alsa/ucm2/Intel/sof-essx8336
sudo rm -f /usr/local/bin/essx8336-audio-fix.sh
sudo rm -f /usr/lib/systemd/user/essx8336-audio-fix.service

# Remove user service symlink
rm -f ~/.config/systemd/user/default.target.wants/essx8336-audio-fix.service

# Rebuild initramfs
sudo update-initramfs -u
```

## How It Works

```
┌─────────────────────────────────────────────────────────────┐
│  Boot: SOF driver loads firmware → finds topology → binds   │
│        to ES8336 codec → ALSA card appears                  │
│                                                             │
│  Login: systemd user service runs fix script                │
│         ├── amixer: enable DAPM path (Headphone, DAC, etc.) │
│         └── pactl:  set port to analog-output-headphones    │
└─────────────────────────────────────────────────────────────┘
```

The fix script retries for 20 seconds (card/PulseAudio may appear late) and is a safe no-op on hardware without this codec.

## Tested On

- Intel Celeron N5095A (Jasper Lake)
- Ubuntu 22.04.5 LTS (kernel 6.8.0-90-generic)

## Technical Details

| Component | Ubuntu 22.04 | This fix |
|-----------|-------------|----------|
| SOF firmware | v2.0 | v2.2.5 |
| Topology | **missing** | 9 files (ssp0/1/2 × mono/stereo/dmic2ch/dmic4ch) |
| UCM profile | none | `sof-essx8336` (HiFi + HDMI) |
| DAPM path | OFF | enabled at login |

SOF driver auto-detects hardware via NHLT/ACPI — no hardcoded kernel parameters needed. Moving the image to different hardware works without changes.

## License

Public domain. Use however you want.
