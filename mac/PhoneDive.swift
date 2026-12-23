import AVFoundation
import AppKit
import Security
import SwiftUI

struct Line: Identifiable {
  let id = UUID()
  let text: String
  let time: Date
  let gap: Double?
  let hand: Bool
}

final class Mirror: NSView {
  let screen = NSImageView()
  var send: ([String: Any]) -> Void = { _ in }
  var size = [0, 0]
  var holding = false
  var wheel: NSPoint?
  var lift: DispatchWorkItem?
  override init(frame: NSRect) {
    super.init(frame: frame)
    screen.imageScaling = .scaleProportionallyUpOrDown
    addSubview(screen)
  }
  required init?(coder: NSCoder) { fatalError() }
  override var isFlipped: Bool { true }
  override var intrinsicContentSize: NSSize {
    NSSize(width: NSView.noIntrinsicMetric, height: NSView.noIntrinsicMetric)
  }
  override func layout() {
    super.layout()
    screen.frame = bounds
  }
  override func hitTest(_ point: NSPoint) -> NSView? { super.hitTest(point) == nil ? nil : self }
  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
  func location(_ event: NSEvent) -> NSPoint? {
    guard size[0] > 0, bounds.width > 0, bounds.height > 0 else { return nil }
    let factor = min(bounds.width / CGFloat(size[0]), bounds.height / CGFloat(size[1]))
    let w = CGFloat(size[0]) * factor
    let h = CGFloat(size[1]) * factor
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

final class Session: ObservableObject {
  @Published var state = "连接中"
  @Published var device = "连接安卓手机"
  @Published var connected = false
  @Published var mic = false
  @Published var live = false
  @Published var modelName = ""
  @Published var direct = false
  @Published var videoActive = false
  @Published var hearing = ""
  @Published var transcript = ""
  @Published var answer = ""
  @Published var question = false
  @Published var notes = ""
  @Published var speechFinal = false
  @Published var memoryBusy = false
  @Published var memoryEpoch = 0
  @Published var lastContext = 0
  @Published var cachedInputs = 0
  @Published var totalInputs = 0
  private var actorRequest: Int?
  @Published var history: [Line] = []
  @Published var input = ""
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
    process.executableURL = URL(fileURLWithPath: python)
    process.arguments = ["-u", "-m", "phonedive.native_bridge"]
    process.environment = ProcessInfo.processInfo.environment.merging(env) { _, new in new }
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
        }
      }
    }
    do { try process.run() } catch {
      state = "无法启动手机服务"
      return
    }
    // A locked login keychain can take minutes to answer. The mirror and
    // local controls have no dependency on a cloud credential.
    send(["kind": "setup"])
    if !live && modelName.isEmpty {
      DispatchQueue.global(qos: .userInitiated).async { [weak self] in
        let token = Self.readKey()
        if !token.isEmpty {
          DispatchQueue.main.async { self?.send(["kind": "setup", "key": token]) }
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
    let query: [String: Any] = [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "org.phonedive.mac",
      kSecAttrAccount as String: "DEEPSEEK_API_KEY",
      kSecReturnData as String: true,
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
    send(["kind": "close"])
    queue.sync { try? inputPipe.fileHandleForWriting.close() }
  }
  func receive(_ m: [String: Any]) {
    let value = m["text"] as? String ?? ""
    switch m["kind"] as? String {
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
      notes = ""
      transcript = ""
      answer = ""
      question = false
      running = false
    case "disconnected":
      connected = false
      hasScreen = false
      state = value
      mirror.screen.image = nil
      device = "等待连接"
    case "send":
      if m["lane"] as? String == "actor" { actorRequest = m["request"] as? Int }
    case "openai_usage", "flash_usage":
      if let count = m["tokens"] as? Int, let id = m["request"] as? Int, id == actorRequest {
        lastContext = count
        if let cached = m["cached"] as? Int {
          cachedInputs += cached
          totalInputs += count
        }
      }
    case "compressing": memoryBusy = true
    case "compacted", "memory_fallback", "compression_failed":
      memoryBusy = false
      memoryEpoch = m["epoch"] as? Int ?? memoryEpoch
    case "state", "error":
      state = value
      running = m["kind"] as? String == "state" && !["等待指令", "等待补充"].contains(value)
    case "asr":
      if question {
        answer = ""
        question = false
      }
      speechFinal = m["final"] as? Bool ?? true
      transcript = value
      notes = ""
      state = "已收到"
      running = true
    case "listening": hearing = value
    case "mic":
      mic = m["on"] as? Bool ?? false
      hearing = mic ? "连接语音中" : ""
    case "guide", "continue": notes = value
    case "answer", "question":
      answer = value
      state = m["kind"] as? String == "question" ? "等待确认" : "等待指令"
      question = m["kind"] as? String == "question"
      running = false
      notes = ""
    case "dispatch", "manual":
      let hand = m["kind"] as? String == "manual"
      if !hand { actionCount += 1 }
      history.insert(Line(text: value, time: Date(), gap: m["gap"] as? Double, hand: hand), at: 0)
      if history.count > 300 { history.removeLast() }
      state = hand ? "你正在操作" : value
    default: break
    }
  }
  func speak() {
    if mic {
      send(["kind": "end"])
      return
    }
    AVCaptureDevice.requestAccess(for: .audio) { [weak self] allowed in
      DispatchQueue.main.async {
        if allowed { self?.send(["kind": "speak"]) } else { self?.state = "请在系统设置中允许麦克风" }
      }
    }
  }
  func submit() {
    guard !input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
    send(["kind": "text", "text": input])
    input = ""
  }
}

let mint = Color(red: 0.36, green: 0.91, blue: 0.77)
let pale = Color(white: 0.65)
let card = Color.white.opacity(0.05)
struct Studio: View {
  @ObservedObject var s: Session
  @State private var expandedResult = false
  static let stamp: DateFormatter = {
    let f = DateFormatter()
    f.dateFormat = "HH:mm:ss"
    return f
  }()
  func nav(_ icon: String, _ hint: String, _ code: Int) -> some View {
    Button {
      s.send(["kind": "key", "code": code])
    } label: {
      Image(systemName: icon).frame(width: 40, height: 23)
    }
    .buttonStyle(.plain).foregroundStyle(pale).help(hint)
  }
  var phone: some View {
    VStack(spacing: 13) {
      HStack(spacing: 7) {
        Circle().fill(s.connected ? mint : .orange).frame(width: 7, height: 7)
        Text(s.device).font(.system(size: 13, weight: .medium))
        Spacer()
        Text("USB").font(.system(size: 11, weight: .semibold, design: .monospaced)).foregroundStyle(
          pale)
      }
      ZStack {
        Color.black
        PhoneView(mirror: s.mirror)
        if !s.hasScreen {
          VStack(spacing: 14) {
            Image(systemName: "cable.connector").font(.largeTitle)
            Text("连接已授权的安卓手机").font(.callout)
          }.foregroundStyle(pale)
        }
      }.clipShape(RoundedRectangle(cornerRadius: 19))
      HStack(spacing: 24) {
        nav("chevron.left", "返回", 4)
        nav("circle", "回到桌面", 3)
        nav("rectangle.on.rectangle", "最近任务", 187)
        nav("sun.max", "唤醒手机屏幕", 224)
      }
    }.padding(.horizontal, 22).padding(.vertical, 17)
  }
  var resultHeight: CGFloat {
    let lines = s.answer.count / 20 + s.answer.filter { $0 == "\n" }.count
    return CGFloat(min(s.running ? 98 : 188, 44 + lines * 24))
  }
  var resultText: Text {
    if var formatted = try? AttributedString(markdown: s.answer,
        options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)) {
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
          systemImage: s.question ? "questionmark.circle" : "checkmark.circle.fill"
        ).font(.headline).foregroundStyle(s.question ? .orange : mint)
        Spacer()
        Button(expandedResult ? "收起" : "展开全文") { expandedResult.toggle() }
          .font(.callout).buttonStyle(.plain).foregroundStyle(pale)
      }
      ScrollView {
        resultText.font(.system(size: 15)).lineSpacing(5).frame(
          maxWidth: .infinity, alignment: .leading
        ).textSelection(.enabled)
      }
      .id(s.answer)
      .frame(height: expandedResult ? nil : resultHeight)
      .frame(maxHeight: expandedResult ? .infinity : nil)
    }.padding(16).background(
      (s.question ? Color.orange : mint).opacity(0.08), in: RoundedRectangle(cornerRadius: 15))
  }
  var timeline: some View {
    VStack(spacing: 12) {
      HStack {
        Text("操作记录").font(.headline)
        Spacer()
        if s.memoryBusy {
          Label("整理历史", systemImage: "clock.arrow.circlepath").font(.caption).foregroundStyle(pale)
        }
        Text("\(s.actionCount) 次操作").foregroundStyle(pale).font(.caption)
      }
      if s.history.isEmpty {
        VStack(spacing: 11) {
          Spacer()
          Image(systemName: "hand.tap").font(.system(size: 27))
          Text("直接操作左侧手机，或告诉我想做什么").font(.callout)
          Spacer()
        }.foregroundStyle(pale)
      } else {
        ScrollView {
          LazyVStack(spacing: 0) {
            ForEach(s.history) { line in
              HStack(spacing: 10) {
                Text(Studio.stamp.string(from: line.time)).monospacedDigit().font(.caption)
                  .foregroundStyle(pale)
                Circle().fill(line.hand ? Color.orange : mint).frame(width: 6, height: 6)
                Text(line.text).lineLimit(1)
                Spacer()
                if let gap = line.gap {
                  Text(String(format: "%.2f s", gap)).monospacedDigit().font(.caption)
                    .foregroundStyle(pale)
                }
              }.padding(.vertical, 9)
              Divider().opacity(0.45)
            }
          }
        }
      }
    }
  }
  var composer: some View {
    HStack(spacing: 10) {
      TextField(s.mic ? "随时说话，也可以打字" : "告诉我想做什么", text: $s.input).textFieldStyle(.plain).onSubmit {
        s.submit()
      }.font(.system(size: 15))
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
          Image(systemName: "arrow.up.circle.fill").font(.title2)
        }.buttonStyle(.plain)
      }
      Button {
        s.speak()
      } label: {
        Image(systemName: s.mic ? "xmark" : "mic.fill").font(.system(size: 16, weight: .semibold))
          .frame(width: 38, height: 38).foregroundStyle(.black).background(
            s.mic ? Color.orange : mint, in: Circle())
      }.buttonStyle(.plain).help(s.mic ? "结束语音和当前操作" : "开始连续语音")
    }.padding(.vertical, 9).padding(.leading, 18).padding(.trailing, 9)
      .background(card, in: RoundedRectangle(cornerRadius: 20)).overlay(
        RoundedRectangle(cornerRadius: 20).stroke(s.mic ? mint.opacity(0.55) : .white.opacity(0.12))
      )
      .disabled(!s.connected && !s.mic)
  }
  var body: some View {
    HStack(spacing: 0) {
      phone.frame(minWidth: 300, idealWidth: 354, maxWidth: 510).background(Color(white: 0.065))
      Divider()
      VStack(alignment: .leading, spacing: 18) {
        HStack {
          Image(systemName: "water.waves").foregroundStyle(mint).font(.title2)
          Text(!s.modelName.isEmpty ? "PhoneDive · \(s.modelName)" : s.direct ? "GPT-Live · 视频实验" : (s.live ? "PhoneDive Live" : "PhoneDive")).font(.system(size: 21, weight: .semibold))
          Spacer()
          if s.mic {
            Label(s.hearing, systemImage: "waveform").foregroundStyle(mint).font(.callout)
          }
        }
        Text(s.configured ? s.state : (s.live || !s.modelName.isEmpty ? "请配置 OpenAI 密钥" : "请配置 DeepSeek 密钥")).foregroundStyle(pale).lineLimit(2)
        if !s.transcript.isEmpty {
          Label(s.speechFinal ? "你的指令" : "实时转写", systemImage: s.speechFinal ? "text.bubble" : "waveform")
            .font(.caption).foregroundStyle(s.speechFinal ? pale : mint).padding(.bottom, -12)
          Text(s.transcript).font(.system(size: 17, weight: .medium)).lineSpacing(4).lineLimit(4)
            .textSelection(.enabled)
        }
        if !s.answer.isEmpty { answer }
        if !s.notes.isEmpty {
          DisclosureGroup("当前计划") {
            ScrollView { Text(s.notes).font(.callout).foregroundStyle(pale).textSelection(.enabled) }
              .frame(maxHeight: 78)
          }.font(.callout).tint(mint)
        }
        if !expandedResult || s.answer.isEmpty {
          Divider()
          timeline.frame(maxHeight: .infinity)
        }
        if s.lastContext > 0 {
          HStack(spacing: 12) {
            Text(String(format: "快轨 %.1fk", Double(s.lastContext) / 1000))
            if s.totalInputs > 0 {
              Text(String(format: "缓存 %.1f%%", 100 * Double(s.cachedInputs) / Double(s.totalInputs)))
            }
            Spacer()
            Text("历史第 \(s.memoryEpoch + 1) 段")
          }.font(.caption.monospacedDigit()).foregroundStyle(pale)
            .help("快轨最近一次输入 token 数及本次连接累计缓存读取占比")
        }
        if s.direct { Text(s.videoActive ? "正在向 GPT-Live 共享手机画面 · 点 × 停止" : "发送文字或开启语音即共享手机画面给 GPT-Live").font(.caption).foregroundStyle(pale) }
        composer
      }.onChange(of: s.running) { _, active in
        if active { expandedResult = false }
      }.frame(minWidth: 338, idealWidth: 390, maxWidth: .infinity).padding(24)
    }.background(Color(red: 0.078, green: 0.089, blue: 0.103)).preferredColorScheme(.dark)
      .frame(minWidth: 735, minHeight: 620).onAppear { s.start() }
  }
}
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
