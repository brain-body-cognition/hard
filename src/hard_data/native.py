"""Adopt upstream evidence definitions unchanged."""
import json
from importlib.resources import files
from jsonschema import Draft7Validator

HED_REVISION = "491a98115e3df65f1cdb12733fc75d819957eefe"
HED_SCHEMA = json.loads(files("hard_data").joinpath("data/hed-paper-task-model.schema.json").read_text())

def validate_hed(value, kind="model"):
    if kind == "model":
        schema = HED_SCHEMA
    else:
        if kind not in {"evidence", "answer_one", "answer_many", "statement", "basis", "fit"}:
            raise ValueError(f"Unknown HED definition: {kind}")
        schema = {"$schema": HED_SCHEMA["$schema"],
                  "definitions": HED_SCHEMA["definitions"],
                  "$ref": "#/definitions/" + kind}
    Draft7Validator(schema).validate(value)

def bids_participants_tsv(participants, dataset_id):
    """BIDS participant metadata export (age privacy rule applies only here)."""
    import csv
    import io
    out=io.StringIO()
    writer=csv.writer(out,delimiter="\t",lineterminator="\n")
    writer.writerow(["participant_id","age","sex","handedness"])
    for row in participants.to_pylist():
        if row["dataset_id"]!=dataset_id: continue
        age=row["age"]
        writer.writerow([row["participant_id"], min(age,89) if age is not None else "n/a",
                         row["sex"] or "n/a",row["handedness"] or "n/a"])
    return out.getvalue()

def bids_sessions_tsv(sessions, dataset_id, participant_id):
    """One participant's actual sessions, with the BIDS-required first field."""
    import csv
    import io
    out=io.StringIO()
    writer=csv.writer(out,delimiter="\t",lineterminator="\n")
    writer.writerow(["session_id"])
    for row in sessions.to_pylist():
        if row["dataset_id"]==dataset_id and row["participant_id"]==participant_id:
            writer.writerow([row["session_id"]])
    return out.getvalue()
