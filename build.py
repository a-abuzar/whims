import subprocess
import os

def build():
    # Make sure we're in the project root
    project_root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_root)
    
    command = [
        "uv", "run", "pyinstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",       # No console
        "--name", "WhatItMeans",
        "--clean",
        "--paths", "src",
        "run.py"
    ]
    
    print("Running PyInstaller...")
    subprocess.run(command, check=True)
    print("Build complete! Executable is in the 'dist' folder.")

if __name__ == "__main__":
    build()
