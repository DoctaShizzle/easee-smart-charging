"""Render language resources for the shared controller packages."""
import argparse
import json
import re
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NAMES = HERE / "templates" / "easee_names.yaml"
BUNDLES = {lang: HERE.parent / lang.upper() for lang in ("en", "nl")}
TOKEN = re.compile(r"@@([\w.-]+)@@")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate translation key: {key}")
        result[key] = value
    return result


def build(check):
    catalog = json.loads((HERE / "strings.json").read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    for key, translations in catalog.items():
        if set(translations) != set(BUNDLES) or not all(isinstance(t, str) and t.strip()
                                                        for t in translations.values()):
            raise ValueError(f"Incomplete translations: {key}")
    runtime_keys = set()
    for package in (ROOT / "packages").rglob("*.yaml"):
        runtime_keys.update(re.findall(r"text\['([\w.-]+)'\]", package.read_text(encoding="utf-8")))
    names = NAMES.read_text(encoding="utf-8")
    used = runtime_keys.union(TOKEN.findall(names))
    outputs = {}
    for language, directory in BUNDLES.items():
        strings = {key: catalog[key][language] for key in sorted(runtime_keys)}
        outputs[directory / "custom_templates" / "easee_text.jinja"] = (
            "{% set text = " + json.dumps(strings, ensure_ascii=False, indent=2) + " %}\n")
        path = directory / NAMES.name
        content = TOKEN.sub(lambda match: catalog[match[1]][language], names)
        if "@@" in content:
            raise ValueError(f"Unresolved translation marker in {path}")
        outputs[path] = content
    if unused := catalog.keys() - used:
        raise ValueError(f"Unused translations: {sorted(unused)}")
    for path, content in outputs.items():
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        if check:
            raise SystemExit(f"{path.relative_to(ROOT)} is missing or stale. Run python languages/source/build.py")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify committed bundles without writing files")
    build(parser.parse_args().check)
