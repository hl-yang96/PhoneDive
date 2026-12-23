import AppKit

@main struct ResultChecks {
  @MainActor static func main() {
    var result = ResultPresentation()
    result.measure(1, content: 90, visible: 90, final: true)
    precondition(!result.expanded, "A short result preserves the timeline")
    var short = result
    short.resume()
    short.measure(1, content: 90, visible: 63, final: true)
    precondition(!short.expanded, "Listening state changes cannot expand an old short answer")
    result.measure(1, content: 90, visible: 60, final: true)
    precondition(result.expanded, "Actual overflow expands, including after a resize")
    result.toggle()
    result.measure(1, content: 900, visible: 380, final: true)
    precondition(!result.expanded, "A manual collapse must survive layout changes")
    result.measure(2, content: 900, visible: 380, final: true)
    precondition(result.expanded, "Every delivery gets its own expansion decision")
    result.resume()
    result.measure(2, content: 900, visible: 63, final: false)
    precondition(!result.expanded, "A new interaction restores the timeline")
    result.measure(2, content: 900, visible: 380, final: true)
    precondition(!result.expanded, "Stopping listening must not reopen the old answer")
    result.measure(3, content: 900, visible: 380, final: false)
    precondition(!result.expanded, "A question is not automatically expanded")
    result.toggle()
    precondition(result.expanded, "Questions can still be expanded by the user")
    result.receive(4)
    result.measure(4, content: 100, visible: 0, final: true)
    precondition(!result.expanded, "An unmeasured viewport is not overflow")
    result.measure(4, content: 100, visible: 99.5, final: true)
    precondition(!result.expanded, "Ignore subpixel rounding")

    let session = Session()
    session.receive(["kind": "answer", "text": "Same answer"])
    let first = session.resultID
    session.receive(["kind": "mic", "on": true])
    session.receive(["kind": "listening", "text": "正在听"])
    precondition(session.resultID == first && session.answer == "Same answer")
    session.receive(["kind": "answer", "text": "Same answer"])
    precondition(session.resultID == first + 1, "Identical new answers are separate deliveries")
    session.receive(["kind": "question", "text": "哪一天？"])
    precondition(session.question && !session.running && session.resultID == first + 2)
    session.receive(["kind": "asr", "text": "周六", "final": false])
    precondition(session.answer.isEmpty && session.running)
    print("Result checks passed")
  }
}
