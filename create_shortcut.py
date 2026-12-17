"""Install the Windows desktop shortcut using the current Python environment."""
import os
from pathlib import Path
import subprocess
import sys


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", """
        $ErrorActionPreference = 'Stop'
        $desktop = [Environment]::GetFolderPath('Desktop')
        $path = Join-Path $desktop ($env:PLAYLIST_NAME + '.lnk')
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
        $link.TargetPath = $env:PLAYLIST_PYTHON
        $link.Arguments = '"' + (Join-Path $env:PLAYLIST_ROOT 'desktop.pyw') + '"'
        $link.WorkingDirectory = $env:PLAYLIST_ROOT
        $link.IconLocation = (Join-Path $env:PLAYLIST_ROOT 'playlist-intersection.ico') + ',0'
        $link.Description = $env:PLAYLIST_NAME
        $link.Save()
        """],
        env=dict(os.environ, PLAYLIST_ROOT=str(root), PLAYLIST_NAME="Пересечение",
                 PLAYLIST_PYTHON=str(Path(sys.executable).with_name("pythonw.exe"))),
        check=True,
    )
