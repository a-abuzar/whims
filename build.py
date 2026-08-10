import subprocess
import os

def build():
    # Make sure we're in the project root
    project_root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(project_root)
    
    command = [
        "uv", "run", "python", "-m", "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",       # No console
        "--name", "Whims",
        "--clean",
        "--paths", "src",
        "src/whims/main.py"
    ]
    
    print("Running PyInstaller...")
    subprocess.run(command, check=True)
    print("Build complete! Executable is in the 'dist' folder.")

if __name__ == "__main__":
    build()
