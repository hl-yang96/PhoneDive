"""Select ADB files only from checksum-pinned, official scrcpy desktop releases."""
import hashlib
import pathlib
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

RELEASES = {
    "win32": ("win64-v5.0.1.zip", "b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5"),
    "linux": ("linux-x86_64-v5.0.1.tar.gz", "9f969d30cc574816077edecda65719c1c70b0aee1df1ba5fa00779ac07b8fd6e"),
    "darwin": ("macos-aarch64-v5.0.1.tar.gz", "33611e51977a8289e2e124b220f727895181ef2eb9060e0987a4dc2db9cf0d6b"),
}


def main():
    destination = pathlib.Path(sys.argv[1])
    destination.mkdir(exist_ok=True, parents=True)
    release, digest = RELEASES[sys.platform]
    names = {"adb","adb.exe","AdbWinApi.dll","AdbWinUsbApi.dll","LICENSE","NOTICE.txt"}
    url = "https://github.com/Genymobile/scrcpy/releases/download/v5.0.1/scrcpy-" + release
    with tempfile.TemporaryDirectory() as tmp:
        archive = pathlib.Path(tmp) / release
        urllib.request.urlretrieve(url, archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            raise SystemExit("Unexpected scrcpy artifact checksum")
        windows = release.endswith(".zip")
        with zipfile.ZipFile(archive) if windows else tarfile.open(archive) as package:
            for entry in (package.namelist() if windows else package.getnames()):
                name = pathlib.PurePosixPath(entry).name
                if name in names:
                    f = package.open(entry) if windows else package.extractfile(entry)
                    with f, (destination / name).open("wb") as out:
                        shutil.copyfileobj(f,out)
    adb = destination / ("adb.exe" if windows else "adb")
    adb.chmod(0o755)
    import subprocess
    subprocess.run([str(adb.resolve()),"version"],check=True)


if __name__=="__main__":
    main()
