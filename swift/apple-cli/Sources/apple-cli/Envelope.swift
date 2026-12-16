import CoreGraphics
import Foundation

struct SuccessEnvelope<T: Encodable>: Encodable {
    let ok: Bool = true
    let data: T
}

struct ErrorDetail: Encodable {
    let code: String
    let message: String
}

struct ErrorEnvelope: Encodable {
    let ok: Bool = false
    let error: ErrorDetail
}

struct BoundingBox: Encodable {
    let x: Double
    let y: Double
    let width: Double
    let height: Double

    init(rect: CGRect) {
        self.x = Double(rect.origin.x)
        self.y = Double(rect.origin.y)
        self.width = Double(rect.size.width)
        self.height = Double(rect.size.height)
    }
}

struct CLIError: Error {
    let code: String
    let message: String
}

func emitSuccess<T: Encodable>(_ data: T) -> Never {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    do {
        let jsonData = try encoder.encode(SuccessEnvelope(data: data))
        if let jsonString = String(data: jsonData, encoding: .utf8) {
            print(jsonString)
        }
        exit(0)
    } catch {
        emitError(code: "ENCODING_ERROR", message: "Failed to encode response: \(error.localizedDescription)")
    }
}

func emitError(code: String, message: String, exitCode: Int32 = 1) -> Never {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys]
    let envelope = ErrorEnvelope(error: ErrorDetail(code: code, message: message))
    if let jsonData = try? encoder.encode(envelope),
       let jsonString = String(data: jsonData, encoding: .utf8) {
        print(jsonString)
    } else {
        print("{\"ok\":false,\"error\":{\"code\":\"\(code)\",\"message\":\"Unexpected error\"}}")
    }
    exit(exitCode)
}
