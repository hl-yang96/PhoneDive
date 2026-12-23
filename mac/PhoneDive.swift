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
  @Published var resultID = 0
  @Published var question = false
  @Published var notes = ""
  @Published var speechFinal = false
  @Published var memoryBusy = false
  @Published var memoryEpoch = 0
  @Published var lastContext = 0
  @Published var cachedInputs = 0
  @Published var totalInputs = 0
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
  func receive(_ m: [String: Any], at timestamp: Date = Date()) {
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
      drainingActors.removeAll()
      notes = ""
      transcript = ""
      answer = ""
      question = false
      running = false
    case "disconnected":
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
    case "openai_usage", "flash_usage":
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
    case "state", "error":
      state = value
      running = m["kind"] as? String == "state" && !["等待指令", "等待补充"].contains(value)
    case "handoff_cleared":
      answer = ""
      question = false
    case "asr":
      let handoff = m["handoff"] as? Bool == true
      if question && !handoff {
        answer = ""
        question = false
      }
      speechFinal = m["final"] as? Bool ?? true
      transcript = value
      notes = ""
      if !handoff {
        state = "已收到"
        running = true
      }
    case "listening": hearing = value
    case "mic":
      mic = m["on"] as? Bool ?? false
      hearing = mic ? "连接语音中" : ""
    case "guide", "continue": notes = value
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

private let blue = Color(nsColor: .systemBlue)
private let subdued = Color(nsColor: .secondaryLabelColor)

extension View {
  fileprivate func panel(_ radius: CGFloat = 18) -> some View {
    let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
    return background(.regularMaterial, in: shape)
      .overlay(shape.strokeBorder(.white.opacity(0.25), lineWidth: 0.8))
      .shadow(color: .black.opacity(0.045), radius: 9, y: 3)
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
  @State private var result = ResultPresentation()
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
        colors: [Color.cyan.opacity(0.16), blue.opacity(0.055), .clear, .indigo.opacity(0.1)],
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
    }.buttonStyle(.plain).help(hint).accessibilityLabel(hint)
  }
  var phone: some View {
    VStack(spacing: 15) {
      HStack(spacing: 7) {
        Image(systemName: "smartphone").foregroundStyle(subdued)
        Text(s.device).lineLimit(1).font(.system(size: 13, weight: .medium))
        Spacer()
        if s.connected {
          Circle().fill(.green).frame(width: 7, height: 7)
          Text("USB").font(.system(size: 11, weight: .medium)).foregroundStyle(subdued)
        }
      }.padding(.horizontal, 4)
      GeometryReader { geo in
        let ratio = s.aspect
        let width = min(geo.size.width, geo.size.height * ratio)
        ZStack {
          Color.black
          PhoneView(mirror: s.mirror)
          if !s.hasScreen {
            VStack(spacing: 14) {
              Image(systemName: "cable.connector").font(.largeTitle)
              Text("连接已授权的安卓手机").font(.callout)
            }.foregroundStyle(.white.opacity(0.8))
          }
        }.frame(width: width, height: width / ratio)
          .clipShape(RoundedRectangle(cornerRadius: 21, style: .continuous))
          .overlay(
            RoundedRectangle(cornerRadius: 21, style: .continuous).strokeBorder(
              .black.opacity(0.24))
          )
          .shadow(color: .black.opacity(0.18), radius: 13, y: 6)
          .position(x: geo.size.width / 2, y: geo.size.height / 2)
      }
      HStack(spacing: 5) {
        nav("chevron.left", "返回", 4)
        nav("circle", "回到桌面", 3)
        nav("rectangle.on.rectangle", "最近任务", 187)
        Divider().frame(height: 14)
        nav("sun.max", "唤醒手机屏幕", 224)
      }.padding(.horizontal, 6).padding(.vertical, 2).panel(22)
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
    default: return "hand.tap"
    }
  }
  var timeline: some View {
    VStack(spacing: 10) {
      HStack {
        Text("操作记录").font(.headline)
        Spacer()
        if s.memoryBusy { Image(systemName: "clock.arrow.circlepath").help("整理历史") }
        Text("AI 操作 \(s.actionCount) 次").foregroundStyle(subdued).font(.caption)
      }
      if s.history.isEmpty {
        VStack(spacing: 12) {
          Spacer()
          Image(systemName: "hand.tap").font(.system(size: 26))
          Text("直接操作左侧手机，或告诉我想做什么").font(.callout)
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
      TextField(s.mic ? "随时说话，也可以打字" : "告诉我想做什么", text: $s.input)
        .textFieldStyle(.plain).onSubmit { s.submit() }.font(.system(size: 15))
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
          if !s.modelName.isEmpty || s.live {
            Text(s.modelName.isEmpty ? "GPT-Live" : s.modelName).font(.callout).foregroundStyle(
              subdued)
          }
        }
        Text(
          s.configured
            ? s.state : (s.live || !s.modelName.isEmpty ? "请配置 OpenAI 密钥" : "请配置 DeepSeek 密钥")
        ).font(.callout).foregroundStyle(subdued).lineLimit(2)
      }
      Spacer(minLength: 0)
      if s.mic || replay {
        Label(replay ? "原速回放" : s.hearing, systemImage: "waveform").foregroundStyle(blue).font(.callout)
          .padding(.vertical, 6).padding(.horizontal, 10).background(
            blue.opacity(0.09), in: Capsule())
      }
    }
  }
  var body: some View {
    HStack(spacing: 0) {
      phone.frame(minWidth: 290, idealWidth: 344, maxWidth: 510)
      VStack(alignment: .leading, spacing: 14) {
        header
        if !s.transcript.isEmpty {
          VStack(alignment: .leading, spacing: 6) {
            Label(
              s.speechFinal ? "你的指令" : "实时转写",
              systemImage: s.speechFinal ? "text.bubble" : "waveform"
            )
            .font(.callout).foregroundStyle(s.speechFinal ? subdued : blue)
            Text(s.transcript).font(.system(size: 16, weight: .medium)).lineSpacing(3).lineLimit(3)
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
        if !expandedResult || s.answer.isEmpty {
          timeline.frame(minHeight: 82, maxHeight: .infinity)
        }
        if s.lastContext > 0 {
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
        .frame(minWidth: 349, idealWidth: 412, maxWidth: .infinity).padding(.trailing, 23).padding(
          .vertical, 20)
    }.background(backdrop).frame(minWidth: 738, minHeight: 646).onAppear { if !replay { s.start() } }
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
