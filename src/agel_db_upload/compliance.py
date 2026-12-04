"""Filename compliance gate, built on the shared ``agel_data_compliance`` rules.

Modes (``--compliance``):
  enforce  BLOCK findings skip the file (nothing is uploaded); WARN findings are logged. (default)
  warn     nothing is skipped; all findings are logged.
  off      no checking.

Only filenames are checked, exactly as ``agel-check`` does.
"""
from agel_data_compliance import BLOCK, check_filename

MODES = ("enforce", "warn", "off")
DEFAULT_CATEGORY = "agel_figure_table"   # stamps, plots and other PNG/PDF/table assets


def add_arguments(ap, default_category=DEFAULT_CATEGORY):
    ap.add_argument("--compliance", choices=MODES, default="enforce",
                    help="Check filenames against the AGEL Data Guidelines (default: enforce = skip files "
                         "with BLOCK issues, log warnings).")
    ap.add_argument("--compliance-category", default=default_category,
                    help=f"AGEL data category to check against (default: {default_category}; see "
                         "`agel-check --list-categories`).")


def check(filename, mode, category, target_name=None):
    """Return (blocked, summary). summary is e.g. 'block:bad-extension; warn:missing-level-flag'."""
    if mode == "off":
        return False, ""
    res = check_filename(filename, category, target_name=target_name)
    problems = res.problems
    summary = "; ".join(f"{i.severity}:{i.code}" for i in problems)
    blocked = mode == "enforce" and any(i.severity == BLOCK for i in problems)
    return blocked, summary
