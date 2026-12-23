import AppKit

@main struct Check {
  static func main() {
    let frame = [576, 1280]
    let area = GestureCue.rect(
      CGSize(width: 576, height: 1280), inside: CGRect(x: 0, y: 0, width: 600, height: 600))
    precondition(area.width == 270 && area.minX == 165 && area.minY == 0)
    for code in ["T", "L", "D", "K", "J", "S", "P", "N"] {
      let moving = ["S", "N", "P"].contains(code)
      var g: [String: Any] = ["size": frame, "start": [575, 0]]
      if moving { g["end"] = [0, 1279] }
      let msg: [String: Any] = ["op": code, "gesture": g]
      let cue = GestureCue(msg, frame: frame)!
      precondition(cue.start == CGPoint(x: 1, y: 0))
      if moving { precondition(cue.end == CGPoint(x: 0, y: 1)) }
      precondition(GestureCue(msg, frame: [1280, 576]) == nil)
    }
    precondition(GestureCue(["op": "B"], frame: frame)?.end != nil)
    precondition(GestureCue(["op": "A"], frame: frame) == nil)
    precondition(GestureCue(["op": "I"], frame: frame) == nil)
    precondition(
      GestureCue(["op": "T", "gesture": ["size": frame, "start": [576, 0]]], frame: frame) == nil)
    print("Gesture checks passed")
  }
}
