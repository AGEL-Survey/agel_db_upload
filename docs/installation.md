# Installation

Requires Python 3.9+. `rclone` is needed only for `agel-upload-drive-sync`.

1. Clone the repository:
   ```bash
   git clone https://github.com/<your-user>/agel-db-upload.git
   cd agel-db-upload
   ```
2. Create and activate a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
   ```
3. Install the package:
   ```bash
   pip install .                      # or: pip install -e ".[dev]" for development
   ```
   This also installs `agel-data-compliance` from GitHub (needs `git`). For a local checkout of it, run
   `pip install /path/to/AGEL_data_compliance` first.
4. Optional, for the settings window: use a Python with a modern Tk (conda or python.org). The Python bundled with macOS has an old Tk; use `--no-gui` there.
5. Verify:
   ```bash
   agel-upload-airtable --help
   ```
