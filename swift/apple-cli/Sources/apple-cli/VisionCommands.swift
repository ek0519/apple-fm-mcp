import CoreGraphics
import CoreImage
import Foundation
import Vision

struct OCRLine: Encodable {
    let text: String
    let confidence: Float
    let boundingBox: BoundingBox

    enum CodingKeys: String, CodingKey {
        case text
        case confidence
        case boundingBox = "bounding_box"
    }
}

struct OCRResult: Encodable {
    let text: String
    let lines: [OCRLine]
    let languages: [String]
}

struct BarcodeItem: Encodable {
    let payload: String
    let symbology: String
    let boundingBox: BoundingBox

    enum CodingKeys: String, CodingKey {
        case payload
        case symbology
        case boundingBox = "bounding_box"
    }
}

struct BarcodeResult: Encodable {
    let barcodes: [BarcodeItem]
}

struct RemoveBgResult: Encodable {
    let outputPath: String
    let width: Int
    let height: Int

    enum CodingKeys: String, CodingKey {
        case outputPath = "output_path"
        case width
        case height
    }
}

enum VisionCommands {
    static func runOCR(args: [String]) throws -> OCRResult {
        guard let imagePath = args.first, !imagePath.hasPrefix("-") else {
            throw CLIError(code: "INVALID_ARGUMENTS", message: "Usage: apple-cli ocr <image_path> [--langs zh-Hant,zh-Hans,en-US]")
        }

        var languages = ["zh-Hant", "zh-Hans", "en-US"]
        var index = 1
        while index < args.count {
            let arg = args[index]
            if arg == "--langs" {
                guard index + 1 < args.count else {
                    throw CLIError(code: "INVALID_ARGUMENTS", message: "--langs requires a comma-separated value")
                }
                let rawLangs = args[index + 1]
                let parsed = rawLangs
                    .split(separator: ",")
                    .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                    .filter { !$0.isEmpty }
                if parsed.isEmpty {
                    throw CLIError(code: "INVALID_ARGUMENTS", message: "--langs must contain at least one language code")
                }
                languages = parsed
                index += 2
            } else {
                throw CLIError(code: "INVALID_ARGUMENTS", message: "Unknown argument: \(arg)")
            }
        }

        let imageURL = try validateInputFile(path: imagePath)
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = true
        request.recognitionLanguages = languages

        let handler = VNImageRequestHandler(url: imageURL, options: [:])
        do {
            try handler.perform([request])
        } catch {
            throw CLIError(code: "VISION_ERROR", message: "OCR failed: \(error.localizedDescription)")
        }

        let observations = request.results ?? []
        var lines: [OCRLine] = []
        var textLines: [String] = []
        lines.reserveCapacity(observations.count)
        textLines.reserveCapacity(observations.count)

        for observation in observations {
            guard let candidate = observation.topCandidates(1).first else {
                continue
            }
            textLines.append(candidate.string)
            lines.append(
                OCRLine(
                    text: candidate.string,
                    confidence: candidate.confidence,
                    boundingBox: BoundingBox(rect: observation.boundingBox)
                )
            )
        }

        return OCRResult(
            text: textLines.joined(separator: "\n"),
            lines: lines,
            languages: languages
        )
    }

    static func runBarcode(args: [String]) throws -> BarcodeResult {
        guard args.count == 1, let imagePath = args.first, !imagePath.hasPrefix("-") else {
            throw CLIError(code: "INVALID_ARGUMENTS", message: "Usage: apple-cli barcode <image_path>")
        }

        let imageURL = try validateInputFile(path: imagePath)
        let request = VNDetectBarcodesRequest()
        let handler = VNImageRequestHandler(url: imageURL, options: [:])

        do {
            try handler.perform([request])
        } catch {
            throw CLIError(code: "VISION_ERROR", message: "Barcode detection failed: \(error.localizedDescription)")
        }

        let observations = request.results ?? []
        let barcodes = observations.map { observation in
            BarcodeItem(
                payload: observation.payloadStringValue ?? "",
                symbology: observation.symbology.rawValue,
                boundingBox: BoundingBox(rect: observation.boundingBox)
            )
        }

        return BarcodeResult(barcodes: barcodes)
    }

    static func runRemoveBg(args: [String]) throws -> RemoveBgResult {
        guard let inputPath = args.first, !inputPath.hasPrefix("-") else {
            throw CLIError(code: "INVALID_ARGUMENTS", message: "Usage: apple-cli remove-bg <input_path> --output <output_path>")
        }

        var outputPath: String?
        var index = 1
        while index < args.count {
            let arg = args[index]
            if arg == "--output" || arg == "-o" {
                guard index + 1 < args.count else {
                    throw CLIError(code: "INVALID_ARGUMENTS", message: "\(arg) requires an output file path")
                }
                outputPath = args[index + 1]
                index += 2
            } else {
                throw CLIError(code: "INVALID_ARGUMENTS", message: "Unknown argument: \(arg)")
            }
        }

        guard let resolvedOutputPath = outputPath, !resolvedOutputPath.isEmpty else {
            throw CLIError(code: "INVALID_ARGUMENTS", message: "--output <output_path> is required")
        }

        let inputURL = try validateInputFile(path: inputPath)
        let outputURL = URL(fileURLWithPath: resolvedOutputPath)

        let request = VNGenerateForegroundInstanceMaskRequest()
        let handler = VNImageRequestHandler(url: inputURL, options: [:])

        do {
            try handler.perform([request])
        } catch {
            throw CLIError(code: "VISION_ERROR", message: "Background removal failed: \(error.localizedDescription)")
        }

        guard let observation = request.results?.first, !observation.allInstances.isEmpty else {
            throw CLIError(code: "NO_FOREGROUND_FOUND", message: "No foreground subject detected in image")
        }

        let maskedBuffer: CVPixelBuffer
        do {
            maskedBuffer = try observation.generateMaskedImage(
                ofInstances: observation.allInstances,
                from: handler,
                croppedToInstancesExtent: false
            )
        } catch {
            throw CLIError(code: "VISION_ERROR", message: "Failed to generate masked image: \(error.localizedDescription)")
        }

        let ciImage = CIImage(cvPixelBuffer: maskedBuffer)
        let context = CIContext()
        let colorSpace = ciImage.colorSpace ?? CGColorSpaceCreateDeviceRGB()

        let parentDir = outputURL.deletingLastPathComponent()
        if !FileManager.default.fileExists(atPath: parentDir.path) {
            do {
                try FileManager.default.createDirectory(at: parentDir, withIntermediateDirectories: true)
            } catch {
                throw CLIError(code: "IO_ERROR", message: "Failed to create output directory: \(error.localizedDescription)")
            }
        }

        do {
            try context.writePNGRepresentation(
                of: ciImage,
                to: outputURL,
                format: .RGBA8,
                colorSpace: colorSpace
            )
        } catch {
            throw CLIError(code: "IO_ERROR", message: "Failed to write output PNG: \(error.localizedDescription)")
        }

        return RemoveBgResult(
            outputPath: outputURL.path,
            width: Int(ciImage.extent.width),
            height: Int(ciImage.extent.height)
        )
    }

    private static func validateInputFile(path: String) throws -> URL {
        let url = URL(fileURLWithPath: path)
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir), !isDir.boolValue else {
            throw CLIError(code: "FILE_NOT_FOUND", message: "Input file does not exist: \(path)")
        }
        return url
    }
}
