#!/usr/bin/env python3
"""
Jasper Lake + ES8336 (sof-essx8336) audio fix installer.

Problem
-------
On Ubuntu 22.04 the `firmware-sof-signed` package (SOF v2.0) ships firmware
for the Intel Jasper Lake audio controller but is MISSING the topology file
`sof-jsl-es8336-ssp0.tplg`. Without it the SOF driver fails to bind and there
is no analog audio. Even after adding the matching v2.2.5 topology+firmware,
the ES8336 DAPM path DAC -> Headphone Mixer -> Headphone amp is left OFF by
default, and the UCM profile that would enable it does not load on the
shipped alsa-lib 1.2.6.1. Result: device visible, volume controllable, but
no sound from the jack.

Fix
---
1. Install SOF v2.2.5 firmware (.ri/.ldc) + the JSL ES8336 topology files
   (matching versions -> no ABI mismatch).
2. Install the ES8336 UCM profile (harmless even if not parsed by old alsa-lib).
3. Install a oneshot script that enables the ALSA headphone path and switches
   PulseAudio to the Headphones port, run on every user login via a systemd
   user service (UCM-independent, reliable).

The script is idempotent and a safe no-op on hardware without this codec.

Usage
-----
    sudo python3 install.py            # detect + apply
    sudo python3 install.py --force    # skip hardware detection
    sudo python3 install.py --apply    # re-apply only (used by .deb postinst)
"""

import os
import sys
import pwd
import shutil
import subprocess
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

FW_DEST = "/lib/firmware/intel/sof"
FW_SIGNED_DEST = "/lib/firmware/intel/sof/intel-signed"
TPL_DEST = "/lib/firmware/intel/sof-tplg"
UCM_DEST = "/usr/share/alsa/ucm2/Intel/sof-essx8336"
SCRIPT_DEST = "/usr/local/bin/essx8336-audio-fix.sh"
SERVICE_SRC = os.path.join(DATA, "essx8336-audio-fix.service")
SERVICE_DEST = "/usr/lib/systemd/user/essx8336-audio-fix.service"
SERVICE_NAME = "essx8336-audio-fix.service"


def log(msg):
    print(f"[es8336-fix] {msg}")


def run(cmd, check=True, capture=True, env=None):
    log("+ " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=capture, text=True, env=env)
    if check and r.returncode != 0:
        log(f"  WARNING: command exited {r.returncode}")
        if capture and r.stderr:
            log("  " + r.stderr.strip().splitlines()[0] if r.stderr.strip() else "")
    return r


def detect_es8336():
    """Best-effort detection of Jasper Lake + ES8336. Returns True if found."""
    # 1) lspci: Jasper Lake HD Audio controller
    try:
        out = subprocess.run(["lspci", "-d", "8086::0401"],
                             capture_output=True, text=True).stdout
        if "Jasper Lake" in out:
            return True
    except Exception:
        pass
    # 2) aplay: sof-essx8336 card present
    try:
        out = subprocess.run(["aplay", "-l"],
                             capture_output=True, text=True).stdout
        if "sofessx8336" in out or "sof-essx8336" in out:
            return True
    except Exception:
        pass
    # 3) sysfs: ES8336 codec device
    for root, _, _ in os.walk("/sys"):
        if "ESSX8336" in root or "essx8336" in root:
            return True
    return False


def copy_tree(src_sub, dst, glob="*"):
    src = os.path.join(DATA, src_sub)
    if not os.path.isdir(src):
        log(f"source dir missing: {src}")
        return
    os.makedirs(dst, exist_ok=True)
    count = 0
    for name in os.listdir(src):
        if glob != "*" and not name.endswith(glob.replace("*", "")):
            continue
        s = os.path.join(src, name)
        if os.path.isfile(s):
            shutil.copy2(s, os.path.join(dst, name))
            count += 1
    log(f"copied {count} file(s) -> {dst}")


def install_firmware():
    # .ldc -> FW_DEST ; .ri -> FW_SIGNED_DEST (symlink target)
    run(["mkdir", "-p", FW_DEST, FW_SIGNED_DEST])
    shutil.copy2(os.path.join(DATA, "firmware", "sof-jsl.ldc"),
                 os.path.join(FW_DEST, "sof-jsl.ldc"))
    shutil.copy2(os.path.join(DATA, "firmware", "sof-jsl.ri"),
                 os.path.join(FW_SIGNED_DEST, "sof-jsl.ri"))
    log("firmware v2.2.5 installed")


def install_topology():
    copy_tree("topology", TPL_DEST)


def install_ucm():
    copy_tree("ucm", UCM_DEST)


def install_runtime():
    shutil.copy2(os.path.join(DATA, "essx8336-audio-fix.sh"), SCRIPT_DEST)
    os.chmod(SCRIPT_DEST, 0o755)
    shutil.copy2(SERVICE_SRC, SERVICE_DEST)
    os.chmod(SERVICE_DEST, 0o644)
    log(f"runtime script -> {SCRIPT_DEST}")
    log(f"user service   -> {SERVICE_DEST}")


def target_users():
    """Return list of (uid, home) for users to enable the service for."""
    users = []
    # Prefer SUDO_USER (the human who invoked sudo)
    su = os.environ.get("SUDO_USER")
    if su:
        try:
            pw = pwd.getpwnam(su)
            users.append((pw.pw_uid, pw.pw_dir))
        except KeyError:
            pass
    # Fallback: first user with a graphical session, else UID 1000
    if not users:
        try:
            out = subprocess.run(["who"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if "(:0)" in line or "tty" not in line:
                    name = line.split()[0]
                    try:
                        pw = pwd.getpwnam(name)
                        if 1000 <= pw.pw_uid < 65534:
                            users.append((pw.pw_uid, pw.pw_dir))
                            break
                    except KeyError:
                        pass
        except Exception:
            pass
    if not users:
        try:
            pw = pwd.getpwuid(1000)
            users.append((1000, pw.pw_dir))
        except KeyError:
            pass
    return users


def enable_user_service():
    users = target_users()
    if not users:
        log("no target user found; skipping service enable")
        return
    for uid, home in users:
        want = os.path.join(home, ".config/systemd/user/default.target.wants")
        os.makedirs(want, exist_ok=True)
        link = os.path.join(want, SERVICE_NAME)
        if not os.path.lexists(link):
            os.symlink(SERVICE_DEST, link)
            log(f"enabled service for uid={uid} (symlink)")
        # Best-effort proper enable if the user bus is up
        env = dict(os.environ)
        env["XDG_RUNTIME_DIR"] = f"/run/user/{uid}"
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path=/run/user/{uid}/bus"
        run(["systemctl", "--user", "enable", SERVICE_NAME],
            check=False, capture=True, env=env)


def update_initramfs():
    run(["update-initramfs", "-u"], check=False)


def apply_now():
    # Run the runtime fix (ALSA path + PA port). Card/PA may not be up yet;
    # the script retries, but during a headless install it simply no-ops.
    run([SCRIPT_DEST], check=False)
    # Persist ALSA mixer state
    run(["alsactl", "store"], check=False)


def main():
    ap = argparse.ArgumentParser(description="Jasper Lake ES8336 audio fix")
    ap.add_argument("--force", action="store_true",
                    help="skip hardware detection")
    ap.add_argument("--apply", action="store_true",
                    help="only (re)apply runtime fix + initramfs (for .deb postinst)")
    args = ap.parse_args()

    if os.geteuid() != 0:
        log("not root; re-execing with sudo")
        os.execvp("sudo", ["sudo", sys.executable] + sys.argv)

    if not args.force and not detect_es8336():
        log("ES8336/Jasper Lake hardware NOT detected.")
        log("Pass --force to install anyway (e.g. on a yet-unprobed image).")
        sys.exit(0)

    log("ES8336/Jasper Lake detected (or --force) -> installing")

    install_firmware()
    install_topology()
    install_ucm()
    if not args.apply:
        install_runtime()
        enable_user_service()
    update_initramfs()
    apply_now()

    log("DONE. Sound should work at next login / immediately if session is up.")
    log("Revert/remove: purge this package, or delete the user service + files.")


if __name__ == "__main__":
    main()
