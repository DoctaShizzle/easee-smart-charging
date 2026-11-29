from pathlib import Path

from jinja2 import FileSystemLoader


# Mirror HA's config/custom_templates search path in the template test environments.
ENGLISH_TEMPLATES = FileSystemLoader(Path(__file__).resolve().parents[1] / "languages" / "EN" / "custom_templates")
