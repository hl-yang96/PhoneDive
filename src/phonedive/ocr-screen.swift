import Foundation
import Vision
import ImageIO

// Read only an existing local image; output is deliberately not persisted.
guard CommandLine.arguments.count == 2 else {
    FileHandle.standardError.write(Data("Usage: ocr-screen IMAGE\n".utf8))
    exit(2)
}
func recognize(_ path: String) {
    let url = URL(fileURLWithPath: path)
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        FileHandle.standardError.write(Data("Cannot read image\n".utf8))
        exit(1)
    }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    if CommandLine.arguments[1] == "--pipe-revision2" { request.revision = 2 }
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.usesLanguageCorrection = false
    do {
        let start = CFAbsoluteTimeGetCurrent()
        try VNImageRequestHandler(cgImage: image).perform([request])
        let width = image.width, height = image.height
        let observations: [[String: Any]] = (request.results ?? []).compactMap { item in
            guard let text = item.topCandidates(1).first else { return nil }
            let b = item.boundingBox
            // Vision uses a bottom-left origin; screen preview uses top-left.
            return ["text": text.string, "confidence": text.confidence,
                    "bounds": [Int((b.minX * CGFloat(width)).rounded()),
                               Int(((1 - b.maxY) * CGFloat(height)).rounded()),
                               Int((b.maxX * CGFloat(width)).rounded()),
                               Int(((1 - b.minY) * CGFloat(height)).rounded())]]
        }
        let output: [String: Any] = ["width": width, "height": height,
                                    "elapsed_ms": Int((CFAbsoluteTimeGetCurrent() - start) * 1000),
                                    "items": observations]
        let json = try JSONSerialization.data(withJSONObject: output, options: [.sortedKeys])
        FileHandle.standardOutput.write(json)
        FileHandle.standardOutput.write(Data("\n".utf8))
    } catch {
        let detail = String(reflecting: error)
        if CommandLine.arguments[1] == "--pipe-revision2",
           detail == "Foundation._GenericObjCError.nilError" {
            FileHandle.standardError.write(Data("Vision compatibility worker: Foundation nilError; image=\(image.width)x\(image.height) revision=\(request.revision)\n".utf8))
            exit(76)
        }
        if CommandLine.arguments[1] == "--pipe",
           detail.contains("CRImageReaderError.e5rtError"),
           detail.contains("e5rt_execution_stream_operation_create_precompiled_compute_operation_with_options call failed"),
           VNRecognizeTextRequest.supportedRevisions.contains(2) {
            request.revision = 2
            if let languages = try? request.supportedRecognitionLanguages(),
               request.recognitionLanguages.allSatisfy({ languages.contains($0) }) {
                FileHandle.standardError.write(Data("Vision compatibility: e5rt precompiled operation failure; restart with accurate revision 2\n".utf8))
                exit(75)
            }
        }
        FileHandle.standardError.write(Data("OCR failed: \(String(reflecting: error)); userInfo=\((error as NSError).userInfo)\n".utf8))
        exit(1)
    }
}
if ["--pipe", "--pipe-revision2"].contains(CommandLine.arguments[1]) {
    while let path = readLine() {
        autoreleasepool { recognize(path) }
    }
} else {
    recognize(CommandLine.arguments[1])
}
