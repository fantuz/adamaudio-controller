import Foundation

public enum BridgeClientError: LocalizedError, Equatable, Sendable {
    case helperMissing
    case helperExited
    case malformedResponse
    case responseTooLarge
    case incompatibleProtocol
    case incompatibleVersion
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
        case .incompatibleVersion: return "The ADAM helper version does not match this app."
        case .unexpectedResponse: return "The ADAM helper returned an unexpected response."
        case .timedOut: return "The ADAM helper did not answer in time."
        case .cancelled: return "The request was cancelled."
        case .writeFailed: return "The request could not be sent to the ADAM helper."
        }
    }
}

public final class BridgeClient: @unchecked Sendable {
    public static let defaultRequestTimeoutSeconds: Double = 5
    public static let defaultStartupTimeoutSeconds: Double = 15

    private struct Pending {
        let continuation: CheckedContinuation<BridgeResponse, Error>
        let timeout: Task<Void, Never>
    }

    private let helperURL: URL
    private let requestTimeoutSeconds: Double
    private let startupTimeoutSeconds: Double
    private let lock = NSLock()
    private let startLock = NSLock()
    private let writeLock = NSLock()
    private var process: Process?
    private var writer: FileHandle?
    private var reader: FileHandle?
    private var buffer = Data()
    private var pending: [String: Pending] = [:]
    private var receivedValidResponse = false

    public convenience init(helperURL: URL) {
        self.init(
            helperURL: helperURL,
            requestTimeoutSeconds: Self.defaultRequestTimeoutSeconds,
            startupTimeoutSeconds: Self.defaultStartupTimeoutSeconds
        )
    }

    init(
        helperURL: URL,
        requestTimeoutSeconds: Double,
        startupTimeoutSeconds: Double
    ) {
        self.helperURL = helperURL
        self.requestTimeoutSeconds = requestTimeoutSeconds
        self.startupTimeoutSeconds = startupTimeoutSeconds
    }

    deinit {
        stop()
    }

    public func request(
        _ method: String,
        expectedRevision: Int? = nil,
        params: [String: JSONValue]? = nil,
        timeoutSeconds: Double? = nil
    ) async throws -> BridgeResponse {
        try Task.checkCancellation()
        try startIfNeeded()
        if Task.isCancelled {
            stop()
            throw BridgeClientError.cancelled
        }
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

        lock.lock()
        let defaultTimeoutSeconds = receivedValidResponse
            ? requestTimeoutSeconds
            : startupTimeoutSeconds
        lock.unlock()
        let effectiveTimeoutSeconds = timeoutSeconds ?? defaultTimeoutSeconds

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                let timeout = Task { [weak self] in
                    let nanoseconds = UInt64(
                        max(0.1, effectiveTimeoutSeconds) * 1_000_000_000
                    )
                    try? await Task.sleep(nanoseconds: nanoseconds)
                    guard !Task.isCancelled else { return }
                    self?.stop(with: BridgeClientError.timedOut)
                }
                if Task.isCancelled {
                    timeout.cancel()
                    self.stop()
                    continuation.resume(throwing: BridgeClientError.cancelled)
                    return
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
                        stop(with: BridgeClientError.helperExited)
                    }
                } catch {
                    stop(with: BridgeClientError.writeFailed)
                }
            }
        } onCancel: {
            self.stop(with: BridgeClientError.cancelled)
        }
    }

    public func stop() {
        stop(with: BridgeClientError.helperExited)
    }

    private func stop(with error: Error) {
        startLock.lock()
        defer { startLock.unlock() }
        stopCurrent(with: error)
    }

    private func stopCurrent(with error: Error) {
        lock.lock()
        let process = self.process
        let reader = self.reader
        let writer = self.writer
        self.process = nil
        self.reader = nil
        self.writer = nil
        buffer.removeAll(keepingCapacity: false)
        receivedValidResponse = false
        let waiting = Array(pending.values)
        pending.removeAll()
        lock.unlock()
        reader?.readabilityHandler = nil
        process?.terminationHandler = nil
        try? writer?.close()
        if process?.isRunning == true {
            process?.terminate()
        }
        for item in waiting {
            item.timeout.cancel()
            item.continuation.resume(throwing: error)
        }
    }

    private func startIfNeeded() throws {
        startLock.lock()
        defer { startLock.unlock() }
        lock.lock()
        let active = process?.isRunning == true
        let stale = process != nil
        if active {
            lock.unlock()
            return
        }
        lock.unlock()
        if stale { stopCurrent(with: BridgeClientError.helperExited) }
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
        output.fileHandleForReading.readabilityHandler = { [weak self, weak process] handle in
            guard let process else { return }
            let data = handle.availableData
            if data.isEmpty {
                self?.processFailed(process)
            } else {
                self?.receive(data, from: process)
            }
        }
        process.terminationHandler = { [weak self, weak process] _ in
            guard let process else { return }
            self?.processFailed(process)
        }
        do {
            try process.run()
        } catch {
            output.fileHandleForReading.readabilityHandler = nil
            process.terminationHandler = nil
            try? input.fileHandleForWriting.close()
            throw BridgeClientError.helperMissing
        }
        lock.lock()
        self.process = process
        self.writer = input.fileHandleForWriting
        self.reader = output.fileHandleForReading
        lock.unlock()
    }

    private func receive(_ data: Data, from source: Process) {
        var lines: [Data] = []
        lock.lock()
        guard process === source else {
            lock.unlock()
            return
        }
        buffer.append(data)
        if buffer.count > nativeBridgeMaximumFrame && !buffer.contains(0x0A) {
            lock.unlock()
            stop(with: BridgeClientError.responseTooLarge)
            return
        }
        while let newline = buffer.firstIndex(of: 0x0A) {
            let line = buffer[..<newline]
            buffer.removeSubrange(...newline)
            if line.count > nativeBridgeMaximumFrame {
                lock.unlock()
                stop(with: BridgeClientError.responseTooLarge)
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
                if !finish(id: id, result: .success(response)) {
                    throw BridgeClientError.unexpectedResponse
                }
            } catch let error as BridgeClientError {
                stop(with: error)
                return
            } catch {
                stop(with: BridgeClientError.malformedResponse)
                return
            }
        }
    }

    @discardableResult
    private func finish(id: String, result: Result<BridgeResponse, Error>) -> Bool {
        lock.lock()
        let item = pending.removeValue(forKey: id)
        if item != nil { receivedValidResponse = true }
        lock.unlock()
        guard let item else { return false }
        item.timeout.cancel()
        item.continuation.resume(with: result)
        return true
    }

    private func processFailed(_ candidate: Process) {
        lock.lock()
        let current = process === candidate
        lock.unlock()
        if current { stop(with: BridgeClientError.helperExited) }
    }
}
