"""A readable drum chart as MusicXML, for MuseScore and friends."""

import xml.etree.ElementTree as ET
from itertools import groupby
from pathlib import Path

from . import EngineError
from .tempo_map import PPQ

DIV = 12  # divisions per quarter: fits sixteenths (3) and eighth triplets (4)
# class: (name, staff step, octave, notehead, MIDI note)
STAFF = {"kick": ("Kick", "F", 4, None, 36), "snare": ("Snare", "C", 5, None, 38),
         "tom_high": ("High tom", "E", 5, None, 48), "tom_mid": ("Mid tom", "D", 5, None, 45),
         "tom_floor": ("Floor tom", "A", 4, None, 43), "hihat": ("Hi-hat", "G", 5, "x", 42),
         "hihat_open": ("Open hi-hat", "G", 5, "circle-x", 46),
         "crash": ("Crash", "A", 5, "x", 49), "ride": ("Ride", "F", 5, "x", 51)}
_LENGTHS = {3: ("16th", 0), 6: ("eighth", 0), 9: ("eighth", 1), 12: ("quarter", 0)}
_TRIPLET = {4: "eighth", 8: "quarter"}
_GHOST = 40


def write(path, result):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    root = build(result)
    ET.indent(root)
    Path(path).write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n' + ET.tostring(root, encoding="unicode"), encoding="utf-8")


def _measures(result):
    """(start tick, beats) for every bar from the first one in quarter notes."""
    signatures = [(s["tick"], s["numerator"]) for s in result["time_signatures"]
                  if s["denominator"] == 4]
    last = max([h["tick"] for h in result["hits"]] + [signatures[-1][0] + 1])
    measures = []
    for i, (tick, beats) in enumerate(signatures):
        stop = signatures[i + 1][0] if i + 1 < len(signatures) else last + 1
        while tick < stop:
            measures.append((tick, beats))
            tick += beats * PPQ
    return measures


def _snap(ticks):
    """Fit one beat to sixteenths or triplets, whichever is closer to the playing."""
    def fit(step):
        snapped = [round(t / PPQ * DIV / step) * step for t in ticks]
        return snapped, sum(abs(s - t / PPQ * DIV) for s, t in zip(snapped, ticks))
    straight, error = fit(3)
    triplet, triplet_error = fit(4)
    # Triplets only on clear evidence: two off-beat notes that fit much better.
    inner = {s for s in triplet if s % 12}
    if len(inner) >= 2 and triplet_error < 0.6 * error:
        return triplet
    return straight


def build(result) -> ET.Element:
    measures = _measures(result)
    origin = measures[0][0]
    if len(measures) > 2000:
        raise EngineError("This range is too long for a chart")
    # Snap beat by beat; a hit may round up into the next one.
    grid = {}
    hits = [h for h in result["hits"] if h["tick"] >= origin - PPQ // 8]
    for beat, group in groupby(hits, key=lambda h: max(h["tick"] - origin, 0) // PPQ):
        group = list(group)
        for h, pos in zip(group, _snap([max(h["tick"] - origin, 0) - beat * PPQ for h in group])):
            spot = grid.setdefault(beat * DIV + pos, {})
            if h["velocity"] > spot.get(h["class"], 0):
                spot[h["class"]] = h["velocity"]

    root = ET.Element("score-partwise", version="4.0")
    part_list = ET.SubElement(root, "part-list")
    score_part = ET.SubElement(part_list, "score-part", id="P1")
    ET.SubElement(score_part, "part-name").text = "Drums"
    for cls, (name, *_rest) in STAFF.items():
        instrument = ET.SubElement(score_part, "score-instrument", id=f"P1-{cls}")
        ET.SubElement(instrument, "instrument-name").text = name
    for cls, (*_rest, note) in STAFF.items():
        sound = ET.SubElement(score_part, "midi-instrument", id=f"P1-{cls}")
        ET.SubElement(sound, "midi-channel").text = "10"
        ET.SubElement(sound, "midi-unpitched").text = str(note + 1)

    part = ET.SubElement(root, "part", id="P1")
    marks = {}
    for s in result["sections"]:
        index = max((i for i, m in enumerate(measures) if m[0] <= s["tick"] + PPQ // 2), default=0)
        marks[index] = s["name"]
    beats_before = None
    for i, (tick, beats) in enumerate(measures):
        measure = ET.SubElement(part, "measure", number=str(i + 1))
        if i == 0 or beats != beats_before:
            attributes = ET.SubElement(measure, "attributes")
            if i == 0:
                ET.SubElement(attributes, "divisions").text = str(DIV)
            time = ET.SubElement(attributes, "time")
            ET.SubElement(time, "beats").text = str(beats)
            ET.SubElement(time, "beat-type").text = "4"
            if i == 0:
                clef = ET.SubElement(attributes, "clef")
                ET.SubElement(clef, "sign").text = "percussion"
        beats_before = beats
        if i in marks:
            _direction(measure, "rehearsal", marks[i])
        if i == 0:
            _tempo(measure, result["median_bpm"])
        start = (tick - origin) * DIV // PPQ
        if not any(start <= p < start + beats * DIV for p in grid):
            rest = ET.SubElement(measure, "note")
            ET.SubElement(rest, "rest", measure="yes")
            ET.SubElement(rest, "duration").text = str(beats * DIV)
            ET.SubElement(rest, "voice").text = "1"
            continue
        for beat in range(beats):
            _beat(measure, grid, start + beat * DIV)
    return root


def _direction(measure, kind, text):
    direction = ET.SubElement(measure, "direction", placement="above")
    ET.SubElement(ET.SubElement(direction, "direction-type"), kind).text = text


def _tempo(measure, bpm):
    direction = ET.SubElement(measure, "direction", placement="above")
    metronome = ET.SubElement(ET.SubElement(direction, "direction-type"), "metronome")
    ET.SubElement(metronome, "beat-unit").text = "quarter"
    ET.SubElement(metronome, "per-minute").text = str(round(bpm))
    ET.SubElement(direction, "sound", tempo=str(round(bpm, 2)))


def _beat(measure, grid, start):
    spots = [p for p in range(start, start + DIV) if p in grid]
    triplet = any((p - start) % 3 for p in spots)
    edges = sorted({start, *spots, start + DIV})
    groups = []
    for a, b in zip(edges, edges[1:]):
        groups.append((a, b - a))
    beamed = [g for g in groups if g[0] in grid and g[1] < DIV]
    for n, (at, length) in enumerate(groups):
        drums = sorted(grid.get(at, {}).items(), key=lambda d: _height(d[0]))
        for k, (cls, velocity) in enumerate(drums or [(None, 0)]):
            note = ET.SubElement(measure, "note")
            if k:
                ET.SubElement(note, "chord")
            if cls:
                _, step, octave, head, _ = STAFF[cls]
                place = ET.SubElement(note, "unpitched")
                ET.SubElement(place, "display-step").text = step
                ET.SubElement(place, "display-octave").text = str(octave)
            else:
                ET.SubElement(note, "rest")
            ET.SubElement(note, "duration").text = str(length)
            if cls:
                ET.SubElement(note, "instrument", id=f"P1-{cls}")
            ET.SubElement(note, "voice").text = "1"
            name, dots = (_TRIPLET[length], 0) if triplet and length < DIV else _LENGTHS[length]
            ET.SubElement(note, "type").text = name
            for _ in range(dots):
                ET.SubElement(note, "dot")
            if triplet and length < DIV:
                ratio = ET.SubElement(note, "time-modification")
                ET.SubElement(ratio, "actual-notes").text = "3"
                ET.SubElement(ratio, "normal-notes").text = "2"
            if cls:
                ET.SubElement(note, "stem").text = "up"
                if head or velocity < _GHOST:
                    ghost = {"parentheses": "yes"} if velocity < _GHOST else {}
                    ET.SubElement(note, "notehead", ghost).text = head or "normal"
                if k == 0 and len(beamed) > 1 and (at, length) in beamed and not (
                        triplet and length == 8):
                    i = beamed.index((at, length))
                    ET.SubElement(note, "beam", number="1").text = (
                        "begin" if i == 0 else "end" if i == len(beamed) - 1 else "continue")
            if triplet and k == 0 and n in (0, len(groups) - 1):
                marks = ET.SubElement(note, "notations")
                ET.SubElement(marks, "tuplet", type="start" if n == 0 else "stop")


def _height(cls):
    _, step, octave, *_ = STAFF[cls]
    return octave * 7 + "CDEFGAB".index(step)
