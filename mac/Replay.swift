import AVFoundation
import AppKit
import SwiftUI
import UniformTypeIdentifiers

// This executable never starts a phone session. All times use the original
// video clock. Trimming changes neither action timestamps nor playback speed.
@main struct Replay {
  enum Failure: Error { case arguments, invalidTrace, video, render, output }
  typealias Event = [String: Any]

  @MainActor static func main() async {
    do {
      try await render()
    } catch {
      // Do not echo filenames or source events in diagnostics.
      let reason = (error as? Failure).map { String(describing: $0) } ?? "file or decoding"
      FileHandle.standardError.write(Data("Replay failed (\(reason)). Check inputs, times and output path.\n".utf8))
      exit(1)
    }
  }

  @MainActor static func render() async throws {
    let args = CommandLine.arguments
    guard args.count == 6, let start = Double(args[3]), let length = Double(args[4]),
      start.isFinite, length.isFinite, start >= 0, length > 0 else {
      throw Failure.arguments
    }
    let dest = URL(fileURLWithPath: args[5])
    let still = dest.pathExtension.lowercased() == "png"
    guard still || dest.pathExtension.lowercased() == "gif",
      !FileManager.default.fileExists(atPath: dest.path) else { throw Failure.output }
    let data = try Data(contentsOf: URL(fileURLWithPath: args[2]))
    var rows: [(Double, Event)] = []
    var origin: Double?
    var model = ""
    for line in data.split(separator: 10) {
      guard let event = try JSONSerialization.jsonObject(with: Data(line)) as? Event,
        let t = event["t"] as? Double, t.isFinite, t >= 0 else { throw Failure.invalidTrace }
      if event["kind"] as? String == "origin" { origin = event["wall"] as? Double }
      if event["kind"] as? String == "openai_usage", let id = event["model"] as? String {
        model = ["terra", "astra", "sol"].first { id.hasSuffix("-" + $0) }?.capitalized ?? ""
      }
      rows.append((t, event))
    }
    guard let origin, origin.isFinite else { throw Failure.invalidTrace }
    rows.sort { $0.0 < $1.0 }
    let asset = AVURLAsset(url: URL(fileURLWithPath: args[1]))
    let duration = try await asset.load(.duration).seconds
    guard duration.isFinite, start < duration, still || start + length <= duration + 0.001 else { throw Failure.video }
    let reader = AVAssetImageGenerator(asset: asset)
    reader.appliesPreferredTrackTransform = true
    reader.requestedTimeToleranceBefore = CMTime(value: 1, timescale: 15)
    reader.requestedTimeToleranceAfter = .zero
    let count = still ? 1 : max(1, Int((length * 10).rounded()))
    let bytes = NSMutableData()
    let type = still ? UTType.png : UTType.gif
    guard let output = CGImageDestinationCreateWithData(bytes, type.identifier as CFString, count, nil)
    else { throw Failure.output }
    if !still {
      CGImageDestinationSetProperties(
        output, [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFLoopCount: 0]] as CFDictionary)
    }
    let app = NSApplication.shared
    app.appearance = NSAppearance(named: .aqua)
    let session = Session()
    session.modelName = model
    let view = NSHostingView(rootView: Studio(s: session, replay: true).allowsHitTesting(false))
    let rect = NSRect(x: 0, y: 0, width: 836, height: 780)
    let window = NSWindow(contentRect: rect, styleMask: [.borderless], backing: .buffered, defer: false)
    window.contentView = view
    window.alphaValue = 0
    window.ignoresMouseEvents = true
    window.orderBack(nil)
    var index = 0
    var last: (Double, Event)?
    for n in 0..<count {
      let t = start + Double(n) / 10
      let frame = try await reader.image(at: CMTime(seconds: t, preferredTimescale: 600)).image
      try autoreleasepool {
        let size = [frame.width, frame.height]
        while index < rows.count, rows[index].0 <= t {
          let (time, event) = rows[index]
          index += 1
          switch event["kind"] as? String {
          case "dispatch": last = (time, event)
          case "manual", "disconnected": last = nil
          default: break
          }
          session.receive(event, at: Date(timeIntervalSince1970: origin + time))
        }
        session.hasScreen = true
        session.aspect = CGFloat(frame.width) / CGFloat(frame.height)
        // Paint at the trace time, never the machine's rendering time.
        let image = NSImage(cgImage: frame, size: NSSize(width: frame.width, height: frame.height))
        if let (time, event) = last, let cue = GestureCue(event, frame: size), t - time < cue.duration {
          image.lockFocusFlipped(true)
          let scale = max(image.size.height / 630, image.size.width / 298)
          NSGraphicsContext.current?.cgContext.scaleBy(x: scale, y: scale)
          cue.draw(in: CGRect(x: 0, y: 0, width: image.size.width / scale, height: image.size.height / scale),
                   elapsed: t - time, reduced: false)
          image.unlockFocus()
        }
        session.mirror.screen.image = image
        RunLoop.main.run(until: Date().addingTimeInterval(0.012))
        view.layoutSubtreeIfNeeded()
        guard let rep = view.bitmapImageRepForCachingDisplay(in: rect) else { throw Failure.render }
        view.cacheDisplay(in: rect, to: rep)
        guard let picture = rep.cgImage else { throw Failure.render }
        if still {
          CGImageDestinationAddImage(output, picture, nil)
        } else {
          guard let context = CGContext(data: nil, width: 836, height: 780, bitsPerComponent: 8,
            bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { throw Failure.render }
          context.interpolationQuality = .high
          context.draw(picture, in: rect)
          guard let scaled = context.makeImage() else { throw Failure.render }
          let props = [kCGImagePropertyGIFDictionary: [kCGImagePropertyGIFDelayTime: 0.1]]
          CGImageDestinationAddImage(output, scaled, props as CFDictionary)
        }
      }
    }
    guard CGImageDestinationFinalize(output) else { throw Failure.output }
    try (bytes as Data).write(to: dest, options: .withoutOverwriting)
  }
}
