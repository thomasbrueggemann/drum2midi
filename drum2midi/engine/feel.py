"""How a drummer places and weighs each hit, as a template for other MIDI."""

from collections import defaultdict

import mido
import numpy as np

from . import EngineError, bars
from .tempo_map import PPQ

# Any General MIDI drum note -> our class, for files that didn't come from here.
GM_CLASSES = {35: "kick", 36: "kick", 37: "snare", 38: "snare", 39: "snare", 40: "snare",
              41: "tom_floor", 43: "tom_floor", 45: "tom_mid", 47: "tom_mid",
              48: "tom_high", 50: "tom_high", 42: "hihat", 44: "hihat", 46: "hihat_open",
              49: "crash", 52: "crash", 55: "crash", 57: "crash",
              51: "ride", 53: "ride", 59: "ride"}


def measure(results: list, name="Feel") -> dict:
    """Learn a template from one or more rendered songs.

    Offsets are in milliseconds against the tracked beat: negative is ahead of
    it, positive behind.
    """
    groups, metres = defaultdict(list), defaultdict(int)
    for result in results:
        for bar in bars.cut(result):
            metres[bar.beats] += 1
            tick_ms = 60000 / bar.bpm / PPQ
            for h in bar.hits:
                groups[h["class"], h["step"]].append((h["offset"] * tick_ms, h["velocity"]))
    if not groups:
        raise EngineError("No complete bars to measure")
    classes = defaultdict(dict)
    for (cls, step), values in groups.items():
        offsets, velocities = np.array(values).T
        classes[cls][str(step)] = {
            "offset_ms": round(float(np.median(offsets)), 2),
            "spread_ms": round(float(np.median(np.abs(offsets - np.median(offsets))) * 1.48), 2),
            "velocity": round(float(np.median(velocities)), 1),
            "velocity_spread": round(float(np.std(velocities)), 1),
            "count": len(values)}
    return {"type": "drum2midi-feel", "name": name,
            "beats_per_bar": max(metres, key=metres.get),
            "steps_per_beat": bars.STEPS_PER_BEAT, "bars": sum(metres.values()),
            "classes": {c: dict(sorted(s.items(), key=lambda i: int(i[0])))
                        for c, s in sorted(classes.items())}}


def check(template) -> dict:
    if not isinstance(template, dict) or template.get("type") != "drum2midi-feel":
        raise EngineError("That file is not a feel template")
    return template


def _lookup(template, cls, step):
    """The template cell for a hit, or the closest thing he did play."""
    steps = template["classes"].get(cls) or template["classes"].get(cls.split("_")[0])
    if not steps:
        return None
    cell = steps.get(str(step))
    if cell and cell["count"] >= 3:
        return cell
    # Same place within any beat, then everything this drum did.
    same = [c for s, c in steps.items() if int(s) % bars.STEPS_PER_BEAT == step % bars.STEPS_PER_BEAT]
    pool = same or list(steps.values())
    weight = np.array([c["count"] for c in pool], dtype=float)
    return {k: float(np.average([c[k] for c in pool], weights=weight))
            for k in ("offset_ms", "spread_ms", "velocity", "velocity_spread")}


def apply(template: dict, midi_in, midi_out, amount=1.0, seed=0) -> int:
    """Give another MIDI file this feel. Returns how many notes changed.

    Notes are pulled onto the sixteenth grid and then placed and weighed the way
    the template says. `amount` blends between the original and the full feel.
    """
    check(template)
    try:
        source = mido.MidiFile(midi_in, charset="utf-8")
    except (OSError, EOFError, ValueError) as err:
        raise EngineError(f"Can't read {midi_in}: {err}") from err
    rng = np.random.default_rng(seed)
    ppq = source.ticks_per_beat
    step = ppq / bars.STEPS_PER_BEAT
    tempos, metres = [(0, 500000)], [(0, 4, 4)]
    for track in source.tracks:
        now = 0
        for msg in track:
            now += msg.time
            if msg.type == "set_tempo":
                tempos.append((now, msg.tempo))
            elif msg.type == "time_signature":
                metres.append((now, msg.numerator, msg.denominator))
    tempos.sort(key=lambda t: t[0])
    metres.sort(key=lambda m: m[0])

    changed = 0
    for track in source.tracks:
        now, events, sounding = 0, [], defaultdict(list)
        for msg in track:
            now += msg.time
            tick = now
            if msg.type == "note_on" and msg.velocity > 0:
                cell = None
                if msg.channel == 9 and msg.note in GM_CLASSES:
                    bar_start, num, den = [m for m in metres if m[0] <= now + step / 2][-1]
                    length = num * ppq * 4 / den
                    nearest = round((now - bar_start) / step)
                    position = int(nearest % max(round(length / step), 1))
                    cell = _lookup(template, GM_CLASSES[msg.note], position)
                if cell:
                    us = [t for t in tempos if t[0] <= now][-1][1]
                    ms = rng.normal(cell["offset_ms"], cell["spread_ms"] / 2)
                    target = bar_start + nearest * step + ms * 1000 / us * ppq
                    tick = max(round(now + (target - now) * amount), 0)
                    weight = rng.normal(cell["velocity"], cell["velocity_spread"] / 3)
                    msg = msg.copy(velocity=int(np.clip(
                        round(msg.velocity + (weight - msg.velocity) * amount), 1, 127)))
                    changed += 1
                sounding[msg.channel, msg.note].append(tick - now)
            elif msg.type in ("note_off", "note_on") and sounding[msg.channel, msg.note]:
                # The end moves along with its start.
                tick = max(now + sounding[msg.channel, msg.note].pop(0), 0)
            events.append((tick, msg))
        end = max(t for t, _ in events) if events else 0
        order = {"note_off": 0, "end_of_track": 2}
        events = [(end if m.type == "end_of_track" else t, m) for t, m in events]
        events.sort(key=lambda e: (e[0], order.get(e[1].type, 1)))
        track.clear()
        now = 0
        for tick, msg in events:
            track.append(msg.copy(time=tick - now))
            now = tick
    if not changed:
        raise EngineError("No General MIDI drum notes on channel 10 in that file")
    source.save(midi_out)
    return changed
