import AppKit
import SwiftUI

@main struct SetupChecks {
  static func status(selected: String = "", configured: Bool = false, device: String = "missing") -> [String: Any] {
    ["kind": "setup_status", "selected": selected, "engine": selected == "codex" ? "codex" : "",
     "configured": configured, "busy": false, "text": "选择模型来源后即可开始",
     "sources": [
       ["id": "codex", "available": true, "configured": true, "recommended": true],
       ["id": "openai", "available": true, "configured": false, "recommended": false],
       ["id": "deepseek", "available": true, "configured": selected == "deepseek", "recommended": false]],
     "codex": ["installed": true, "authenticated": true, "auth_kind": "chatgpt"],
     "device": ["state": device, "connected": false, "steps": []],
     "voice": ["available": false]]
  }
  @MainActor static func main() {
    let s = Session()
    precondition(!s.setup.known && !s.setup.needsChoice, "Do not interrupt existing users before discovery")
    s.receive(status())
    precondition(s.setup.needsChoice && s.setup.preferredSource == "codex")
    precondition(s.setup.selected.isEmpty && !s.configured, "Discovery alone does not authorize Codex")
    precondition(!s.process.isRunning, "Status decoding must never start a process")
    s.receive(status(selected: "codex", configured: true))
    precondition(s.configured && s.modelName == "Codex" && !s.setup.needsChoice,
                 "A local ChatGPT login can enable text without any API key")
    precondition(!s.setup.voiceAvailable)
    s.speak()
    precondition(s.showVoiceHelp && !s.mic, "Optional voice cannot request a microphone without its setup")
    s.receive(status(selected: "deepseek", configured: true))
    precondition(s.setup.selected == "deepseek" && s.modelName == "DeepSeek" && !s.setup.needsChoice,
                 "An existing provider survives detection of Codex")
    var apiLogin = status(selected: "codex")
    apiLogin["codex"] = ["installed": true, "authenticated": true, "auth_kind": "api_key"]
    apiLogin["selection_origin"] = "environment"
    let apiSnapshot = SetupSnapshot(apiLogin)
    precondition(apiSnapshot.needsChoice && apiSnapshot.codexAuthKind == "api_key", "An API-key CLI login is not ChatGPT authorization")
    precondition(apiSnapshot.selectionOrigin == "environment")
    let untrusted = SetupSnapshot(["selected": "unexpected", "sources": [["id": "unexpected", "title": "raw error"]]])
    precondition(untrusted.selected.isEmpty && untrusted.sources.isEmpty)
    let unauthorized = SetupSnapshot(status(device: "unauthorized"))
    precondition(unauthorized.deviceTitle.contains("允许") && unauthorized.instructions.contains(where: { $0.contains("允许") }))
    let assets = SetupSnapshot(status(device: "setup_required"))
    precondition(assets.deviceTitle.contains("投屏") && assets.instructions.first!.contains("phonedive setup"))
    s.receive(["kind": "error", "text": "Traceback: FileNotFoundError /Users/example/secret"])
    precondition(!s.state.contains("Traceback") && !s.state.contains("/Users/"), "Internal diagnostics stay out of user UI")
    s.receive(["kind": "codex_ready", "provider": "codex", "model": "discovered-vision-model"])
    precondition(s.codexModel == "discovered-vision-model" && s.modelName == "Codex")
    s.receive(["kind": "error", "text": "请更新官方 CLI。", "code": "incompatible_cli"])
    precondition(s.setupIssue.contains("更新官方 Codex CLI") && s.setupIssue.contains("设置"))
    s.receive(["kind": "codex_unavailable", "code": "not_installed"])
    precondition(s.setupIssue.contains("安装官方 Codex CLI"))
    let args = CommandLine.arguments
    if let index = args.firstIndex(of: "--render"), index + 1 < args.count {
      var packet = status()
      if let file = args.firstIndex(of: "--status"), file + 1 < args.count {
        packet = try! JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[file+1]))) as! [String: Any]
      }
      render(args[index + 1], packet: packet)
    }
    print("Native setup checks passed (offline, no device, microphone or accounts).")
  }
  @MainActor static func render(_ path: String, packet: [String: Any]) {
    let _ = NSApplication.shared
    NSApp.appearance = NSAppearance(named: .aqua)
    let s = Session()
    s.receive(packet)
    s.state = "先选模型来源，再连接手机"
    let bounds = NSRect(x: 0, y: 0, width: 836, height: 780)
    let view = NSHostingView(rootView: Studio(s: s, startsSession: false))
    let window = NSWindow(contentRect: bounds, styleMask: [.borderless], backing: .buffered, defer: false)
    window.contentView = view
    window.orderBack(nil)
    RunLoop.main.run(until: Date().addingTimeInterval(0.12))
    view.layoutSubtreeIfNeeded()
    let image = view.bitmapImageRepForCachingDisplay(in: bounds)!
    view.cacheDisplay(in: bounds, to: image)
    try! image.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
  }
}
