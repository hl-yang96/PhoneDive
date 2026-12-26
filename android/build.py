#!/usr/bin/env python3
"""Build the APK with the exact desktop Python sources, using the pinned Gradle wrapper."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
PRIVATE=ROOT/'.runtime'


def build():
    if (ROOT.parent / "phonedive-source.json").exists():
        subprocess.run([sys.executable, str(ROOT.parent / "tools/sync_android.py"), "--verify-local"],check=True)
    PRIVATE.mkdir(exist_ok=True,mode=0o700)
    key=PRIVATE/'development.p12'
    if not key.exists():
        java=Path(os.environ.get('JAVA_HOME','/usr'))/'bin/keytool'
        subprocess.run([str(java),'-genkeypair','-keystore',str(key),'-storepass','android','-alias','development',
                        '-keyalg','RSA','-keysize','3072','-validity','3650','-dname','CN=PhoneDive local development'],check=True)
        key.chmod(0o600)
    gradle=os.environ.get('PHONEDIVE_GRADLE',str(ROOT/'gradlew'))
    variant = "release" if "--release" in sys.argv else "debug"
    if variant == "release" and "--tests" in sys.argv:
        raise SystemExit("Run --tests and --release separately")
    tasks=['assemble'+variant.title()]+(['assembleDebugAndroidTest'] if '--tests' in sys.argv else [])
    subprocess.run([gradle,'-p',str(ROOT),'--no-daemon',*tasks],check=True)
    out=ROOT/'build';out.mkdir(exist_ok=True)
    shutil.copy2(out/f'outputs/apk/{variant}/PhoneDiveAndroid-{variant}.apk',out/'PhoneDive.apk')
    if '--tests' in sys.argv:
        shutil.copy2(out/'outputs/apk/androidTest/debug/PhoneDiveAndroid-debug-androidTest.apk',out/'PhoneDive-tests.apk')
    print(out/'PhoneDive.apk')


if __name__=='__main__':build()
