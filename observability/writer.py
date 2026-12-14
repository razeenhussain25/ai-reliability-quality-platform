"""Shared telemetry logger: one validated JSON line per event."""
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .contract import check_record, columns

log = logging.getLogger("telemetry")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex}"


class TelemetryWriter:
    """Appends to <root>/<execution_id>/<producer>.jsonl (one writer process per file)."""

    def __init__(self, root, execution_id, producer, data_origin="measured"):
        self.common = {"schema_version": "1.0.0", "execution_id": execution_id,
                       "producer": producer, "data_origin": data_origin}
        self.path = Path(root) / execution_id / f"{producer}.jsonl"

    def write(self, event_type, **fields):
        """Missing fields become null. Invalid records raise and are not written."""
        record = dict.fromkeys(columns(event_type))
        record.update(self.common, event_type=event_type,
                      event_id=new_id("evt"), event_timestamp_utc=utc_now())
        record.update(fields)
        errors = check_record(record)
        if errors:
            log.error("rejected %s record: %s", event_type, "; ".join(errors))
            raise ValueError("; ".join(errors))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, allow_nan=False) + "\n")
        return record
