import AppKit
import Combine
import SwiftUI

@main struct AudioChecks {
  @MainActor static func main() {
    let s = Session()
    s.connected = true
    s.receive(["kind": "mic", "on": true])
    var wholeWindowChanges = 0
    let observer = s.objectWillChange.sink { wholeWindowChanges += 1 }
    s.receive(["kind": "audio_level", "ready": true, "generation": 1, "levels": [0.2, 0.6, 1.0]])
    precondition(Array(s.audioMeter.levels.suffix(3)) == [0.2, 0.6, 1])
    precondition(wholeWindowChanges == 0, "PCM must redraw only the meter, not Session")
    s.receive(["kind": "audio_level", "generation": 1, "levels": [Double.nan, -1, 2]])
    precondition(Array(s.audioMeter.levels.suffix(3)) == [0, 0, 1])
    s.receive(["kind": "audio_level", "generation": 2, "ready": false, "levels": [] as [Double]])
    precondition(s.audioMeter.levels.allSatisfy { $0 == 0 })
    s.receive(["kind": "audio_level", "generation": 1, "levels": [1.0]])
    precondition(s.audioMeter.levels.allSatisfy { $0 == 0 }, "Ignore a superseded recording")
    s.receive(["kind": "audio_level", "generation": 2, "levels": [0.9]])
    for _ in 0..<30 { s.receive(["kind": "audio_level", "generation": 2, "levels": [0.0]]) }
    precondition(s.audioMeter.levels.allSatisfy { $0 == 0 }, "Real silence scrolls older audio out")
    s.receive(["kind": "audio_level", "generation": 2, "levels": [0.9]])
    s.receive(["kind": "mic", "on": false])
    s.receive(["kind": "audio_level", "generation": 2, "levels": [1.0]])
    precondition(s.audioMeter.levels.allSatisfy { $0 == 0 }, "Closed microphone cannot retain or revive a waveform")
    s.receive(["kind": "mic", "on": true])
    s.receive(["kind": "audio_level", "generation": 3, "levels": [0.8]])
    s.receive(["kind": "disconnected", "text": "等待连接"])
    s.receive(["kind": "audio_level", "generation": 3, "levels": [1.0]])
    precondition(s.audioMeter.levels.allSatisfy { $0 == 0 }, "Disconnected capture cannot revive old audio")
    let restarted = AudioMeter()
    restarted.receive(["generation": 9, "levels": [1.0]])
    restarted.resetForBridge()
    restarted.receive(["generation": 0, "levels": [0.4]])
    precondition(restarted.levels.last == 0.4, "A new bridge process may restart its generation at zero")
    withExtendedLifetime(observer) {}
    s.configured = true
    for status in ["观察屏幕", "核对结果", "已收到", "等待补充", "等待指令"] {
      s.state = status
      precondition(s.headerStatus == status, "Real business status must remain visible")
    }
    s.mic = true
    s.state = "正在听"
    precondition(s.headerStatus == "Android 手机协作")
    s.state = ""
    precondition(s.headerStatus == "Android 手机协作")
    let args = CommandLine.arguments
    if let i = args.firstIndex(of: "--events"), i + 1 < args.count {
      let live = Session()
      live.connected = true
      var sawOn = false, sawOff = false, sawAudio = false
      let data = try! Data(contentsOf: URL(fileURLWithPath: args[i+1]))
      for line in data.split(separator: 10) {
        let packet = try! JSONSerialization.jsonObject(with: Data(line)) as! [String: Any]
        if packet["kind"] as? String == "mic" {
          if packet["on"] as? Bool == true { sawOn = true } else { sawOff = true }
        }
        if packet["kind"] as? String == "audio_level", let batch = packet["levels"] as? [Double], !batch.isEmpty {
          precondition(batch.allSatisfy { $0 == 0 }, "The integration fixture must use silent input")
          precondition(live.mic, "Real bridge audio arrives within the capture lifecycle")
          sawAudio = true
        }
        live.receive(packet)
      }
      precondition(sawOn && sawAudio && sawOff && !live.mic)
      precondition(live.audioMeter.levels.allSatisfy { $0 == 0 })
      print("Bridge silent PCM JSON → native Session integration passed.")
    }
    if let i = args.firstIndex(of: "--render"), i + 2 < args.count {
      let values = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[i+2]))) as! [Double]
      render(args[i+1], width: 836, model: "Terra", values: values)
      render((args[i+1] as NSString).deletingPathExtension+"-small.png", width: 738, model: "Terra", values: values)
    }
    if let i = args.firstIndex(of: "--long-model"), i + 2 < args.count {
      let values = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[i+2]))) as! [Double]
      render(args[i+1], width:738, model:"gpt-6.1-terra", values:values)
    }
    if let i = args.firstIndex(of: "--assets"), i + 1 < args.count {
      assets(args[i+1])
    }
    print("Native audio checks passed: isolated updates, real silence, stop, stale generations; no microphone or device.")
  }
  @MainActor static func assets(_ directory: String) {
    let _ = NSApplication.shared
    NSApp.appearance = NSAppearance(named: .aqua)
    let entries: [(String, AnyView, NSSize)] = [
      ("mic", AnyView(Image(systemName:"mic.fill").font(.callout).foregroundStyle(Color(nsColor:.systemBlue))), NSSize(width:16,height:18)),
      ("replay-badge", AnyView(VoiceStatusBadge(replay:true)), NSSize(width:83,height:29)),
      ("listening-badge", AnyView(VoiceStatusBadge()), NSSize(width:72,height:29))]
    try! FileManager.default.createDirectory(atPath:directory,withIntermediateDirectories:true)
    for (name, content, size) in entries {
      let rect = NSRect(origin:.zero,size:size)
      let view = NSHostingView(rootView:content.frame(width:size.width,height:size.height))
      let window = NSWindow(contentRect:rect,styleMask:.borderless,backing:.buffered,defer:false)
      window.isOpaque=false;window.backgroundColor = .clear;window.contentView=view;window.orderBack(nil)
      RunLoop.main.run(until:Date().addingTimeInterval(0.08));view.layoutSubtreeIfNeeded()
      let image=view.bitmapImageRepForCachingDisplay(in:rect)!
      view.cacheDisplay(in:rect,to:image)
      try! image.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:directory+"/"+name+"-native-2x.png"))
    }
  }
  @MainActor static func render(_ path: String, width: CGFloat, model: String, values: [Double]) {
    let _ = NSApplication.shared
    NSApp.appearance = NSAppearance(named: .aqua)
    let s = Session()
    s.connected = true; s.configured = true; s.modelName = model
    s.state = "正在听"; s.hearing = "正在听"
    s.transcript = "好像开了通州的车站，帮我看看通州过去要多久"
    s.speechFinal = false
    s.setup = SetupSnapshot(["selected":"codex", "configured":true])
    s.receive(["kind":"mic", "on":true])
    s.hearing = "正在听"
    for value in values { s.receive(["kind":"audio_level", "levels":[value]]) }
    let rect = NSRect(x:0,y:0,width:width,height:780)
    let view = NSHostingView(rootView: Studio(s:s, startsSession:false))
    let window = NSWindow(contentRect:rect,styleMask:.borderless,backing:.buffered,defer:false)
    window.contentView=view;window.orderBack(nil)
    RunLoop.main.run(until:Date().addingTimeInterval(0.15));view.layoutSubtreeIfNeeded()
    let image=view.bitmapImageRepForCachingDisplay(in:rect)!
    view.cacheDisplay(in:rect,to:image)
    try! image.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:path))
  }
}
