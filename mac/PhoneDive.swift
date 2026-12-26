import AVFoundation
import AppKit
import Security
import LocalAuthentication
import SwiftUI

struct Line: Identifiable {
  let id = UUID()
  let text: String
  let time: Date
  let gap: Double?
  let hand: Bool
  let op: String
}

final class Mirror: NSView {
  let screen = NSImageView()
  let overlay = GestureOverlay()
  var send: ([String: Any]) -> Void = { _ in }
  var size = [0, 0] {
    didSet {
      if size != oldValue {
        overlay.show(nil)
        needsLayout = true
      }
    }
  }
  var holding = false
  var wheel: NSPoint?
  var lift: DispatchWorkItem?
  override init(frame: NSRect) {
    super.init(frame: frame)
    screen.imageScaling = .scaleProportionallyUpOrDown
    addSubview(screen)
    addSubview(overlay)
  }
  required init?(coder: NSCoder) { fatalError() }
  override var isFlipped: Bool { true }
  override var intrinsicContentSize: NSSize {
    NSSize(width: NSView.noIntrinsicMetric, height: NSView.noIntrinsicMetric)
  }
  override func layout() {
    super.layout()
    screen.frame = bounds
    overlay.frame = bounds
  }
  override func hitTest(_ point: NSPoint) -> NSView? { super.hitTest(point) == nil ? nil : self }
  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
  func location(_ event: NSEvent) -> NSPoint? {
    guard size[0] > 0, bounds.width > 0, bounds.height > 0 else { return nil }
    let rect = GestureCue.rect(CGSize(width: size[0], height: size[1]), inside: bounds)
    let w = rect.width
    let h = rect.height
    let p = convert(event.locationInWindow, from: nil)
    let x = (p.x - (bounds.width - w) / 2) / w
    let y = (p.y - (bounds.height - h) / 2) / h
    if !holding && (x < 0 || x > 1 || y < 0 || y > 1) { return nil }
    return NSPoint(x: 1000 * min(1, max(0, x)), y: 1000 * min(1, max(0, y)))
  }
  func touch(_ phase: String, _ p: NSPoint) {
    send([
      "kind": "mouse", "phase": phase, "x": Int(p.x.rounded()), "y": Int(p.y.rounded()),
      "size": size,
    ])
  }
  func endWheel() {
    lift?.cancel()
    if let p = wheel { touch("up", p) }
    wheel = nil
  }
  override func mouseDown(with e: NSEvent) {
    endWheel()
    overlay.show(nil)
    if let p = location(e) {
      holding = true
      touch("down", p)
    }
  }
  override func mouseDragged(with e: NSEvent) {
    if holding, let p = location(e) { touch("move", p) }
  }
  override func mouseUp(with e: NSEvent) {
    if holding, let p = location(e) { touch("up", p) }
    holding = false
  }
  override func rightMouseDown(with e: NSEvent) {
    endWheel()
    send(["kind": "key", "code": 4])
  }
  override func scrollWheel(with e: NSEvent) {
    guard !holding, let p = location(e) else { return }
    lift?.cancel()
    if wheel == nil {
      wheel = p
      touch("down", p)
    }
    let s: CGFloat = e.hasPreciseScrollingDeltas ? 1.1 : 28
    let q = NSPoint(
      x: min(990, max(10, wheel!.x + s * e.scrollingDeltaX)),
      y: min(990, max(10, wheel!.y + s * e.scrollingDeltaY)))
    touch("move", q)
    wheel = q
    let job = DispatchWorkItem { [weak self] in self?.endWheel() }
    lift = job
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.085, execute: job)
  }
}

struct PhoneView: NSViewRepresentable {
  let mirror: Mirror
  func makeNSView(context: Context) -> Mirror { mirror }
  func updateNSView(_ view: Mirror, context: Context) {}
}

struct ModelSource: Identifiable {
  let id: String
  var title: String { Self.title(id) }
  let available: Bool
  let configured: Bool
  let recommended: Bool
  var reason = ""
  static func title(_ id: String) -> String {
    switch id {
    case "codex": return "本机 Codex 登录"
    case "openai": return "OpenAI API"
    case "deepseek": return "DeepSeek API"
    default: return "选择模型来源"
    }
  }
}

struct SetupSnapshot {
  var known = false
  var selected = ""
  var engine = ""
  var selectionOrigin = ""
  var configured = false
  var sources: [ModelSource] = []
  var codexInstalled = false
  var codexAuthenticated = false
  var codexAuthKind = "unknown"
  var codexReason = ""
  var busy = false
  var message = "正在检查本机配置"
  var deviceState = "missing"
  var deviceSteps: [String] = []
  var voiceAvailable = false
  var needsChoice: Bool { known && !configured }
  var preferredSource: String {
    if sources.contains(where: { $0.id == selected }) { return selected }
    return sources.first(where: { $0.recommended })?.id ?? "codex"
  }
  func source(_ id: String) -> ModelSource {
    sources.first(where: { $0.id == id }) ?? ModelSource(
      id: id, available: false, configured: false, recommended: false)
  }
  var deviceTitle: String {
    switch deviceState {
    case "unauthorized": return "在手机上允许 USB 调试"
    case "offline": return "手机已连接，等待恢复"
    case "multiple": return "检测到多台安卓设备"
    case "missing_adb", "adb_missing": return "先安装 Android 平台工具"
    case "setup_required": return "先安装手机投屏组件"
    case "ready", "connected": return "手机已连接"
    default: return "连接你的安卓手机"
    }
  }
  var instructions: [String] {
    if !deviceSteps.isEmpty { return Array(deviceSteps.prefix(4)) }
    switch deviceState {
    case "unauthorized":
      return ["解锁手机，查看「允许 USB 调试」弹窗", "确认这台 Mac 后，勾选始终允许并点「允许」", "没有弹窗时，重新插拔数据线再检测"]
    case "offline":
      return ["保持手机解锁，重新插拔 USB 数据线", "关闭其他手机控制工具后，点重新检测"]
    case "multiple":
      return ["先只连接一台手机，或在启动配置中指定设备", "模拟器也会计入设备数量"]
    case "setup_required":
      return ["在安装 PhoneDive 的同一 Python 环境运行 phonedive setup", "安装完成后，点重新检测"]
    case "missing_adb", "adb_missing":
      return ["在 Mac 安装 Android 平台工具（ADB）", "安装完成后，重新检测连接"]
    default:
      return ["手机设置 → 关于手机，连续点按版本号开启开发者模式", "在开发者选项中打开 USB 调试", "用数据线连接 Mac，解锁手机并允许这台电脑调试"]
    }
  }
  init() {}
  init(_ packet: [String: Any]) {
    known = true
    selected = ["codex", "openai", "deepseek"].contains(packet["selected"] as? String ?? "")
      ? packet["selected"] as! String : ""
    engine = packet["engine"] as? String ?? ""
    selectionOrigin = packet["selection_origin"] as? String ?? ""
    configured = packet["configured"] as? Bool ?? false
    busy = packet["busy"] as? Bool ?? false
    message = packet["text"] as? String ?? "选择模型来源后即可开始"
    sources = (packet["sources"] as? [[String: Any]] ?? []).compactMap { row in
      guard let id = row["id"] as? String, ["codex", "openai", "deepseek"].contains(id) else { return nil }
      return ModelSource(id: id, available: row["available"] as? Bool ?? false,
        configured: row["configured"] as? Bool ?? false,
        recommended: row["recommended"] as? Bool ?? false, reason: row["reason"] as? String ?? "")
    }
    let codex = packet["codex"] as? [String: Any] ?? [:]
    codexInstalled = codex["installed"] as? Bool ?? false
    codexAuthenticated = codex["authenticated"] as? Bool ?? false
    codexAuthKind = codex["auth_kind"] as? String ?? "unknown"
    codexReason = codex["reason"] as? String ?? ""
    let device = packet["device"] as? [String: Any] ?? [:]
    deviceState = device["state"] as? String ?? "missing"
    deviceSteps = device["steps"] as? [String] ?? []
    voiceAvailable = (packet["voice"] as? [String: Any])?["available"] as? Bool ?? false
  }
}

// Only this small view observes level changes. Session never publishes PCM meters.
final class AudioMeter: ObservableObject {
  static let count = 30
  @Published private(set) var levels = Array(repeating: 0.0, count: count)
  private var generation: Int?
  func clear() { if levels.contains(where: { $0 != 0 }) { levels = Array(repeating: 0, count: Self.count) } }
  // Reset the generation only for a new bridge process, never for mic stop.
  func resetForBridge() { generation = nil; clear() }
  func receive(_ packet: [String: Any]) {
    if let next = packet["generation"] as? Int {
      if let generation, next < generation { return }
      if generation != next { clear(); generation = next }
    }
    guard packet["ready"] as? Bool != false,
      let batch = packet["levels"] as? [Double], !batch.isEmpty else { clear(); return }
    let incoming = batch.suffix(4).map { $0.isFinite ? min(1, max(0, $0)) : 0 }
    let next = Array((levels + incoming).suffix(Self.count))
    if next != levels { levels = next }
  }
}

struct AudioWaveform: View {
  @ObservedObject var meter: AudioMeter
  var body: some View {
    Canvas { context, size in
      let pitch = size.width / CGFloat(AudioMeter.count)
      let width = min(2, pitch * 0.6)
      for (index, level) in meter.levels.enumerated() {
        let height = 2 + (size.height - 2) * level
        let rect = CGRect(x: CGFloat(index) * pitch + (pitch - width) / 2,
                          y: (size.height - height) / 2, width: width, height: height)
        context.fill(Path(roundedRect: rect, cornerRadius: width / 2), with: .color(Color(nsColor: .systemBlue)))
      }
    }.frame(width: 112, height: 18)
      .accessibilityLabel("输入音频波形").accessibilityValue("显示最近一秒半的声音强弱")
      .allowsHitTesting(false)
  }
}

struct VoiceStatusBadge: View {
  var replay = false
  var body: some View {
    HStack(spacing: 6) {
      Circle().fill(Color(nsColor: .systemBlue)).frame(width: 4, height: 4)
      Text(replay ? "原速回放" : "正在听").font(.callout)
        .lineLimit(1).fixedSize(horizontal: true, vertical: false)
    }.foregroundStyle(Color(nsColor: .systemBlue))
      .padding(.vertical, 6).padding(.horizontal, 10)
      .background(Color(nsColor: .systemBlue).opacity(0.09), in: Capsule())
  }
}

struct TranscriptHeading: View {
  let meter: AudioMeter
  var listening: Bool
  var final = false
  var body: some View {
    Label(listening || !final ? "实时转写" : "你的指令",
          systemImage: listening || !final ? "mic.fill" : "text.bubble")
      .font(.callout)
      .foregroundStyle(listening || !final ? Color(nsColor: .systemBlue) : Color(nsColor: .secondaryLabelColor))
      .fixedSize(horizontal: true, vertical: false)
      .overlay(alignment: .trailing) {
        // An overlay keeps the caption/text/timeline geometry independent of audio.
        AudioWaveform(meter: meter).opacity(listening ? 1 : 0)
          .accessibilityHidden(!listening).offset(x: 122)
      }.frame(maxWidth: .infinity, alignment: .leading)
  }
}

final class Session: ObservableObject {
  let audioMeter = AudioMeter()
  var headerStatus: String {
    if !configured { return "选择模型来源后即可开始" }
    return state.isEmpty || (mic && state == "正在听") ? (iphone ? "iPhone 镜像" : "Android 手机协作") : state
  }
  @Published var setup = SetupSnapshot()
  @Published var showSettings = false
  @Published var showVoiceHelp = false
  @Published var codexModel = ""
  @Published var setupIssue = ""
  @Published var state = "正在检查连接"
  @Published var device = "连接安卓手机"
  @Published var iphone = false
  func switchPhone(_ useIPhone: Bool) {
    guard useIPhone != iphone else {return}
    iphone=useIPhone
    running=false
    mic=false
    answer="";notes="";transcript="";history=[];input=""
    highlightPoint=nil;actionCount=0
    receive(["kind":"disconnected","text":"正在切换设备"])
    send(["kind":"platform","target":useIPhone ? "iphone":"android","consent":true])
  }
  @Published var connected = false
  @Published var mic = false
  @Published var live = false
  @Published var modelName = ""
  @Published var direct = false
  @Published var videoActive = false
  @Published var hearing = ""
  @Published var transcript = ""
  @Published var answer = ""
  @Published var resultID = 0
  @Published var question = false
  @Published var notes = ""
  @Published var speechFinal = false
  @Published var memoryBusy = false
  @Published var memoryEpoch = 0
  @Published var lastContext = 0
  @Published var cachedInputs = 0
  @Published var totalInputs = 0
  @Published var highlightPoint: (x: CGFloat, y: CGFloat, w: CGFloat, h: CGFloat, label: String)?
  private var actorRequest: Int?
  private var drainingActors = Set<Int>()
  @Published var history: [Line] = []
  @Published var input = ""
  @Published var aspect: CGFloat = 0.45
  @Published var hasScreen = false
  @Published var configured = true
  @Published var actionCount = 0
  @Published var running = false
  var process = Process()
  let mirror = Mirror()
  private let inputPipe = Pipe()
  private let outputPipe = Pipe()
  private let queue = DispatchQueue(label: "PhoneDive.commands")
  private var started = false
  private var closing = false
  func start() {
    if started { return }
    audioMeter.resetForBridge()
    started = true
    mirror.send = { [weak self] obj in self?.send(obj) }
    guard let path = Bundle.main.path(forResource: "runtime", ofType: "plist"),
      let config = NSDictionary(contentsOfFile: path),
      let python = config["python"] as? String,
      let env = config["environment"] as? [String: String]
    else {
      state = "缺少运行配置"
      return
    }
    let folder=Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS")
    let embedded=Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/engine/PhoneDiveEngine")
    let portable=FileManager.default.isExecutableFile(atPath:embedded.path)
    process.executableURL = portable ? embedded : URL(fileURLWithPath: python)
    process.arguments = portable ? [] : ["-u", "-m", "phonedive.native_bridge"]
    process.environment = ProcessInfo.processInfo.environment.merging(env) { _, new in new }
    process.environment?["PHONEDIVE_MIRROR_HELPER"]=folder.appendingPathComponent("MirrorPipe").path
    if portable {
      let oldPath=process.environment?["PATH"] ?? "/usr/bin:/bin"
      process.environment?["PATH"]=folder.path+":/opt/homebrew/bin:/usr/local/bin:"+oldPath
      process.environment?["PHONEDIVE_PURE_VISION"]="1"
    }
    direct = process.environment?["PHONEDIVE_ENGINE"] == "live-video"
    let engine = process.environment?["PHONEDIVE_ENGINE"] ?? ""
    modelName = ["astra", "sol", "terra"].contains(engine) ? engine.capitalized : ""
    live = direct || process.environment?["PHONEDIVE_ENGINE"] == "gpt-live"
    process.standardOutput = outputPipe
    process.standardInput = inputPipe
    process.standardError = FileHandle.nullDevice
    process.terminationHandler = { [weak self] _ in
      DispatchQueue.main.async {
        if let self, !self.closing {
          self.state = "服务已断开，请重新启动"
          self.connected = false
          self.mic = false
          self.audioMeter.clear()
        }
      }
    }
    do { try process.run() } catch {
      state = "无法启动手机服务"
      return
    }
    // A locked login keychain can take minutes to answer. The mirror and
    // local controls have no dependency on a cloud credential.
    let checkLegacyKey = !live && modelName.isEmpty && engine != "codex"
    send(["kind": "setup", "key_pending": checkLegacyKey])
    if checkLegacyKey {
      DispatchQueue.global(qos: .userInitiated).async { [weak self] in
        let token = Self.readKey()
        DispatchQueue.main.async {
          self?.send(["kind": "setup", "key": token, "key_pending": false])
        }
      }
    }
    let out = outputPipe.fileHandleForReading
    DispatchQueue.global(qos: .userInitiated).async { [weak self] in
      var buf = Data()
      while true {
        let bytes = out.availableData
        if bytes.isEmpty { break }
        buf.append(bytes)
        while let i = buf.firstIndex(of: 10) {
          let data = buf[..<i]
          defer { buf.removeSubrange(...i) }
          guard let m = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            continue
          }
          if let encoded = m["image"] as? String, let data = Data(base64Encoded: encoded),
            let image = NSImage(data: data),
            let width = m["width"] as? Int, let height = m["height"] as? Int
          {
            DispatchQueue.main.async {
              guard let self else { return }
              let aspect = CGFloat(width) / CGFloat(max(height, 1))
              if self.aspect != aspect { self.aspect = aspect }
              self.mirror.size = [width, height]
              self.mirror.screen.image = image
              if !self.hasScreen { self.hasScreen = true }
            }
          } else {
            DispatchQueue.main.async { self?.receive(m) }
          }
        }
      }
    }
  }
  private static func readKey() -> String {
    let pathKey = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
      ".config/phonedive/deepseek.key")
    let key =
      (try? String(contentsOf: pathKey, encoding: .utf8))?.trimmingCharacters(
        in: .whitespacesAndNewlines) ?? ""
    var saved: CFTypeRef?
    let context = LAContext()
    context.interactionNotAllowed = true
    let query: [String: Any] = [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "org.phonedive.mac",
      kSecAttrAccount as String: "DEEPSEEK_API_KEY",
      kSecReturnData as String: true,
      kSecUseAuthenticationContext as String: context,
    ]
    var token = key
    if token.isEmpty && ProcessInfo.processInfo.environment["DEEPSEEK_API_KEY"] == nil
      && SecItemCopyMatching(query as CFDictionary, &saved) == errSecSuccess,
      let bytes = saved as? Data
    {
      token = String(data: bytes, encoding: .utf8) ?? ""
    }
    return token
  }
  func send(_ msg: [String: Any]) {
    guard process.isRunning, var bytes = try? JSONSerialization.data(withJSONObject: msg) else {
      return
    }
    bytes.append(10)
    let packet = bytes
    queue.async { [weak self] in try? self?.inputPipe.fileHandleForWriting.write(contentsOf: packet)
    }
  }
  func close() {
    closing = true
    audioMeter.clear()
    send(["kind": "close"])
    queue.sync { try? inputPipe.fileHandleForWriting.close() }
  }
  func receive(_ m: [String: Any], at timestamp: Date = Date()) {
    let value = m["text"] as? String ?? ""
    switch m["kind"] as? String {
    case "audio_level":
      if mic && connected && !closing { audioMeter.receive(m) }
    case "setup_status":
      setup = SetupSnapshot(m)
      configured = setup.configured
      if setup.selected != "codex" { setupIssue = "" }
      if setup.selected == "codex" {
        modelName = "Codex"
        direct = false
        live = false
      } else if setup.selected == "deepseek" {
        modelName = "DeepSeek"
        direct = false
        live = false
      } else if setup.selected == "openai" {
        direct = setup.engine == "live-video"
        live = direct || setup.engine == "gpt-live"
        modelName = ["astra", "sol", "terra"].contains(setup.engine) ? setup.engine.capitalized : "OpenAI"
      }
    case "codex_ready":
      modelName = "Codex"
      codexModel = m["model"] as? String ?? ""
      setupIssue = ""
    case "video": videoActive = m["on"] as? Bool ?? false
    case "configured": configured = true
    case "connected":
      connected = true
      device = value
      configured = m["configured"] as? Bool ?? false
      state = "准备就绪"
      memoryBusy = false
      memoryEpoch = 0
      lastContext = 0
      cachedInputs = 0
      totalInputs = 0
      actorRequest = nil
      drainingActors.removeAll()
      notes = ""
      transcript = ""
      answer = ""
      question = false
      running = false
    case "disconnected":
      audioMeter.clear()
      connected = false
      hasScreen = false
      state = value
      mirror.overlay.show(nil)
      mirror.screen.image = nil
      device = "等待连接"
    case "send":
      if m["lane"] as? String == "actor" { actorRequest = m["request"] as? Int }
    case "actor_ready":
      if let id = m["request"] as? Int { drainingActors.insert(id) }
    case "actor_tail_done":
      if let id = m["request"] as? Int { drainingActors.remove(id) }
    case "openai_usage", "flash_usage", "codex_usage":
      if let count = m["tokens"] as? Int, let id = m["request"] as? Int,
        id == actorRequest || drainingActors.contains(id)
      {
        if id == actorRequest { lastContext = count }
        if let cached = m["cached"] as? Int {
          cachedInputs += cached
          totalInputs += count
        }
      }
    case "compressing": memoryBusy = true
    case "compacted", "memory_fallback", "compression_failed":
      memoryBusy = false
      memoryEpoch = m["epoch"] as? Int ?? memoryEpoch
    case "state", "error", "codex_unavailable":
      let error = m["kind"] as? String != "state"
      if error, let code = m["code"] as? String {
        switch code {
        case "incompatible_cli": setupIssue = "当前 Codex 版本不支持手机视觉会话。请更新官方 Codex CLI 后重新打开应用，也可以在设置中选择已有 API 来源。"
        case "model_unavailable": setupIssue = "这个 Codex 账号目前没有可用的图像模型。请检查账号权限，或在设置中选择其他已配置来源。"
        case "not_logged_in": setupIssue = "Codex 登录已不可用。请到设置重新完成官方登录，再刷新检测。"
        case "not_installed": setupIssue = "未找到可运行的 Codex。请安装官方 Codex CLI 后重新检测，或切回已配置的 API 来源。"
        default: break
        }
      }
      let internalTerms = ["traceback", "exception", "error", "api_key", "bearer ", "/users/"]
      state = error && (value.isEmpty || internalTerms.contains(where: { value.lowercased().contains($0) }))
        ? "暂时无法完成，请检查连接或在设置中重新检测。" : value
      running = !error && !["等待指令", "等待补充"].contains(value)
    case "handoff_cleared":
      answer = ""
      question = false
    case "asr":
      let handoff = m["handoff"] as? Bool == true
      if question && !handoff {
        answer = ""
        question = false
      }
      highlightPoint = nil
      speechFinal = m["final"] as? Bool ?? true
      transcript = value
      notes = ""
      if !handoff {
        state = "已收到"
        running = true
      }
    case "listening": hearing = value
    case "mic":
      audioMeter.clear()
      mic = m["on"] as? Bool ?? false
      hearing = mic ? "连接语音中" : ""
    case "guide", "continue": notes = value
    case "highlight":
      let w = CGFloat(m["width"] as? Double ?? 1)
      let h = CGFloat(m["height"] as? Double ?? 1)
      let x = CGFloat(m["x"] as? Double ?? 0)
      let y = CGFloat(m["y"] as? Double ?? 0)
      highlightPoint = (x: x, y: y, w: max(1, w), h: max(1, h), label: value.isEmpty ? "点这里" : value)
      history.insert(Line(text: "圈出指引：\(value)", time: timestamp, gap: nil, hand: false, op: "O"), at: 0)
      if history.count > 300 { history.removeLast() }
      let captured = (x, y)
      DispatchQueue.main.asyncAfter(deadline: .now() + 6.5) { [weak self] in
        if let cur = self?.highlightPoint, cur.x == captured.0 && cur.y == captured.1 {
          self?.highlightPoint = nil
        }
      }
    case "answer", "question":
      resultID += 1
      answer = value
      state = m["kind"] as? String == "question" ? "等待确认" : "等待指令"
      question = m["kind"] as? String == "question"
      running = false
      notes = ""
    case "dispatch", "manual":
      let hand = m["kind"] as? String == "manual"
      mirror.overlay.show(hand ? nil : GestureCue(m, frame: mirror.size))
      if !hand { actionCount += 1 }
      history.insert(
        Line(
          text: value, time: timestamp, gap: m["gap"] as? Double, hand: hand,
          op: m["op"] as? String ?? ""), at: 0)
      if history.count > 300 { history.removeLast() }
      state = hand ? "你正在操作" : value
    default: break
    }
  }
  func refreshSetup() { send(["kind": "refresh_setup"]) }
  func chooseSource(_ source: String) {
    guard ["codex", "openai", "deepseek"].contains(source) else { return }
    var packet: [String: Any] = ["kind": "configure", "source": source, "consent": true]
    if source == "openai" && ["astra", "sol", "terra"].contains(setup.engine) {
      packet["engine"] = setup.engine
    }
    send(packet)
  }
  func loginCodex() { send(["kind": "login_codex", "consent": true]) }
  func speak() {
    if mic {
      send(["kind": "end"])
      return
    }
    if setup.known && !setup.voiceAvailable {
      showVoiceHelp = true
      return
    }
    guard connected && configured else { return }
    AVCaptureDevice.requestAccess(for: .audio) { [weak self] allowed in
      DispatchQueue.main.async {
        if allowed { self?.send(["kind": "speak"]) } else { self?.state = "请在系统设置中允许麦克风" }
      }
    }
  }
  func submit() {
    guard connected, configured, !input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
    send(["kind": "text", "text": input])
    input = ""
  }
}

private let blue = Color(nsColor: NSColor(name:nil){ appearance in
  appearance.bestMatch(from:[.aqua,.darkAqua]) == .darkAqua
    ? NSColor(srgbRed:0.51,green:0.79,blue:1,alpha:1)
    : NSColor(srgbRed:0.14,green:0.28,blue:0.53,alpha:1)
})
private let subdued = Color(nsColor: .secondaryLabelColor)

extension View {
  fileprivate func panel(_ radius: CGFloat = 18) -> some View {
    let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
    return background(.thinMaterial, in: shape)
      .overlay(shape.strokeBorder(.white.opacity(0.55), lineWidth: 1))
      .shadow(color: .black.opacity(0.045), radius: 9, y: 3)
  }
}

struct SetupPrimaryStyle: ButtonStyle {
  @Environment(\.isEnabled) private var enabled
  func makeBody(configuration: Configuration) -> some View {
    configuration.label.font(.system(size: 14, weight: .semibold))
      .foregroundStyle(.white).padding(.horizontal, 15).padding(.vertical, 10)
      .background((enabled ? blue : Color.gray).opacity(configuration.isPressed ? 0.78 : 1),
                  in: RoundedRectangle(cornerRadius: 10))
  }
}

struct DeviceSetupCard: View {
  @ObservedObject var s: Session
  var body: some View {
    VStack(alignment: .leading, spacing: 20) {
      HStack {
        Image(systemName: s.setup.deviceState == "unauthorized" ? "checkmark.shield" : "cable.connector")
          .font(.system(size: 28, weight: .medium)).foregroundStyle(blue)
          .frame(width: 58, height: 58).background(blue.opacity(0.08), in: RoundedRectangle(cornerRadius: 18))
        Spacer()
      }
      VStack(alignment: .leading, spacing: 8) {
        Text(s.setup.deviceTitle).font(.system(size: 19, weight: .semibold))
        Text("设置好后，手机画面会出现在这里。")
          .font(.callout).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
      }
      VStack(alignment: .leading, spacing: 17) {
        ForEach(Array(s.setup.instructions.enumerated()), id: \.offset) { row in
          HStack(alignment: .top, spacing: 9) {
            Text("\(row.offset + 1)").font(.caption.weight(.semibold))
              .frame(width: 21, height: 21).background(blue.opacity(0.09), in: Circle()).foregroundStyle(blue)
            Text(row.element).font(.system(size: 12)).foregroundStyle(subdued)
              .fixedSize(horizontal: false, vertical: true)
          }
        }
      }
      Button { s.refreshSetup() } label: {
        Label("重新检测", systemImage: "arrow.clockwise")
      }.buttonStyle(.bordered).controlSize(.regular)
      Text("模拟器通过本机 ADB 连接，无需 USB。")
        .font(.caption).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
    }.padding(23).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
  }
}

struct ModelSetupCard: View {
  @ObservedObject var s: Session
  var settings = false
  @State private var selection = ""
  @State private var temporaryKey = ""
  private var chosen: String { selection.isEmpty ? s.setup.preferredSource : selection }
  private var current: ModelSource { s.setup.source(chosen) }
  private var codexReady: Bool {
    s.setup.codexAuthenticated && s.setup.codexAuthKind == "chatgpt"
  }
  private func status(_ source: ModelSource) -> String {
    if source.id == "codex" {
      if !s.setup.codexInstalled { return "尚未安装" }
      if codexReady { return "已登录" }
      return s.setup.codexAuthKind == "api_key" ? "需 ChatGPT 登录" : "待登录"
    }
    return source.configured ? "已配置" : "需要 API Key"
  }
  private func sourceRow(_ id: String) -> some View {
    let source = s.setup.source(id)
    return Button { selection = id } label: {
      HStack(spacing: 11) {
        Image(systemName: chosen == id ? "largecircle.fill.circle" : "circle")
          .font(.system(size: 18)).foregroundStyle(chosen == id ? blue : subdued)
        VStack(alignment: .leading, spacing: 3) {
          HStack(spacing: 6) {
            Text(source.title).font(.system(size: 14, weight: .medium)).foregroundStyle(.primary)
            if source.recommended {
              Text("推荐").font(.system(size: 10, weight: .medium)).foregroundStyle(blue)
                .padding(.horizontal, 5).padding(.vertical, 2).background(blue.opacity(0.08), in: Capsule())
            }
          }
          Text(id == "codex" ? "沿用本机官方 Codex，无需另填 API Key" : "使用你自己的服务密钥")
            .font(.system(size: 11)).foregroundStyle(subdued)
        }
        Spacer(minLength: 0)
        Text(status(source)).font(.system(size: 11)).foregroundStyle(source.configured || (id == "codex" && codexReady) ? Color.green : subdued)
      }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
        .background(chosen == id ? blue.opacity(0.045) : Color.clear, in: RoundedRectangle(cornerRadius: 13))
        .overlay(RoundedRectangle(cornerRadius: 13).strokeBorder(chosen == id ? blue.opacity(0.42) : Color.secondary.opacity(0.18)))
        .contentShape(RoundedRectangle(cornerRadius: 13))
    }.buttonStyle(.plain)
  }
  @ViewBuilder private var action: some View {
    if !temporaryKey.isEmpty && chosen != "codex" {
      Button("仅本次使用") {
        s.send(["kind":"session_key","key":temporaryKey,"source":chosen,"consent":true])
        temporaryKey=""
        s.showSettings=false
      }.buttonStyle(SetupPrimaryStyle()).disabled(s.setup.busy)
    } else if s.setup.configured && chosen == s.setup.selected && settings {
      Button("完成") { s.showSettings = false }
        .buttonStyle(SetupPrimaryStyle())
    } else if chosen == "codex" && !s.setup.codexInstalled {
      Link("安装官方 Codex CLI", destination: URL(string: "https://developers.openai.com/codex/cli/")!)
        .buttonStyle(SetupPrimaryStyle())
    } else if chosen == "codex" && !codexReady {
      Button("登录并使用 Codex") { s.loginCodex() }
        .buttonStyle(SetupPrimaryStyle()).disabled(s.setup.busy)
    } else if current.configured || (chosen == "codex" && codexReady) {
      Button(chosen == "codex" ? "使用本机 Codex" : "使用 \(current.title)") {
        s.chooseSource(chosen)
        s.showSettings = false
      }.buttonStyle(SetupPrimaryStyle()).disabled(s.setup.busy)
    } else {
      Button("配置后重新检测") { s.refreshSetup() }
        .buttonStyle(SetupPrimaryStyle()).disabled(s.setup.busy)
    }
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      if !settings {
        VStack(alignment: .leading, spacing: 6) {
          Text("用你已有的账号开始").font(.system(size: 21, weight: .semibold))
          Text("选择模型来源，随后即可输入文字操作手机。")
            .font(.callout).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
        }
      }
      VStack(spacing: 8) {
        sourceRow("codex")
        sourceRow("openai")
        sourceRow("deepseek")
      }
      if chosen == "codex" {
        Text("经你确认后使用本机 Codex 的 ChatGPT 登录。任务与所选手机画面将交给该服务，按账号可用模型、额度和服务规则运行。")
          .font(.system(size: 11)).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
      } else {
        VStack(alignment: .leading, spacing: 5) {
          SecureField("本次使用的 API Key，退出即清除",text:$temporaryKey)
            .textFieldStyle(.roundedBorder).onChange(of:chosen){_,_ in temporaryKey=""}
          Text("任务和手机截图发给所选模型。也可用环境变量或本机文件。")
          Text("~/.config/phonedive/\(chosen == "openai" ? "openai" : "deepseek").key")
            .font(.system(size: 11, design: .monospaced)).textSelection(.enabled)

        }.font(.system(size: 11)).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
      }
      HStack {
        action
        Spacer(minLength: 0)
        Button { s.refreshSetup() } label: { Image(systemName: "arrow.clockwise") }
          .buttonStyle(.plain).foregroundStyle(subdued).help("刷新本机配置")
      }
      if s.setup.busy || !s.setup.message.isEmpty {
        HStack(alignment: .top, spacing: 8) {
          if s.setup.busy { ProgressView().controlSize(.small) }
          Text(s.setup.message.isEmpty ? "正在检查或等待官方 Codex 登录，请完成授权后刷新。" : s.setup.message)
            .font(.caption).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
        }
      }
      if chosen == "codex" && !codexReady && !s.setup.codexReason.isEmpty {
        Text(s.setup.codexReason).font(.caption).foregroundStyle(subdued)
          .fixedSize(horizontal: false, vertical: true)
      }
      if settings && s.setup.selectionOrigin == "environment" {
        Text("启动配置指定了模型。此处可切换本次来源，重新打开仍优先使用启动配置。要永久更改，请移除 PHONEDIVE_ENGINE 后重新构建。")
          .font(.caption).foregroundStyle(subdued).fixedSize(horizontal: false, vertical: true)
      }
      if settings && s.running {
        Text("切换模型来源会停止当前操作。")
          .font(.caption).foregroundStyle(subdued)
      }
      Divider()
      Label(s.setup.voiceAvailable ? "语音已配置，也可以直接打字" : "语音可选，输入文字不需要语音密钥", systemImage: "text.bubble")
        .font(.system(size: 11)).foregroundStyle(subdued)
      if settings && !s.setup.voiceAvailable {
        Text("如需麦克风，安装可选 voice 依赖并配置百炼转写。")
          .font(.caption).foregroundStyle(subdued)
      }
    }.padding(18).panel()
  }
}

// One automatic expansion per delivered result; a manual choice always wins.
struct ResultPresentation {
  private(set) var id = -1
  private(set) var expanded = false
  private var decided = false

  mutating func receive(_ result: Int) {
    guard result != id else { return }
    id = result
    expanded = false
    decided = false
  }
  mutating func measure(_ result: Int, content: CGFloat, visible: CGFloat, final: Bool) {
    receive(result)
    guard final, !decided, content > 0, visible > 0 else { return }
    if content > visible + 1 {
      expanded = true
      decided = true
    }
  }
  mutating func toggle() {
    expanded.toggle()
    decided = true
  }
  mutating func resume() {
    expanded = false
    decided = true
  }
}

private struct ResultExtent: Equatable {
  var id: Int
  var height: CGFloat
  var bottom: CGFloat = 0
}
private struct ResultContent: PreferenceKey {
  static var defaultValue: ResultExtent? = nil
  static func reduce(value: inout ResultExtent?, nextValue: () -> ResultExtent?) {
    value = nextValue() ?? value
  }
}
private struct ResultViewport: PreferenceKey {
  static var defaultValue: ResultExtent? = nil
  static func reduce(value: inout ResultExtent?, nextValue: () -> ResultExtent?) {
    value = nextValue() ?? value
  }
}

struct Studio: View {
  @ObservedObject var s: Session
  var replay = false
  var startsSession = true
  @State private var result = ResultPresentation()
  @State private var confirmMirror = false
  @State private var showDetails = false
  @State private var contentExtent: ResultExtent?
  @State private var viewportExtent: ResultExtent?
  private var expandedResult: Bool { result.expanded }
  private var moreResultBelow: Bool {
    guard let contentExtent, let viewportExtent,
      contentExtent.id == s.resultID, viewportExtent.id == s.resultID else { return false }
    return contentExtent.bottom > viewportExtent.height + 2
  }
  private func measureResult() {
    guard let contentExtent, let viewportExtent,
      contentExtent.id == s.resultID, viewportExtent.id == s.resultID else { return }
    result.measure(s.resultID, content: contentExtent.height, visible: viewportExtent.height,
                   final: !s.running && !s.question)
  }
  @Environment(\.colorScheme) var scheme
  static let stamp: DateFormatter = {
    let f = DateFormatter()
    f.dateFormat = "HH:mm:ss"
    return f
  }()
  private var accent: Color { s.question ? .orange : blue }
  private var backdrop: some View {
    ZStack {
      Color(nsColor: .windowBackgroundColor)
      LinearGradient(
        colors: [Color(red:0.48,green:0.76,blue:0.9).opacity(0.31), blue.opacity(0.075), .clear, .indigo.opacity(0.16)],
        startPoint: .topLeading, endPoint: .bottomTrailing)
      RadialGradient(
        colors: [.white.opacity(scheme == .dark ? 0.045 : 0.83), .clear], center: .topTrailing,
        startRadius: 0, endRadius: 580)
    }.ignoresSafeArea()
  }
  func nav(_ icon: String, _ hint: String, _ code: Int) -> some View {
    Button {
      s.send(["kind": "key", "code": code])
    } label: {
      Image(systemName: icon).font(.system(size: 14, weight: .medium)).frame(width: 46, height: 32)
        .contentShape(Rectangle())
    }.buttonStyle(.plain).help(hint).accessibilityLabel(hint).disabled(!s.connected)
  }
  private var mirrorSetup: some View {
    VStack(alignment:.leading,spacing:15) {
      Image(systemName:"iphone.gen3.radiowaves.left.and.right").font(.system(size:34)).foregroundStyle(blue)
      Text("连接 iPhone").font(.title2.weight(.semibold))
      Text("在 Mac 打开「iPhone 镜像」，按苹果提示完成连接。把锁定的手机放在附近，保持一个竖屏镜像窗口可见。")
      Button("打开 iPhone 镜像"){
        if let url=NSWorkspace.shared.urlForApplication(withBundleIdentifier:"com.apple.ScreenContinuity"){
          NSWorkspace.shared.open(url)
        }
      }.buttonStyle(.borderedProminent).tint(blue)
      Text("允许 PhoneDive 录制屏幕和使用辅助功能。更改权限后可能需要重新打开应用。").foregroundStyle(subdued)
      HStack {
        Button("屏幕录制"){CGRequestScreenCaptureAccess()}
        Button("辅助功能"){
          let options=["AXTrustedCheckOptionPrompt":true] as CFDictionary
          _=AXIsProcessTrustedWithOptions(options)
        }
      }
      if s.setup.deviceState=="mirror" {Text(s.setup.deviceSteps.first ?? "").font(.caption).foregroundStyle(subdued)}
    }.font(.callout).fixedSize(horizontal:false,vertical:true).padding(20)
  }
  var phone: some View {
    VStack(spacing: 15) {
      if replay {
        Label(s.device,systemImage:"smartphone").font(.headline).foregroundStyle(subdued)
      }else{
        HStack(spacing:10) {
          Picker("设备",selection:Binding(get:{s.iphone},set:{ choose in
            if choose {confirmMirror=true} else {s.switchPhone(false)}
          })){
            Text("Android").tag(false)
            Text("iPhone").tag(true)
          }.labelsHidden().pickerStyle(.segmented)
          Circle().fill(s.connected ? Color.green:Color.orange).frame(width:7,height:7)
          Text(s.connected ? (s.iphone ? "镜像":"USB"):"待连接").font(.caption).foregroundStyle(subdued)
        }
      }
      GeometryReader { geo in
        let ratio = s.hasScreen ? s.aspect : geo.size.width/max(1,geo.size.height)
        let margin: CGFloat=s.hasScreen ? 8:0
        let width = max(1,min(geo.size.width-margin,(geo.size.height-margin)*ratio))
        ZStack {
          Color.black
          PhoneView(mirror: s.mirror)
          if !s.hasScreen {
            Group {
              if s.iphone {mirrorSetup} else {DeviceSetupCard(s:s)}
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
              .background(Color(nsColor: .windowBackgroundColor))
          }
          if let hp = s.highlightPoint, s.hasScreen {
            let px = width * (hp.x / hp.w)
            let py = (width / ratio) * (hp.y / hp.h)
            ZStack {
              Circle().stroke(Color.orange.opacity(0.45), lineWidth: 9).frame(width: 56, height: 56)
              Circle().stroke(Color.orange, lineWidth: 3).frame(width: 44, height: 44)
              Circle().fill(Color.white).frame(width: 6, height: 6)
              Text(hp.label).font(.caption.weight(.semibold)).foregroundStyle(.white)
                .padding(.horizontal, 10).padding(.vertical, 5)
                .background(Color.black.opacity(0.82), in: Capsule())
                .overlay(Capsule().strokeBorder(Color.orange.opacity(0.7), lineWidth: 1))
                .offset(y: py > 80 ? -42 : 42)
            }.position(x: px, y: py).allowsHitTesting(false).transition(.scale.combined(with: .opacity))
          }
        }.frame(width: width, height: width / ratio)
          .clipShape(RoundedRectangle(cornerRadius: s.hasScreen ? 0 : 18, style: .continuous))
          .padding(s.hasScreen ? 4 : 0)
          .overlay(
            RoundedRectangle(cornerRadius: s.hasScreen ? 6 : 18, style: .continuous).strokeBorder(
              s.running || s.mic
                ? AnyShapeStyle(LinearGradient(colors: s.mic && !s.running ? [.teal, .cyan, .blue] : [.blue, .indigo, .cyan], startPoint: .topLeading, endPoint: .bottomTrailing))
                : AnyShapeStyle(.black.opacity(0.24)),
              lineWidth: s.running || s.mic ? 2.5 : 1)
          )
          .shadow(color: (s.running || s.mic ? (s.mic && !s.running ? Color.teal : Color.blue) : Color.black).opacity(s.running || s.mic ? 0.34 : 0.18), radius: s.running || s.mic ? 22 : 13, y: 6)
          .animation(.easeInOut(duration: 0.25), value: s.running)
          .animation(.easeInOut(duration: 0.25), value: s.mic)
          .position(x: geo.size.width / 2, y: geo.size.height / 2)
      }
      HStack(spacing: 5) {
        nav("chevron.left", "返回", 4)
        nav("circle", "回到桌面", 3)
        nav("rectangle.on.rectangle", "最近任务", 187)
        Divider().frame(height: 14)
        if s.iphone { nav("magnifyingglass","搜索",84) } else {nav("sun.max", "唤醒手机屏幕", 224)}
      }.padding(.horizontal, 6).padding(.vertical, 2).panel(22)
        .help(s.hasScreen ? "完整画面  \(s.mirror.size[0]) × \(s.mirror.size[1])":"等待连接")
    }.padding(.horizontal, 22).padding(.vertical, 18)
  }
  var resultText: Text {
    if var formatted = try? AttributedString(
      markdown: s.answer, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))
    {
      formatted.link = nil
      return Text(formatted)
    }
    return Text(verbatim: s.answer)
  }
  var answer: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Label(
          s.question ? "需要你确认" : (s.running ? "上次结果" : "最终结果"),
          systemImage: s.question ? "questionmark.circle.fill" : "checkmark.circle.fill"
        )
        .font(.headline).foregroundStyle(s.running ? subdued : accent)
        Spacer()
        Button { result.toggle() } label: {
          Text(expandedResult ? "收起看记录" : "展开全文")
            .padding(.horizontal, 8).padding(.vertical, 6)
            .contentShape(Rectangle())
        }.font(.callout).buttonStyle(.plain).foregroundStyle(blue)
          .help(expandedResult ? "缩回结果并显示操作记录" : "为结果腾出更多阅读空间")
      }
      ScrollView {
        resultText.font(.system(size: 15)).lineSpacing(4).frame(
          maxWidth: .infinity, alignment: .leading
        )
        .textSelection(.enabled)
        .background(GeometryReader { geo in
          Color.clear.preference(key: ResultContent.self,
            value: ResultExtent(id: s.resultID, height: geo.size.height,
                                bottom: geo.frame(in: .named("result-scroll")).maxY))
        })
      }.id(s.resultID)
        .scrollIndicators(.visible)
        .coordinateSpace(name: "result-scroll")
        .frame(maxHeight: expandedResult ? .infinity : (s.running ? 63 : 380))
        .fixedSize(horizontal: false, vertical: !expandedResult)
        .background(GeometryReader { geo in
          Color.clear.preference(key: ResultViewport.self,
            value: ResultExtent(id: s.resultID, height: geo.size.height))
        })
      if moreResultBelow {
        Label("向下滚动查看其余内容", systemImage: "chevron.down")
          .font(.caption).foregroundStyle(subdued)
          .frame(maxWidth: .infinity)
      }
    }.onPreferenceChange(ResultContent.self) { value in
      contentExtent = value
      measureResult()
    }.onPreferenceChange(ResultViewport.self) { value in
      viewportExtent = value
      measureResult()
    }.onChange(of: s.resultID) { _, id in result.receive(id) }
      .padding(16)
      .background(accent.opacity(s.running ? 0.015 : 0.065), in: RoundedRectangle(cornerRadius: 18))
      .overlay(RoundedRectangle(cornerRadius: 18).strokeBorder(accent.opacity(0.22)))
      .panel()
  }
  func symbol(_ line: Line) -> String {
    if line.hand { return "cursorarrow" }
    switch line.op {
    case "B": return "chevron.left"
    case "H": return "house"
    case "A": return "app"
    case "I": return "keyboard"
    case "N": return "arrow.up"
    case "P": return "arrow.down"
    case "S": return "arrow.up.and.down"
    case "O": return "scope"
    default: return "hand.tap"
    }
  }
  var timeline: some View {
    VStack(spacing: 10) {
      HStack {
        Text("操作记录").font(.headline)
        Spacer()
        if s.memoryBusy { Image(systemName: "clock.arrow.circlepath").help("整理历史") }
        Text("\(s.actionCount) 次").foregroundStyle(subdued).font(.caption)
        Button{showDetails.toggle()} label:{Image(systemName:"chart.bar.xaxis")}.buttonStyle(.plain).help("显示用量统计")
      }
      if s.history.isEmpty {
        VStack(spacing: 12) {
          Spacer()
          Image(systemName:"waveform.badge.mic").font(.system(size:32,weight:.light))
            .foregroundStyle(blue).padding(16).background(blue.opacity(0.08),in:Circle())
          Text("想让手机做点什么？").font(.title3.weight(.semibold)).foregroundStyle(.primary)
          Text("直接点左边的屏幕，或选一句试试").font(.callout)
          ForEach(["现在几点了？打开时钟看看","打开日历，看看这周日是几号"],id:\.self){ task in
            Button {s.input=task} label:{
              HStack {
                Image(systemName:task.contains("日历") ? "calendar":"clock")
                Text(task).lineLimit(1).minimumScaleFactor(0.8)
                Spacer()
                Image(systemName:"arrow.down.left").font(.caption)
              }.padding(11).background(blue.opacity(0.06),in:RoundedRectangle(cornerRadius:12))
            }.buttonStyle(.plain).foregroundStyle(blue)
          }
          Spacer()
        }.foregroundStyle(subdued)
      } else {
        ScrollView {
          LazyVStack(spacing: 0) {
            ForEach(s.history) { line in
              let latest = s.history.first?.id == line.id
              HStack(spacing: 11) {
                Image(systemName: symbol(line)).frame(width: 18).foregroundStyle(
                  latest ? blue : subdued)
                Text(line.text).lineLimit(1).fontWeight(latest ? .medium : .regular)
                Spacer(minLength: 0)
                if let gap = line.gap {
                  Text(String(format: "%.2f s", gap)).monospacedDigit().font(.callout)
                    .foregroundStyle(latest ? blue : subdued)
                }
                Text(Studio.stamp.string(from: line.time)).monospacedDigit().font(.caption)
                  .foregroundStyle(subdued)
              }.padding(.vertical, 9)
              Divider().opacity(0.36)
            }
          }
        }
      }
    }.padding(.horizontal, 17).padding(.top, 15).padding(.bottom, 6).panel()
  }
  var composer: some View {
    HStack(spacing: 10) {
      TextField(s.mic ? "随时说话，也可以打字" : (!s.connected ? "连接手机后即可输入" : (!s.configured ? "先选择模型来源" : "告诉我想做什么")), text: $s.input)
        .textFieldStyle(.plain).onSubmit { s.submit() }.font(.system(size: 15))
        .disabled(!s.configured)
      if (s.running || s.videoActive) && !s.mic {
        Button {
          s.send(["kind": "end"])
        } label: {
          Image(systemName: "xmark.circle.fill").font(.title2)
        }
        .buttonStyle(.plain).help("停止操作")
      }
      if !s.input.isEmpty {
        Button {
          s.submit()
        } label: {
          Image(systemName: "arrow.up.circle.fill").font(.title2).foregroundStyle(blue)
        }
        .buttonStyle(.plain).help("发送")
      }
      Button {
        s.speak()
      } label: {
        Image(systemName: s.mic ? "xmark" : "mic.fill").font(.system(size: 16, weight: .semibold))
          .frame(width: 38, height: 38).foregroundStyle(.white)
          .background((s.mic ? Color(nsColor: .systemRed) : blue).gradient, in: Circle())
      }.buttonStyle(.plain).help(s.mic ? "结束语音和当前操作" : "开始连续语音")
    }.padding(.vertical, 8).padding(.leading, 18).padding(.trailing, 8)
      .panel(27).overlay(Capsule().strokeBorder(blue.opacity(s.mic ? 0.44 : 0.12)))
      .disabled(!s.connected && !s.mic)
  }
  var header: some View {
    HStack(spacing: 10) {
      Image(systemName: "water.waves").font(.title2).foregroundStyle(.white)
        .frame(width: 36, height: 36).background(
          blue.gradient, in: RoundedRectangle(cornerRadius: 11))
      VStack(alignment: .leading, spacing: 3) {
        HStack(alignment: .firstTextBaseline, spacing: 7) {
          Text("PhoneDive").font(.system(size: 20, weight: .semibold))
            .lineLimit(1).fixedSize(horizontal: true, vertical: false)
          if !s.modelName.isEmpty || s.live {
            Text(s.modelName.isEmpty ? "GPT-Live" : s.modelName).font(.callout).foregroundStyle(
              subdued).lineLimit(1).truncationMode(.middle).minimumScaleFactor(0.85)
              .fixedSize(horizontal: s.modelName.count <= 12, vertical: false)
              .help(s.codexModel.isEmpty ? s.modelName : s.codexModel)
          }
        }
        Text(s.headerStatus)
          .font(.callout).foregroundStyle(subdued).lineLimit(1)
          .truncationMode(.tail).help(s.state)
      }.layoutPriority(1)
      Spacer(minLength: 0)
      if s.setup.known {
        Button { s.showSettings = true } label: {
          Image(systemName: "slider.horizontal.3").font(.system(size: 15)).frame(width: 30, height: 30)
        }.buttonStyle(.plain).foregroundStyle(subdued).help("模型与语音设置")
      }
      if s.mic || replay {
        VoiceStatusBadge(replay: replay)
          .help(replay ? "原速事件回放" : s.hearing)
      }
    }.frame(height: 51)
  }
  var body: some View {
    HStack(spacing: 0) {
      phone.frame(minWidth: 290, idealWidth: 344, maxWidth: 510)
        .background(blue.opacity(0.045))
      Divider().opacity(0.45)
      VStack(alignment: .leading, spacing: 14) {
        header
        if !s.setupIssue.isEmpty {
          VStack(alignment: .leading, spacing: 10) {
            Label("需要检查模型设置", systemImage: "info.circle").font(.headline)
            Text(s.setupIssue).font(.callout).fixedSize(horizontal: false, vertical: true)
            HStack {
              Button("打开设置") { s.showSettings = true }
              Button("重新检测") { s.refreshSetup() }
            }.buttonStyle(.bordered)
          }.padding(15).frame(maxWidth: .infinity, alignment: .leading).panel()
        }
        if s.mic || !s.transcript.isEmpty {
          VStack(alignment: .leading, spacing: 6) {
            TranscriptHeading(meter: s.audioMeter, listening: s.mic && s.connected,
                              final: s.speechFinal)
            Text(s.transcript.isEmpty ? "等待你说话…" : s.transcript)
              .font(.system(size: 16, weight: .medium)).lineSpacing(3).lineLimit(3)
              .foregroundStyle(s.transcript.isEmpty ? subdued : Color.primary)
              .textSelection(.enabled)
          }.frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 3)
        }
        if !s.answer.isEmpty { answer }
        if !s.notes.isEmpty {
          DisclosureGroup("当前计划") {
            ScrollView {
              Text(s.notes).font(.callout).foregroundStyle(subdued).textSelection(.enabled)
            }.frame(maxHeight: 78)
          }.font(.callout).tint(blue)
        }
        if s.setup.needsChoice {
          ModelSetupCard(s: s)
          Spacer(minLength: 0)
        } else if !expandedResult || s.answer.isEmpty {
          timeline.frame(minHeight: 82, maxHeight: .infinity)
        }
        if showDetails && s.lastContext > 0 {
          HStack(spacing: 12) {
            Text(String(format: "快轨 %.1fk", Double(s.lastContext) / 1000))
            if s.totalInputs > 0 {
              Text(
                String(format: "缓存 %.1f%%", 100 * Double(s.cachedInputs) / Double(s.totalInputs)))
            }
            Spacer()
            Text("历史第 \(s.memoryEpoch+1) 段")
          }.font(.caption.monospacedDigit()).foregroundStyle(subdued).padding(.horizontal, 5)
            .help("快轨最近一次输入 token 数及本次连接累计缓存读取占比")
        }
        if s.direct {
          Text(s.videoActive ? "正在向 GPT-Live 共享手机画面 · 点 × 停止" : "发送文字或开启语音即共享手机画面给 GPT-Live").font(
            .caption
          ).foregroundStyle(subdued)
        }
        composer
      }.onChange(of: s.running) { _, active in if active { result.resume() } }
        .frame(minWidth: 349, idealWidth: 412, maxWidth: .infinity).padding(.horizontal, 21).padding(
          .vertical, 20)
    }.background(backdrop).frame(minWidth: 738, minHeight: 646)
      .sheet(isPresented: $s.showSettings) {
        VStack(alignment: .leading, spacing: 16) {
          HStack {
            Text("模型与语音").font(.title2.weight(.semibold))
            Spacer()
            Button("完成") { s.showSettings = false }.keyboardShortcut(.cancelAction)
          }
          ModelSetupCard(s: s, settings: true)
        }.padding(24).frame(width: 430)
      }
      .alert("切换到 iPhone 镜像？",isPresented:$confirmMirror){
        Button("取消",role:.cancel){}
        Button("切换设备"){s.switchPhone(true)}
      }message:{
        Text("切换将停止当前任务。镜像模式需要 macOS 15 或更高版本。只捕获苹果的镜像窗口，执行任务时画面会发给你选择的模型。请自己处理登录、授权和付款。")
      }
      .alert("语音是可选项", isPresented: $s.showVoiceHelp) {
        Button("知道了", role: .cancel) {}
        Button("查看设置") { s.showSettings = true }
      } message: {
        Text("可以直接打字使用手机助手。开启麦克风前，需另行配置语音转写服务。")
      }
      .onAppear { if !replay && startsSession { s.start() } }
  }
}
#if !REPLAY
final class Delegate: NSObject, NSApplicationDelegate {
  let session = Session()
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
  func applicationWillTerminate(_ n: Notification) { session.close() }
}
@main struct PhoneDive: App {
  @NSApplicationDelegateAdaptor(Delegate.self) var delegate
  var body: some Scene {
    Window("PhoneDive", id: "main") {
      Studio(s: delegate.session)
    }.defaultSize(width: 836, height: 780).windowResizability(.contentMinSize)
  }
}
#endif
