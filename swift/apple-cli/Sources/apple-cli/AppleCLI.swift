import Foundation

@main
struct AppleCLI {
    static func main() async {
        let args = Array(CommandLine.arguments.dropFirst())
        guard let subcommand = args.first else {
            emitError(
                code: "INVALID_ARGUMENTS",
                message: "Missing subcommand. Available: ocr, barcode, remove-bg, document, pdf"
            )
        }

        let subArgs = Array(args.dropFirst())
        do {
            switch subcommand {
            case "ocr":
                let result = try VisionCommands.runOCR(args: subArgs)
                emitSuccess(result)
            case "barcode":
                let result = try VisionCommands.runBarcode(args: subArgs)
                emitSuccess(result)
            case "remove-bg":
                let result = try VisionCommands.runRemoveBg(args: subArgs)
                emitSuccess(result)
            case "document":
                let result = try await DocumentCommands.runDocument(args: subArgs)
                emitSuccess(result)
            case "pdf":
                let result = try DocumentCommands.runPDF(args: subArgs)
                emitSuccess(result)
            default:
                emitError(
                    code: "UNKNOWN_SUBCOMMAND",
                    message: "Unknown subcommand '\(subcommand)'. Available: ocr, barcode, remove-bg, document, pdf"
                )
            }
        } catch let error as CLIError {
            emitError(code: error.code, message: error.message)
        } catch {
            emitError(code: "INTERNAL_ERROR", message: error.localizedDescription)
        }
    }
}
