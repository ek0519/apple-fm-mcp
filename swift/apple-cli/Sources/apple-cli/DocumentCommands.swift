import AppKit
import CoreGraphics
import Foundation
import PDFKit
import Vision

struct DocumentParagraph: Encodable {
    let text: String
    let boundingBox: BoundingBox

    enum CodingKeys: String, CodingKey {
        case text
        case boundingBox = "bounding_box"
    }
}

struct DocumentTableCell: Encodable {
    let text: String
    let row: Int
    let column: Int
}

struct DocumentTable: Encodable {
    let rows: [[DocumentTableCell]]
    let boundingBox: BoundingBox

    enum CodingKeys: String, CodingKey {
        case rows
        case boundingBox = "bounding_box"
    }
}

struct DocumentListItem: Encodable {
    let marker: String
    let text: String
}

struct DocumentList: Encodable {
    let items: [DocumentListItem]
    let boundingBox: BoundingBox

    enum CodingKeys: String, CodingKey {
        case items
        case boundingBox = "bounding_box"
    }
}

struct DocumentParseResult: Encodable {
    let text: String
    let paragraphs: [DocumentParagraph]
    let tables: [DocumentTable]
    let lists: [DocumentList]
}

enum PDFExtractionMode: String {
    case auto
    case digital
    case ocr
}

struct PDFPageResult: Encodable {
    let pageNumber: Int
    let text: String
    let usedOcr: Bool
    let detectedType: String
    let extractionMethod: String

    enum CodingKeys: String, CodingKey {
        case pageNumber = "page_number"
        case text
        case usedOcr = "used_ocr"
        case detectedType = "detected_type"
        case extractionMethod = "extraction_method"
    }
}

struct PDFMetadata: Encodable {
    let title: String?
    let author: String?
    let subject: String?
    let creator: String?
    let producer: String?
}

struct PDFExtractResult: Encodable {
    let pageCount: Int
    let text: String
    let pages: [PDFPageResult]
    let metadata: PDFMetadata
    let detectedType: String
    let extractionMethod: String

    enum CodingKeys: String, CodingKey {
        case pageCount = "page_count"
        case text
        case pages
        case metadata
        case detectedType = "detected_type"
        case extractionMethod = "extraction_method"
    }
}

enum DocumentCommands {
    static func runDocument(args: [String]) async throws -> DocumentParseResult {
        guard args.count == 1, let imagePath = args.first, !imagePath.hasPrefix("-") else {
            throw CLIError(code: "INVALID_ARGUMENTS", message: "Usage: apple-cli document <image_path>")
        }

        let imageURL = try validateInputFile(path: imagePath)

        guard #available(macOS 26.0, *) else {
            throw CLIError(
                code: "UNSUPPORTED_OS",
                message: "RecognizeDocumentsRequest requires macOS 26.0 or newer"
            )
        }

        let request = RecognizeDocumentsRequest()
        let observations: [DocumentObservation]
        do {
            observations = try await request.perform(on: imageURL)
        } catch {
            throw CLIError(code: "VISION_ERROR", message: "Document recognition failed: \(error.localizedDescription)")
        }

        var fullTexts: [String] = []
        var paragraphs: [DocumentParagraph] = []
        var tables: [DocumentTable] = []
        var lists: [DocumentList] = []

        for observation in observations {
            let container = observation.document
            let transcript = container.text.transcript
            if !transcript.isEmpty {
                fullTexts.append(transcript)
            }

            for paragraph in container.paragraphs {
                paragraphs.append(
                    DocumentParagraph(
                        text: paragraph.transcript,
                        boundingBox: BoundingBox(rect: paragraph.boundingRegion.boundingBox.cgRect)
                    )
                )
            }

            for table in container.tables {
                let encodedRows = table.rows.enumerated().map { rowIdx, rowCells in
                    rowCells.enumerated().map { colIdx, cell in
                        DocumentTableCell(
                            text: cell.content.text.transcript,
                            row: cell.rowRange.lowerBound >= 0 ? cell.rowRange.lowerBound : rowIdx,
                            column: cell.columnRange.lowerBound >= 0 ? cell.columnRange.lowerBound : colIdx
                        )
                    }
                }
                tables.append(
                    DocumentTable(
                        rows: encodedRows,
                        boundingBox: BoundingBox(rect: table.boundingRegion.boundingBox.cgRect)
                    )
                )
            }

            for list in container.lists {
                let items = list.items.map { item in
                    let body = item.itemString.isEmpty ? item.content.text.transcript : item.itemString
                    return DocumentListItem(marker: item.markerString, text: body)
                }
                lists.append(
                    DocumentList(
                        items: items,
                        boundingBox: BoundingBox(rect: list.boundingRegion.boundingBox.cgRect)
                    )
                )
            }
        }

        return DocumentParseResult(
            text: fullTexts.joined(separator: "\n"),
            paragraphs: paragraphs,
            tables: tables,
            lists: lists
        )
    }

    static func runPDF(args: [String]) throws -> PDFExtractResult {
        guard let pdfPath = args.first, !pdfPath.hasPrefix("-") else {
            throw CLIError(
                code: "INVALID_ARGUMENTS",
                message: "Usage: apple-cli pdf <pdf_path> [--pages 1-3,5] [--mode auto|digital|ocr] [--min-digital-chars 20] [--ocr-fallback] [--langs zh-Hant,zh-Hans,en-US]"
            )
        }

        var pagesSpec: String?
        var mode: PDFExtractionMode?
        var minDigitalChars = 20
        var ocrFallback = false
        var languages = ["zh-Hant", "zh-Hans", "en-US"]

        var index = 1
        while index < args.count {
            let arg = args[index]
            switch arg {
            case "--pages":
                guard index + 1 < args.count else {
                    throw CLIError(code: "INVALID_ARGUMENTS", message: "--pages requires a range string")
                }
                pagesSpec = args[index + 1]
                index += 2
            case "--mode":
                guard index + 1 < args.count, let parsedMode = PDFExtractionMode(rawValue: args[index + 1]) else {
                    throw CLIError(
                        code: "INVALID_ARGUMENTS",
                        message: "--mode must be one of: auto, digital, ocr"
                    )
                }
                mode = parsedMode
                index += 2
            case "--min-digital-chars":
                guard index + 1 < args.count,
                      let parsedMinChars = Int(args[index + 1]),
                      parsedMinChars >= 0 else {
                    throw CLIError(
                        code: "INVALID_ARGUMENTS",
                        message: "--min-digital-chars must be a non-negative integer"
                    )
                }
                minDigitalChars = parsedMinChars
                index += 2
            case "--ocr-fallback":
                ocrFallback = true
                index += 1
            case "--langs":
                guard index + 1 < args.count else {
                    throw CLIError(code: "INVALID_ARGUMENTS", message: "--langs requires a comma-separated value")
                }
                let parsed = args[index + 1]
                    .split(separator: ",")
                    .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
                    .filter { !$0.isEmpty }
                if !parsed.isEmpty {
                    languages = parsed
                }
                index += 2
            default:
                throw CLIError(code: "INVALID_ARGUMENTS", message: "Unknown argument: \(arg)")
            }
        }

        let effectiveMode: PDFExtractionMode = mode ?? (ocrFallback ? .auto : .digital)

        let pdfURL = try validateInputFile(path: pdfPath)
        guard let document = PDFDocument(url: pdfURL) else {
            throw CLIError(code: "INVALID_PDF", message: "Failed to open PDF document: \(pdfPath)")
        }

        let pageCount = document.pageCount
        let selectedPages = try parsePageSelection(pagesSpec, maxPages: pageCount)

        var pageResults: [PDFPageResult] = []
        var pageTexts: [String] = []
        pageResults.reserveCapacity(selectedPages.count)

        for pageNumber in selectedPages {
            guard let page = document.page(at: pageNumber - 1) else {
                continue
            }
            let embeddedText = page.string ?? ""
            let nonWhitespaceCount = embeddedText.unicodeScalars.filter {
                !CharacterSet.whitespacesAndNewlines.contains($0)
            }.count
            let detectedType = nonWhitespaceCount < minDigitalChars ? "scanned" : "digital"

            let shouldUseOcr: Bool
            switch effectiveMode {
            case .digital:
                shouldUseOcr = false
            case .ocr:
                shouldUseOcr = true
            case .auto:
                shouldUseOcr = (detectedType == "scanned")
            }

            let text: String
            let usedOcr: Bool
            let extractionMethod: String
            if shouldUseOcr {
                text = try ocrPDFPage(page, languages: languages) ?? ""
                usedOcr = true
                extractionMethod = "ocr"
            } else {
                text = embeddedText
                usedOcr = false
                extractionMethod = "digital"
            }

            pageResults.append(
                PDFPageResult(
                    pageNumber: pageNumber,
                    text: text,
                    usedOcr: usedOcr,
                    detectedType: detectedType,
                    extractionMethod: extractionMethod
                )
            )
            if !text.isEmpty {
                pageTexts.append(text)
            }
        }

        let attrs = document.documentAttributes ?? [:]
        let metadata = PDFMetadata(
            title: attrs[PDFDocumentAttribute.titleAttribute] as? String,
            author: attrs[PDFDocumentAttribute.authorAttribute] as? String,
            subject: attrs[PDFDocumentAttribute.subjectAttribute] as? String,
            creator: attrs[PDFDocumentAttribute.creatorAttribute] as? String,
            producer: attrs[PDFDocumentAttribute.producerAttribute] as? String
        )

        return PDFExtractResult(
            pageCount: pageCount,
            text: pageTexts.joined(separator: "\n"),
            pages: pageResults,
            metadata: metadata,
            detectedType: summarizeClassification(pageResults.map(\.detectedType)),
            extractionMethod: summarizeClassification(pageResults.map(\.extractionMethod))
        )
    }

    private static func summarizeClassification(_ values: [String]) -> String {
        let unique = Set(values)
        if unique.count == 1, let single = unique.first {
            return single
        }
        if unique.count > 1 {
            return "mixed"
        }
        return "digital"
    }

    private static func parsePageSelection(_ spec: String?, maxPages: Int) throws -> [Int] {
        guard maxPages > 0 else {
            return []
        }
        guard let rawSpec = spec?.trimmingCharacters(in: .whitespacesAndNewlines), !rawSpec.isEmpty else {
            return Array(1...maxPages)
        }

        var selected: [Int] = []
        var seen = Set<Int>()

        for token in rawSpec.split(separator: ",") {
            let part = token.trimmingCharacters(in: .whitespacesAndNewlines)
            if part.isEmpty { continue }

            if part.contains("-") {
                let bounds = part.split(separator: "-", omittingEmptySubsequences: false)
                guard bounds.count == 2,
                      let start = Int(bounds[0]),
                      let end = Int(bounds[1]),
                      start >= 1,
                      end >= start,
                      end <= maxPages else {
                    throw CLIError(
                        code: "INVALID_ARGUMENTS",
                        message: "Invalid page range '\(part)' for PDF with \(maxPages) pages"
                    )
                }
                for p in start...end where seen.insert(p).inserted {
                    selected.append(p)
                }
            } else {
                guard let pageNum = Int(part), pageNum >= 1, pageNum <= maxPages else {
                    throw CLIError(
                        code: "INVALID_ARGUMENTS",
                        message: "Invalid page number '\(part)' for PDF with \(maxPages) pages"
                    )
                }
                if seen.insert(pageNum).inserted {
                    selected.append(pageNum)
                }
            }
        }

        if selected.isEmpty {
            throw CLIError(code: "INVALID_ARGUMENTS", message: "No valid pages specified")
        }
        return selected
    }

    private static func ocrPDFPage(_ page: PDFPage, languages: [String]) throws -> String? {
        let bounds = page.bounds(for: .mediaBox)
        let scale: CGFloat = 2.0
        let width = max(Int(bounds.width * scale), 1)
        let height = max(Int(bounds.height * scale), 1)

        guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB),
              let context = CGContext(
                data: nil,
                width: width,
                height: height,
                bitsPerComponent: 8,
                bytesPerRow: 0,
                space: colorSpace,
                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
              ) else {
            return nil
        }

        context.setFillColor(NSColor.white.cgColor)
        context.fill(CGRect(x: 0, y: 0, width: width, height: height))
        context.scaleBy(x: scale, y: scale)
        page.draw(with: .mediaBox, to: context)

        guard let cgImage = context.makeImage() else {
            return nil
        }

        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = true
        request.recognitionLanguages = languages

        let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
        try handler.perform([request])

        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        return lines.isEmpty ? nil : lines.joined(separator: "\n")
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
