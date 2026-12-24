// Where to look in a picture. Reads image paths from stdin, one per line, and prints
// {"path", "size": [width, height], "faces": [[x, y, w, h], ...], "focus": [x, y, w, h]} per
// line; the boxes are parts of the width and height from the top left. "focus" is what draws
// attention, for pictures without a face. "size" is missing when the file is unreadable.
// ponytail: uses the Vision framework of macOS; another system needs another face detector.
import Foundation
import ImageIO
import Vision

func box(_ r: CGRect) -> [Double] { [r.minX, 1 - r.maxY, r.width, r.height].map { (Double($0) * 10000).rounded() / 10000.0 } }

while let path = readLine() {
    var row: [String: Any] = ["path": path, "faces": [[Double]](), "focus": [0.0, 0.0, 1.0, 1.0]]
    let faces = VNDetectFaceRectanglesRequest(), look = VNGenerateAttentionBasedSaliencyImageRequest()
    do {
        try VNImageRequestHandler(url: URL(fileURLWithPath: path)).perform([faces, look])
        row["faces"] = (faces.results ?? []).filter { $0.confidence > 0.5 }.map { box($0.boundingBox) }
        if let r = look.results?.first?.salientObjects?.first?.boundingBox { row["focus"] = box(r) }
        if let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
           let image = CGImageSourceCreateImageAtIndex(source, 0, nil) { row["size"] = [image.width, image.height] }
    } catch { FileHandle.standardError.write("\(path): \(error)\n".data(using: .utf8)!) }
    print(String(data: try! JSONSerialization.data(withJSONObject: row), encoding: .utf8)!)
}
