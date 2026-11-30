"""Preserve the 2.0.0 layout and migrate its local speech engine before startup."""
import json
import os
from pathlib import Path
import tempfile


def atomic_write(path, data, *, create_only=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            if create_only:
                try:
                    os.link(temp, path)
                except FileExistsError:
                    # A restart may follow a successful backup but failed replacement.
                    # Refuse to replace a user's changed settings without a matching backup.
                    if path.read_bytes() != data:
                        raise ValueError(f"Existing backup differs: {path}")
            else:
                os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    directory = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def migrate(config):
    if not config.exists():
        return
    original = config.read_bytes()
    settings = json.loads(original)
    if settings.get("transcriber_type") != "funasr":
        return
    backup = config.with_name("transcriber.pre-faster-whisper.json")
    atomic_write(backup, original, create_only=True)
    settings["transcriber_type"] = "fast-whisper"
    atomic_write(config, (json.dumps(settings, ensure_ascii=False, indent=2) + "\n").encode())


def main():
    var = Path("/lzcapp/var")
    app = Path("/app/backend")
    # Match all eight links created by the embedded 2.0.0 image.
    for name in ("config", "data", "logs", "models", "note_results", "static", "uploads", "vector_db"):
        target = var / name
        target.mkdir(parents=True, exist_ok=True)
        link = app / name
        if link.is_symlink() and link.resolve() == target:
            continue
        if link.is_dir() and not link.is_symlink():
            link.rmdir()  # Fail if a future image ships real files here.
        link.symlink_to(target, target_is_directory=True)
    migrate(var / "config/transcriber.json")
    os.execl("/usr/bin/supervisord", "supervisord", "-c", "/lzcapp/pkg/content/supervisord.conf")


if __name__ == "__main__":
    main()
