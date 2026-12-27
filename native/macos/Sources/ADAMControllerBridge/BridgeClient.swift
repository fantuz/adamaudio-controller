import Foundation

public enum BridgeClientError: LocalizedError, Equatable, Sendable {
    case helperMissing
    case helperExited
    case malformedResponse
    case responseTooLarge
    case incompatibleProtocol
    case unexpectedResponse
    case timedOut
    case cancelled
    case writeFailed

    public var errorDescription: String? {
        switch self {
        case .helperMissing: return "The bundled ADAM helper is missing. Reinstall the app."
        case .helperExited: return "The ADAM helper stopped. Retry to start a fresh Demo session."
        case .malformedResponse: return "The ADAM helper returned an invalid response."
        case .responseTooLarge: return "The ADAM helper response exceeded 64 KiB."
        case .incompatibleProtocol: return "This app and its ADAM helper are incompatible."
        case .unexpectedResponse: return "The ADAM helper returned an unexpected response."
        case .timedOut: return "The ADAM helper did not answer in time."
        case .cancelled: return "The request was cancelled."
        case .writeFailed: return "The request could not be sent to the ADAM helper."
        }
    }
}

public final class BridgeClient: @unchecked Sendable {
    private struct Pending {
        let continuation: CheckedContinuation<BridgeResponse, Error>
        let timeout: Task<Void, Never>
    }

    private let helperURL: URL
    private let lock = NSLock()
    private let writeLock = NSLock()
    private var process: Process?
    private var writer: FileHandle?
    private var reader: FileHandle?
    private var buffer = Data()
    private var pending: [String: Pending] = [:]

    public init(helperURL: URL) {
        self.helperURL = helperURL
    }

    deinit {
        stop()
    }

    public func request(
        _ method: String,
        expectedRevision: Int? = nil,
        params: [String: JSONValue]? = nil,
        timeoutSeconds: Double = 5
    ) async throws -> BridgeResponse {
        try startIfNeeded()
        let id = UUID().uuidString.lowercased()
        let request = BridgeRequest(
            id: id,
            method: method,
            expectedRevision: expectedRevision,
            params: params
        )
        var data = try JSONEncoder().encode(request)
        guard data.count < nativeBridgeMaximumFrame else {
            throw BridgeClientError.responseTooLarge
        }
        data.append(0x0A)

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                let timeout = Task { [weak self] in
                    let nanoseconds = UInt64(max(0.1, timeoutSeconds) * 1_000_000_000)
                    try? await Task.sleep(nanoseconds: nanoseconds)
                    self?.finish(id: id, result: .failure(BridgeClientError.timedOut))
                }
                lock.lock()
                pending[id] = Pending(continuation: continuation, timeout: timeout)
                let handle = writer
                lock.unlock()
                do {
                    writeLock.lock()
                    defer { writeLock.unlock() }
                    try handle?.write(contentsOf: data)
                    if handle == nil {
                        finish(id: id, result: .failure(BridgeClientError.helperExited))
                    }
                } catch {
                    finish(id: id, result: .failure(BridgeClientError.writeFailed))
                }
            }
        } onCancel: {
            self.finish(id: id, result: .failure(BridgeClientError.cancelled))
        }
    }

    public func stop() {
        lock.lock()
        let process = self.process
        let reader = self.reader
        let writer = self.writer
        self.process = nil
        self.reader = nil
        self.writer = nil
        buffer.removeAll(keepingCapacity: false)
        let waiting = Array(pending.values)
        pending.removeAll()
        lock.unlock()
        reader?.readabilityHandler = nil
        try? writer?.close()
        if process?.isRunning == true {
            process?.terminate()
        }
        for item in waiting {
            item.timeout.cancel()
            item.continuation.resume(throwing: BridgeClientError.helperExited)
        }
    }

    private func startIfNeeded() throws {
        lock.lock()
        if process?.isRunning == true {
            lock.unlock()
            return
        }
        lock.unlock()
        guard FileManager.default.isExecutableFile(atPath: helperURL.path) else {
            throw BridgeClientError.helperMissing
        }

        let process = Process()
        let input = Pipe()
        let output = Pipe()
        process.executableURL = helperURL
        process.arguments = ["native-bridge"]
        process.environment = ["PATH": "/usr/bin:/bin", "PYTHONUTF8": "1"]
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {
                self?.failAll(BridgeClientError.helperExited)
            } else {
                self?.receive(data)
            }
        }
        process.terminationHandler = { [weak self] _ in
            self?.failAll(BridgeClientError.helperExited)
        }
        do {
            try process.run()
        } catch {
            output.fileHandleForReading.readabilityHandler = nil
            throw BridgeClientError.helperMissing
        }
        lock.lock()
        self.process = process
        self.writer = input.fileHandleForWriting
        self.reader = output.fileHandleForReading
        lock.unlock()
    }

    private func receive(_ data: Data) {
        var lines: [Data] = []
        lock.lock()
        buffer.append(data)
        if buffer.count > nativeBridgeMaximumFrame && !buffer.contains(0x0A) {
            lock.unlock()
            failAll(BridgeClientError.responseTooLarge)
            stop()
            return
        }
        while let newline = buffer.firstIndex(of: 0x0A) {
            let line = buffer[..<newline]
            buffer.removeSubrange(...newline)
            if line.count > nativeBridgeMaximumFrame {
                lock.unlock()
                failAll(BridgeClientError.responseTooLarge)
                stop()
                return
            }
            lines.append(Data(line))
        }
        lock.unlock()

        for line in lines where !line.isEmpty {
            do {
                let response = try JSONDecoder().decode(BridgeResponse.self, from: line)
                try response.validate()
                guard let id = response.id else {
                    throw BridgeClientError.unexpectedResponse
                }
                finish(id: id, result: .success(response))
            } catch let error as BridgeClientError {
                failAll(error)
            } catch {
                failAll(BridgeClientError.malformedResponse)
            }
        }
    }

    private func finish(id: String, result: Result<BridgeResponse, Error>) {
        lock.lock()
        let item = pending.removeValue(forKey: id)
        lock.unlock()
        guard let item else { return }
        item.timeout.cancel()
        item.continuation.resume(with: result)
    }

    private func failAll(_ error: Error) {
        lock.lock()
        let waiting = Array(pending.values)
        pending.removeAll()
        lock.unlock()
        for item in waiting {
            item.timeout.cancel()
            item.continuation.resume(throwing: error)
        }
    }
}
