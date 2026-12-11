# Adapted from HERA’s EyeLink reader (Shane Lindsay).
"""Read EyeLink ASC exports, retaining sample clocks, eyes, status and native events.

EyeLink declares sample field layout with SAMPLES and START records. Missing
pupil and coordinate tokens are null (a literal zero remains zero). All other
records, including START, END and event-start markers, are retained in messages.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import BinaryIO

import pyarrow as pa

NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
MISSING = {".", "NA", "nan", "NaN"}
END_EVENTS = {"EFIX": "fixation", "ESACC": "saccade", "EBLINK": "blink"}
START_EVENTS = {"SFIX", "SSACC", "SBLINK"}


def number(token):
    if token in MISSING:
        return None
    return int(token) if token.lstrip("+-").isdigit() else float(token)


def eyes(tokens):
    return [e for mark, e in (("LEFT", "left"), ("RIGHT", "right")) if mark in tokens]


def event_record(parts, trial, block, line_no, raw):
    kind = END_EVENTS[parts[0]]
    result = dict(
        event_kind=kind, eye={"L": "left", "R": "right"}[parts[1]],
        start_timestamp=number(parts[2]), end_timestamp=number(parts[3]),
        duration_ms=number(parts[4]), trial_occurrence=trial,
        recording_block=block, source_line=line_no, raw_line=raw,
    )
    if kind == "fixation":
        result.update(x_start=number(parts[5]), y_start=number(parts[6]),
                      pupil_mean=number(parts[7]))
        suffix = 8
    elif kind == "saccade":
        for key, value in zip(("x_start", "y_start", "x_end", "y_end",
                               "amplitude_deg", "peak_velocity_deg_s"), parts[5:11]):
            result[key] = number(value)
        suffix = 11
    else:
        suffix = 5
    result["extra_fields"] = " ".join(parts[suffix:]) or None
    return result


def read_asc(fh: BinaryIO):
    """Return samples/events/messages Arrow tables, tracking declarations and raw trials.

    Trial occurrence is a file-local identifier; explicit TRIAL_VAR metadata are
    attached by the corpus adapter. Samples prior to the first TRIALID remain null.
    Timestamp order (including resets/duplicates) is the source row order.
    """
    columns = {k: [] for k in ("timestamp_native", "trial_occurrence", "recording_block",
                               "source_line", "sample_extra")}
    eye_columns = {e: {f"{name}_{e}": [] for name in
                        ("gaze_x", "gaze_y", "pupil", "gaze_valid", "pupil_valid")}
                   for e in ("left", "right", "mono")}
    ev, msg, trials = [], [], []
    trial = None
    block = -1
    active = False
    sample_eyes = []
    declarations, pupil_types = set(), set()
    sample_widths = Counter()
    seen_eyes = set()
    malformed_sample_count = 0

    line_no = 0
    for line_no, line in enumerate(fh, start=1):
        try:
            raw = line.decode("utf-8").strip("\r\n")
            encoding = "utf-8"
        except UnicodeDecodeError:
            raw = line.decode("latin-1").strip("\r\n")
            encoding = "latin-1"
        p = raw.split()
        if not p:
            continue
        head = p[0]
        if active and NUMBER.fullmatch(head):
            if not sample_eyes:
                raise ValueError(f"Sample before eye declaration at line {line_no}: {raw}")
            expected = 1 + 3 * len(sample_eyes)
            if len(p) < expected:
                # Source exports can end with a truncated numeric line. Preserve
                # its bytes and original position without inventing a sample or
                # a possibly partial timestamp.
                malformed_sample_count += 1
                msg.append(dict(timestamp_native=None, message=raw, raw_line=raw,
                                line_encoding=encoding, record_kind="MALFORMED_SAMPLE",
                                trial_occurrence=trial, recording_block=block,
                                source_line=line_no))
                continue
            columns["timestamp_native"].append(number(head))
            columns["trial_occurrence"].append(trial)
            columns["recording_block"].append(block)
            columns["source_line"].append(line_no)
            # Preserve any CR status, head-target or other source extra fields.
            columns["sample_extra"].append(" ".join(p[expected:]) or None)
            sample_widths[len(p)] += 1
            vals = {}
            for index, eye in enumerate(sample_eyes):
                seen_eyes.add(eye)
                x, y, pupil = map(number, p[1+3*index:4+3*index])
                vals[eye] = (x, y, pupil, x is not None and y is not None,
                             pupil is not None and pupil > 0)
            for eye, table in eye_columns.items():
                v = vals.get(eye, (None,) * 5)
                for col, value in zip(table.values(), v):
                    col.append(value)
            continue
        timestamp = None
        if head in ("START", "END"):
            timestamp = number(p[1])
            if head == "START":
                active = True
                block += 1
                if available := eyes(p):
                    sample_eyes = available
            else:
                # In the usual ASC order the trial variable/messages may follow END.
                # The trial is reset by the explicit next TRIALID.
                active = False
        elif head == "SAMPLES":
            if available := eyes(p):
                sample_eyes = available
            declarations.add(" ".join(p))
        elif head == "PUPIL":
            pupil_types.add(" ".join(p[1:]))
        elif head == "MSG":
            timestamp = number(p[1])
            body = raw.split(None, 2)[2] if len(p) > 2 else ""
            if len(p) >= 4 and p[2] == "TRIALID":
                trial = len(trials)
                trials.append(dict(trial_occurrence=trial, raw_trial_id=p[3],
                                   source_trial_id=p[3], begin_timestamp=timestamp,
                                   vars={}))
            elif trial is not None and "!V TRIAL_VAR " in body:
                pair = body.split("!V TRIAL_VAR ", 1)[1].split(None, 1)
                if len(pair) == 2:
                    trials[trial]["vars"][pair[0]] = pair[1]
        elif head in END_EVENTS:
            ev.append(event_record(p, trial, block, line_no, raw))
            continue
        elif head in START_EVENTS:
            timestamp = number(p[2])
        # Preserve every non-sample line losslessly except newline delimiters.
        msg.append(dict(timestamp_native=timestamp,
                        message=raw.split(None, 2)[-1] if head == "MSG" else raw,
                        raw_line=raw, line_encoding=encoding, record_kind=head, trial_occurrence=trial,
                        recording_block=block, source_line=line_no))
    for eye in sorted(seen_eyes):
        columns.update(eye_columns[eye])
    sample_table = pa.table(columns)
    # Arrow infers a dict's schema using the first row; construct the union of keys.
    def records(rows):
        if not rows:
            return None
        keys = sorted(set().union(*(row.keys() for row in rows)))
        return pa.table({k: [row.get(k) for row in rows] for k in keys})
    events = records(ev)
    messages = records(msg)
    meta = dict(sample_declarations=sorted(declarations), pupil_type=sorted(pupil_types),
                eyes=sorted(seen_eyes), sample_width_counts=dict(sample_widths),
                recording_block_count=block+1, n_source_lines=line_no,
                malformed_sample_count=malformed_sample_count)
    return sample_table, events, messages, trials, meta

def convert_edf(path,output,*,executable=None,flags=("-y",),timeout=600,output_directory=False):
    """Run the installed SR Research EDF2ASC converter and record exact hashes.

    EyeLink EDF is a different binary format from physiological EDF. This
    wrapper does not bundle or recreate the vendor binary. Caller selects
    the format flags appropriate to its documented acquisition.
    """
    import os
    from pathlib import Path
    import shutil
    import subprocess
    from tempfile import TemporaryDirectory
    from hard_data.sources import file_sha256
    p=Path(path).resolve();out=Path(output).resolve()
    if out.exists(): raise FileExistsError(out)
    if not p.is_file(): raise FileNotFoundError(p)
    exe=executable or os.environ.get("EDF2ASC") or shutil.which("edf2asc")
    if not exe: raise FileNotFoundError("Install SR Research EDF2ASC or set EDF2ASC")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".eyelink-",dir=out.parent) as temp:
        if output_directory:
            local=Path(temp)/p.with_suffix(".asc").name
            args=[str(exe),*flags,"-p",str(temp),str(p)]
        else:
            local=Path(temp)/out.name
            args=[str(exe),*flags,str(p),str(local)]
        proc=subprocess.run(args,
                            capture_output=True,timeout=timeout)
        log=(proc.stdout+b"\n"+proc.stderr).decode("latin-1")
        if proc.returncode or not local.is_file() or local.stat().st_size==0:
            raise ValueError(f"EDF2ASC conversion failed ({proc.returncode}): {log[-500:]}")
        os.link(local,out)
    return {"input_sha256":file_sha256(p),"output_sha256":file_sha256(out),
            "converter":Path(exe).name,"flags":list(flags),"output_directory":output_directory,"log":log}
