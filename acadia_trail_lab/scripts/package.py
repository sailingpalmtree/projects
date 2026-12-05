"""Create a portable source archive without keys, learner data, or test artifacts."""

import argparse
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = {".env", ".workspace", "local-data", "__pycache__", ".pytest_cache", "dist"}
ALLOWED = {
    "__init__.py", "__main__.py", "app.py", "curriculum.py", "geo.py", "runner.py",
    "store.py", "tutor.py", "Dockerfile", "compose.yaml", "README.md",
    "Start Fieldwork.command", ".env.example", ".dockerignore", ".gitignore",
    "static", "data", "scripts", "tests", "e2e",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT / "dist/Fieldwork-Acadia.zip"))
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if ROOT == output or output.suffix != ".zip":
        raise SystemExit("Choose a .zip output file")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(ROOT.rglob("*")):
            relative = path.relative_to(ROOT)
            secret = any(part.startswith(".env") and part != ".env.example" for part in relative.parts)
            if (path.is_file() and not path.is_symlink() and relative.parts[0] in ALLOWED and not secret
                and path.resolve() != output and not any(part in EXCLUDE for part in relative.parts)):
                archive.write(path, Path("acadia_trail_lab") / relative)
        # The feedback recipient is not a credential. Carry only this allowlisted
        # setting into Barnabas's archive; never package the parent's full .env.
        env_file = ROOT / ".env"
        if env_file.is_file():
            for line in env_file.read_text().splitlines():
                if line.startswith("FIELDWORK_FEEDBACK_TO="):
                    recipient = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if recipient and "\n" not in recipient and "\r" not in recipient:
                        archive.writestr("acadia_trail_lab/.env", f"FIELDWORK_FEEDBACK_TO={recipient}\n")
                    break
    print(f"Created {output} ({output.stat().st_size:,} bytes); no learner data or credentials included.")


if __name__ == "__main__":
    main()
