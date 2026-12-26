import Foundation
import AppKit
import ScreenCaptureKit
import ApplicationServices

// The same window bounds drive both the image and every input coordinate.
struct MirrorGeometry {
    let bounds: CGRect
    var output: CGSize {
        let scale = min(2, 1280 / max(bounds.width, bounds.height))
        return CGSize(width: (bounds.width*scale).rounded(),height: (bounds.height*scale).rounded())
    }
    func point(_ xy: [Int], _ pixels: [Int]) -> CGPoint? {
        guard pixels == [Int(output.width),Int(output.height)], xy.count == 2,
              (0..<pixels[0]).contains(xy[0]), (0..<pixels[1]).contains(xy[1]) else {return nil}
        return CGPoint(x: bounds.minX + (CGFloat(xy[0])+0.5)*bounds.width/output.width,
                       y: bounds.minY + (CGFloat(xy[1])+0.5)*bounds.height/output.height)
    }
}

#if !MIRROR_TEST
private enum Failure: String, Error { case permission, missing, moved, invalid, unavailable, focus }
private typealias Row = [String: Any]

@main struct MirrorPipe {
    static let bundle = "com.apple.ScreenContinuity"
    private static func reply(_ object:Row) {
        guard var bytes=try? JSONSerialization.data(withJSONObject:object) else{return}
        bytes.append(10)
        FileHandle.standardOutput.write(bytes)
    }
    @MainActor static func main() async {
        guard CGPreflightScreenCaptureAccess(), AXIsProcessTrusted() else {
            reply(["error":"permission"]);return
        }
        guard #available(macOS 15, *) else {reply(["error":"unavailable"]);return}
        do {
            let content=try await SCShareableContent.excludingDesktopWindows(true,onScreenWindowsOnly:true)
            let candidates=content.windows.filter { window in
                let b=window.frame
                return window.owningApplication?.bundleIdentifier==bundle && window.windowLayer==0 &&
                       b.width >= 200 && b.height >= 380 && b.width/b.height<0.86
            }
            guard candidates.count==1, let w=candidates.first,let pid=w.owningApplication?.processID,
                  let app=NSRunningApplication(processIdentifier:pid),
                  let path=app.bundleURL?.resolvingSymlinksInPath().path,
                  path.hasPrefix("/System/Applications/"),app.bundleIdentifier==bundle else {throw Failure.missing}
            let filter=SCContentFilter(desktopIndependentWindow:w)
            let g=MirrorGeometry(bounds:w.frame)
            let config=SCStreamConfiguration()
            config.width=Int(g.output.width);config.height=Int(g.output.height)
            config.showsCursor=false;config.ignoreShadowsSingleWindow=true;config.capturesAudio=false
            let id=Int(w.windowID)
            func check() throws {
                guard !app.isTerminated,
                      let list=CGWindowListCopyWindowInfo([.optionIncludingWindow,.excludeDesktopElements],w.windowID) as? [Row],
                      let current=list.first,current[kCGWindowOwnerPID as String] as? Int32==pid,
                      current[kCGWindowIsOnscreen as String] as? Bool==true,
                      let rect=current[kCGWindowBounds as String] as? [String:CGFloat],
                      rect["X"]==w.frame.minX,rect["Y"]==w.frame.minY,
                      rect["Width"]==w.frame.width,rect["Height"]==w.frame.height else {throw Failure.moved}
            }
            var down:CGPoint?
            func postMouse(_ type:CGEventType,_ p:CGPoint,_ clicks:Int64=1) {
                guard let event=CGEvent(mouseEventSource:nil,mouseType:type,mouseCursorPosition:p,mouseButton:.left) else{return}
                event.setIntegerValueField(.mouseEventClickState,value:clicks)
                event.postToPid(pid)
            }
            defer {if let p=down{postMouse(.leftMouseUp,p)}}
            try check()
            reply(["ok":true,"id":id])
            while let line=readLine() {
                guard let data=line.data(using:.utf8),let cmd=try JSONSerialization.jsonObject(with:data) as? Row,
                      let op=cmd["op"] as? String else {throw Failure.invalid}
                try check()
                if op=="frame" {
                    let image=try await SCScreenshotManager.captureImage(contentFilter:filter,configuration:config)
                    try check()
                    guard image.width==config.width,image.height==config.height,
                          let jpeg=NSBitmapImageRep(cgImage:image).representation(using:.jpeg,properties:[.compressionFactor:0.93]) else {throw Failure.unavailable}
                    reply(["jpeg":jpeg.base64EncodedString()]);continue
                }
                guard cmd["id"] as? Int==id,AXIsProcessTrusted() else {throw Failure.permission}
                if !app.isActive {
                    guard down==nil,app.activate(options:[]) else {throw Failure.focus}
                    try await Task.sleep(nanoseconds:90_000_000)
                }
                try check()
                guard app.isActive else {throw Failure.focus}
                let size=cmd["size"] as? [Int] ?? []
                switch op {
                case "down","move","up":
                    guard let p=g.point(cmd["pos"] as? [Int] ?? [],size),
                          (op=="down") == (down==nil) else {throw Failure.invalid}
                    postMouse(op=="down" ? .leftMouseDown : op=="up" ? .leftMouseUp : .leftMouseDragged,p,
                              cmd["double"] as? Bool==true ? 2:1)
                    down=op=="up" ? nil:p
                case "scroll":
                    guard let p=g.point(cmd["pos"] as? [Int] ?? [],size),
                          let q=g.point(cmd["end"] as? [Int] ?? [],size),
                          let e=CGEvent(scrollWheelEvent2Source:nil,units:.pixel,wheelCount:2,
                                        wheel1:Int32(q.y-p.y),wheel2:Int32(q.x-p.x),wheel3:0) else {throw Failure.invalid}
                    e.location=p;e.postToPid(pid)
                case "home","switcher","search","return":
                    let code:CGKeyCode=op=="home" ? 18 : op=="switcher" ? 19 : op=="search" ? 20:36
                    for press in [true,false] {
                        let e=CGEvent(keyboardEventSource:nil,virtualKey:code,keyDown:press)
                        e?.flags=op=="return" ? []:.maskCommand;e?.postToPid(pid)
                    }
                case "type":
                    guard let text=cmd["text"] as? String,(1...256).contains(text.count),
                          !text.unicodeScalars.contains(where:CharacterSet.controlCharacters.contains) else {throw Failure.invalid}
                    for letter in text {
                        guard app.isActive else {throw Failure.focus}
                        let chars=Array(String(letter).utf16)
                        for press in [true,false] {
                            let e=CGEvent(keyboardEventSource:nil,virtualKey:0,keyDown:press)
                            e?.keyboardSetUnicodeString(stringLength:chars.count,unicodeString:chars)
                            e?.postToPid(pid)
                        }
                    }
                default:throw Failure.invalid
                }
                reply(["ok":true])
            }
        }catch let f as Failure{reply(["error":f.rawValue])}
        catch{reply(["error":"unavailable"])}
    }
}
#endif
