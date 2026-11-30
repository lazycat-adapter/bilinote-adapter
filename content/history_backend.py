"""Expose the 2.0.0 server-side history to each upgrading browser once."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

import uvicorn

sys.path.insert(0, "/app/backend")
from main import app


@app.get("/api/lazycat_legacy_history")
def legacy_history():
    root = Path(os.environ["NOTE_OUTPUT_DIR"])
    ids = json.loads(Path("/lzcapp/var/.bilinote-legacy-ids.json").read_text())
    items = []
    for key in ids:
        if not key or Path(key).name != key or key in {".", ".."}:
            continue
        result = root / f"{key}.json"
        status = root / f"{key}.status.json"
        files = [path for path in (result, status) if path.is_file() and not path.is_symlink()]
        if not files:
            continue
        note = json.loads(result.read_bytes()) if result in files else {}
        state = json.loads(status.read_bytes()) if status in files else {}
        audio = note.get("audio_meta") or {}
        timestamp = max(file.stat().st_mtime for file in files)
        items.append(dict(id=key, markdown=note.get("markdown", ""), audioMeta=audio,
                          transcript=note.get("transcript") or {"segments": [], "full_text": ""},
                          status=state.get("status", "SUCCESS" if result in files else "PENDING"),
                          platform=audio.get("platform", ""), formData={},
                          createdAt=datetime.fromtimestamp(timestamp, timezone.utc).isoformat()))
    return sorted(items, key=lambda item: item["createdAt"], reverse=True)


# Cached 2.0.0 bundles continue calling this endpoint until the browser
# revalidates its old index. Preserve the original response envelope.
@app.get("/api/task_history")
def cached_client_history():
    return {"code": 0, "msg": "success", "data": legacy_history()}


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ["BACKEND_HOST"], port=int(os.environ["BACKEND_PORT"]))
