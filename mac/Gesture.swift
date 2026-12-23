import AppKit

/// Video pixels come from the executor, after J/K resolution and stale checks.
/// Back is a visual hint for KEYCODE_BACK. It never synthesizes a swipe.
struct GestureCue {
  let size: CGSize
  let start: CGPoint
  let end: CGPoint?
  let op: String
  init?(_ message: [String: Any], frame: [Int]) {
    guard frame.count == 2, frame.min()! > 1, let code = message["op"] as? String else {
      return nil
    }
    op = code
    size = CGSize(width: frame[0], height: frame[1])
    if code == "B" {
      start = CGPoint(x: 0, y: 0.52)
      end = CGPoint(x: 0.18, y: 0.52)
      return
    }
    guard let g = message["gesture"] as? [String: Any], let source = g["size"] as? [Int],
      source == frame
    else { return nil }
    func fraction(_ name: String) -> CGPoint? {
      guard let p = g[name] as? [Int], p.count == 2, (0..<source[0]).contains(p[0]),
        (0..<source[1]).contains(p[1])
      else { return nil }
      return CGPoint(
        x: CGFloat(p[0]) / CGFloat(source[0] - 1), y: CGFloat(p[1]) / CGFloat(source[1] - 1))
    }
    guard let pos = fraction("start") else { return nil }
    start = pos
    end = fraction("end")
    if ["N", "P", "S"].contains(code) && end == nil { return nil }
  }
  var duration: Double { op == "L" ? 0.81 : (op == "D" ? 0.68 : 0.55) }

  static func rect(_ size: CGSize, inside box: CGRect) -> CGRect {
    let k = min(box.width / size.width, box.height / size.height)
    return CGRect(
      x: box.midX - k * size.width / 2, y: box.midY - k * size.height / 2,
      width: k * size.width, height: k * size.height)
  }

  func draw(in box: CGRect, elapsed: Double, reduced: Bool) {
    guard elapsed >= 0, elapsed < duration, let g = NSGraphicsContext.current?.cgContext else {
      return
    }
    let area = Self.rect(size, inside: box)
    func map(_ p: CGPoint) -> CGPoint {
      CGPoint(x: area.minX + p.x * area.width, y: area.minY + p.y * area.height)
    }
    g.saveGState()
    defer { g.restoreGState() }
    g.clip(to: area)
    let t = elapsed / duration
    let back = op == "B"
    let accent = NSColor(srgbRed: 0.08, green: 0.43, blue: 0.99, alpha: 1)
    let p = map(start)
    var q = p
    let fade = min(1, (1 - t) * 2.7)
    g.setAlpha(fade)
    g.beginTransparencyLayer(auxiliaryInfo: nil)
    g.setLineCap(.round)
    g.setLineJoin(.round)
    if let tail = end {
      let to = map(tail)
      let u = reduced ? 1 : 1 - pow(1 - min(1, elapsed / (back ? 0.28 : 0.20)), 2)
      q = CGPoint(x: p.x + (to.x - p.x) * u, y: p.y + (to.y - p.y) * u)
      for (color, width) in [(NSColor.white.withAlphaComponent(0.88), 5.0), (accent, 2.8)] {
        g.setLineWidth(width)
        g.setStrokeColor(color.cgColor)
        g.move(to: p)
        g.addLine(to: q)
        g.strokePath()
      }
    }
    func circle(_ radius: CGFloat) -> CGRect {
      CGRect(x: q.x - radius, y: q.y - radius, width: radius * 2, height: radius * 2)
    }
    let held = op == "L"
    let phase =
      reduced
      ? 0.5
      : (op == "D" && elapsed < 0.1
        ? elapsed * 10
        : max(0, (elapsed - (op == "D" ? 0.1 : 0)) / (duration - (op == "D" ? 0.1 : 0))))
    let halo = held || reduced ? 18.0 : 10 + 17 * (1 - pow(1 - phase, 2))
    g.setFillColor(accent.withAlphaComponent(0.16).cgColor)
    g.fillEllipse(in: circle(halo))
    g.setStrokeColor(accent.withAlphaComponent(0.9 * (1 - phase)).cgColor)
    g.setLineWidth(1.5)
    g.strokeEllipse(in: circle(halo))
    g.setStrokeColor(accent.cgColor)
    if held && !reduced {
      g.addArc(
        center: q, radius: 18, startAngle: -.pi / 2,
        endAngle: 2 * .pi * min(1, elapsed / 0.58) - .pi / 2, clockwise: false)
      g.strokePath()
    }
    g.setShadow(
      offset: CGSize(width: 0, height: -1), blur: 5,
      color: NSColor.black.withAlphaComponent(0.3).cgColor)
    g.setFillColor(accent.cgColor)
    g.setStrokeColor(NSColor.white.cgColor)
    g.setLineWidth(2)
    let core = circle(back ? 12 : 7)
    g.fillEllipse(in: core)
    g.setShadow(offset: .zero, blur: 0, color: nil)
    g.strokeEllipse(in: core)
    if back {
      g.move(to: CGPoint(x: q.x + 2, y: q.y - 5))
      g.addLine(to: CGPoint(x: q.x - 3, y: q.y))
      g.addLine(to: CGPoint(x: q.x + 2, y: q.y + 5))
      g.strokePath()
    }
    g.endTransparencyLayer()
  }
}

final class GestureOverlay: NSView {
  override var isFlipped: Bool { true }
  override func hitTest(_ point: NSPoint) -> NSView? { nil }
  private var cue: GestureCue?
  private var begin = 0.0
  private var ticker: Timer?
  private var reduced = false
  func show(_ next: GestureCue?) {
    ticker?.invalidate()
    ticker = nil
    cue = next
    needsDisplay = true
    guard let next else { return }
    reduced = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    begin = ProcessInfo.processInfo.systemUptime
    let timer = Timer(timeInterval: 1.0 / 60, repeats: true) { [weak self] timer in
      guard let self else {
        timer.invalidate()
        return
      }
      if ProcessInfo.processInfo.systemUptime - self.begin >= next.duration {
        self.show(nil)
      } else {
        self.needsDisplay = true
      }
    }
    ticker = timer
    RunLoop.main.add(timer, forMode: .common)
  }
  override func draw(_ dirtyRect: NSRect) {
    cue?.draw(in: bounds, elapsed: ProcessInfo.processInfo.systemUptime - begin, reduced: reduced)
  }
}
