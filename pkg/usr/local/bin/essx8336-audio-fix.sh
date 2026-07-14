#!/bin/bash
# Enable ES8336 headphone output on Intel Jasper Lake (card sof-essx8336).
# Works around the missing/non-loading UCM profile on Ubuntu 22.04
# (alsa-lib 1.2.6.1): the DAPM path DAC -> Headphone Mixer -> Headphone amp
# is left OFF by default, so no analog audio reaches the jack.
#
# Safe no-op on other hardware: ES8336-specific ALSA controls and the PA port
# simply won't exist there, and every command is failure-tolerant.

# Locate the ES8336 card by id (handles card index != 0).
CARD=""
for c in /proc/asound/card*/id; do
    if [ "$(cat "$c" 2>/dev/null)" = "sofessx8336" ]; then
        CARD="${c#/proc/asound/card}"
        CARD="${CARD%/id}"
        break
    fi
done
[ -z "$CARD" ] && CARD=0

# 1) Enable the ALSA DAPM path once the card exists (retry, may appear late).
for attempt in $(seq 1 20); do
    if amixer -c"$CARD" sget 'Headphone' >/dev/null 2>&1; then
        amixer -c"$CARD" sset 'Headphone' 100% on               >/dev/null 2>&1
        amixer -c"$CARD" sset 'Left Headphone Mixer Left DAC' on  >/dev/null 2>&1
        amixer -c"$CARD" sset 'Right Headphone Mixer Right DAC' on >/dev/null 2>&1
        amixer -c"$CARD" sset 'Headphone Mixer' 100%              >/dev/null 2>&1
        amixer -c"$CARD" sset 'DAC' 100%                          >/dev/null 2>&1
        amixer -c"$CARD" sset 'Speaker' on                        >/dev/null 2>&1
        break
    fi
    sleep 1
done

# 2) Point PulseAudio at the Headphones port once the sink is up.
for attempt in $(seq 1 20); do
    SINK=$(pactl list short sinks 2>/dev/null | awk '/essx8336/ {print $2; exit}')
    if [ -n "$SINK" ]; then
        pactl set-sink-port "$SINK" analog-output-headphones >/dev/null 2>&1 || true
        break
    fi
    sleep 1
done

exit 0
