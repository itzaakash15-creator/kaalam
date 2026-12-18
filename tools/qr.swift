// Makes a QR code PNG with macOS's built-in CoreImage (no downloads needed).
// Usage: qrgen "<text>" out.png
import Foundation
import CoreImage

let args = CommandLine.arguments
guard args.count == 3, let data = args[1].data(using: .utf8),
      let filter = CIFilter(name: "CIQRCodeGenerator") else {
    FileHandle.standardError.write("usage: qrgen <text> <out.png>\n".data(using: .utf8)!)
    exit(1)
}
filter.setValue(data, forKey: "inputMessage")
filter.setValue("M", forKey: "inputCorrectionLevel")
guard let raw = filter.outputImage else { exit(2) }
let image = raw.transformed(by: CGAffineTransform(scaleX: 12, y: 12))
let context = CIContext()
do {
    try context.writePNGRepresentation(of: image, to: URL(fileURLWithPath: args[2]),
                                       format: .RGBA8, colorSpace: CGColorSpaceCreateDeviceRGB())
} catch {
    exit(3)
}
