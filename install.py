import subprocess
import sys
from pathlib import Path
import time

# Find the correct python path
venv_dir = Path(".venv")
python = str(venv_dir / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"))

# Utility for running system calls
def run(*args):
    subprocess.check_call(args=[python, *args])

def main():
    start = time.time()

    # Create virtual environment called ".venv"
    print("Creating virtual environment")

    # Make the virtual environment's directory if it doesn't exist
    if not venv_dir.exists():
        subprocess.check_call([sys.executable, "-m", "venv", str(venv_dir)])

    # Add dependencies needed for mc edit
    print("Installing pip dependencies")
    run("-m", "pip", "install", "-r", "requirements.txt")

    # Explicitly add pyinstaller for building the executable
    run("-m", "pip", "install", "pyinstaller==6.22.3")

    # Build the Cython nbt module
    print("Building nbt module")
    run(str(Path("pymclevel") / "build_nbt.py"), "build_ext", "--inplace")

    # Build the final executable
    print("Building executable")

    # Load the version
    with open(Path("assets") / "zmcedit-b173-version.txt") as f:
        version = f.readline()

    # Try to use an os name
    os_name = {
        "win32": "windows",
        "linux": "linux",
        "darwin": "mac"
    }.get(sys.platform, "unknown")

    # Build the actual executable
    run("-m", "PyInstaller", "--onefile",
        "--add-data", "assets:assets",
        "--add-data", "LICENSE.txt:.",
        "--add-data", "README.md:.",
        "--add-data", "filters:filters",
        "mcedit.py",
        "--name", f"zMCEdit-{os_name}-b173-{version}"
    )

    print(f"Done building zMCEdit in {int((time.time() - start) * 1000)} ms")

if __name__ == "__main__":
    main()