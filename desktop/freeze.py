"""Build a relocatable distribution. Output and scratch files stay outside src."""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.request

from phonedive import device

ROOT = pathlib.Path(__file__).resolve().parents[1]


def build():
    cli = argparse.ArgumentParser()
    cli.add_argument("destination", type=pathlib.Path)
    cli.add_argument("--server", type=pathlib.Path)
    cli.add_argument("--license", type=pathlib.Path)
    args = cli.parse_args()
    out = args.destination.resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = out / "work"
    work.mkdir(exist_ok=True)
    server = args.server or device.server(fetch=True)
    data = server.read_bytes()
    device.verify(data)
    (work / device.JAR.name).write_bytes(data)
    license_path = work / "scrcpy-LICENSE.txt"
    if args.license:
        shutil.copyfile(args.license, license_path)
    else:
        url = "https://raw.githubusercontent.com/Genymobile/scrcpy/v5.0.1/LICENSE"
        with urllib.request.urlopen(url,timeout=30) as res:
            license_path.write_bytes(res.read())
    mac = sys.platform == "darwin"
    name = "PhoneDiveEngine" if mac else "PhoneDive"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--name", name,
           "--specpath", str(work), "--workpath", str(work), "--distpath", str(out),
           "--paths", str(ROOT / "src"), "--paths", str(ROOT / "desktop"),
           "--collect-submodules", "phonedive", "--collect-submodules", "av",
           "--collect-data", "certifi", "--add-data", str(work/device.JAR.name) + os.pathsep + ".",
           "--add-data", str(license_path)+os.pathsep+".", "--add-data", str(ROOT/"LICENSE")+os.pathsep+"."]
    for module in ("matplotlib","cv2","torch","tensorflow","IPython","sherpa_onnx","playwright","pyarrow","pandas","pytest","scipy","jupyter","mlx","mlx_vlm"):
        cmd.extend(["--exclude-module", module])
    if mac:
        cmd.extend(["--exclude-module","tkinter","--exclude-module","window"])
    if sys.platform=="win32":
        cmd.append("--windowed")
    subprocess.run([*cmd,str(ROOT/"desktop/engine.py")], check=True)
    suffix = ".exe" if sys.platform=="win32" else ""
    subprocess.run([str(out/name/(name+suffix)),"--self-test"],check=True,timeout=45)
    if not mac:
        shutil.copy2(ROOT/"desktop"/"README.md",out/name/"README.md")


if __name__=="__main__":
    build()
