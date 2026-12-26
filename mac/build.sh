#!/bin/bash
# Build a native app around the active Python environment, without embedding credentials.
set -euo pipefail
cd "$(dirname "$0")/.."
app="${1:-$PWD/build/PhoneDive.app}"
mkdir -p "$app/Contents/"{MacOS,Resources}
python="${PYTHON:-$(command -v python3)}"
"$python" - "$app" <<'PY'
import os,sys,plistlib,pathlib,shutil
folder=pathlib.Path(sys.argv[1])/'Contents'
with (folder/'Info.plist').open('wb') as f:
 plistlib.dump(dict(CFBundleExecutable='PhoneDive',CFBundleIdentifier='org.phonedive.mac',CFBundleName='PhoneDive',CFBundlePackageType='APPL',CFBundleVersion='10',CFBundleShortVersionString='0.4.0',LSMinimumSystemVersion='14.0',NSHighResolutionCapable=True,NSMicrophoneUsageDescription='开启语音后调用麦克风，将语音交给百炼实时转写。点叉可停止。'),f)
env={k:v for k,v in os.environ.items() if k in {'PHONEDIVE_OWNER','PHONEDIVE_LEASE','PHONEDIVE_HOME','PHONEDIVE_SERIAL'}}
env['PHONEDIVE_LIGHT_JPEG']='1' if os.getenv('PHONEDIVE_LIGHT_JPEG')=='1' else '0'
engine=os.getenv('PHONEDIVE_ENGINE','')
if engine=='codex':
 env['PHONEDIVE_ENGINE']='codex'
elif engine in ('astra','sol','terra'):
 env['PHONEDIVE_ENGINE']=engine
 env['PHONEDIVE_ASTRA_DELTA']='1' if os.getenv('PHONEDIVE_ASTRA_DELTA','1')=='1' else '0'
 env['PHONEDIVE_ASTRA_FAST']='1' if os.getenv('PHONEDIVE_ASTRA_FAST')=='1' else '0'
 path=folder/'Info.plist'
 info=plistlib.loads(path.read_bytes())
 info.update(CFBundleIdentifier='org.phonedive.mac.'+engine,CFBundleName='PhoneDive '+engine.title())
 path.write_bytes(plistlib.dumps(info))
elif engine in ('gpt-live', 'live-video'):
 env['PHONEDIVE_ENGINE']=engine
 path=folder/'Info.plist'
 info=plistlib.loads(path.read_bytes())
 info.update(CFBundleIdentifier='org.phonedive.mac.live',CFBundleName='PhoneDive Live',NSMicrophoneUsageDescription='语音模式会将麦克风声音发送给 OpenAI GPT-Live，点叉可停止。')
 if engine=='live-video':
  import aiortc
  info.update(CFBundleIdentifier='org.phonedive.mac.video',CFBundleName='PhoneDive Video',NSMicrophoneUsageDescription='语音模式会将麦克风和手机画面发送给 OpenAI GPT-Live。点叉可停止。')
 path.write_bytes(plistlib.dumps(info))
# Keep executable discovery available when launched from Finder, never credentials.
parts=[str(pathlib.Path(sys.executable).parent)]
for name in ('adb','codex','node'):
 found=shutil.which(name)
 if found:parts.append(str(pathlib.Path(found).parent))
parts+=os.environ.get('PATH','').split(os.pathsep)
parts+=['/opt/homebrew/bin','/usr/local/bin','/usr/bin','/bin','/usr/sbin','/sbin']
search=os.pathsep.join(dict.fromkeys(p for p in parts if p))
codex=os.environ.get('PHONEDIVE_CODEX_BIN') or shutil.which('codex')
if codex:env['PHONEDIVE_CODEX_BIN']=str(pathlib.Path(codex).expanduser().absolute())
env.update(PYTHONPATH=str(pathlib.Path.cwd()/'src'),PHONEDIVE_AUDIT_PIPE='1',PATH=search)
with (folder/'Resources/runtime.plist').open('wb') as f:
 plistlib.dump(dict(python=sys.executable,environment=env),f)
PY
swiftc -swift-version 5 -parse-as-library -target "$(uname -m)-apple-macos14.0" mac/PhoneDive.swift mac/Gesture.swift -o "$app/Contents/MacOS/PhoneDive"
swiftc -swift-version 5 -parse-as-library -target "$(uname -m)-apple-macos14.0" mac/Mirroring.swift -o "$app/Contents/MacOS/MirrorPipe"
codesign --force --sign - "$app/Contents/MacOS/MirrorPipe"
codesign --force --sign - "$app"
