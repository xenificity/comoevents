import Foundation
import Speech
import AVFoundation

/// Turns speech into text with Apple's Speech framework. On-device when the iPhone supports it, so the
/// audio never leaves the phone; otherwise Apple's recognizer (no account, nothing stored by us).
/// Venue names are passed as contextual strings so "Dive Bar", "Blue Note" and "MyHouse" are heard right.
/// Stops by itself 1.6 s after the person stops talking.
@MainActor
final class SpeechListener: ObservableObject {
    enum State: Equatable { case idle, asking, listening, done, denied(String), failed(String) }
    @Published private(set) var state: State = .idle
    @Published private(set) var transcript = ""
    @Published private(set) var level: Float = 0      // 0...1, for the pulsing ring

    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private let engine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var silence: Task<Void, Never>?
    var onFinal: ((String) -> Void)?

    var hints: [String] = []
    /// Set when on-device recognition failed to start: the retry uses Apple's server recognizer.
    private var serverFallback = false
    private var lastError: String?

    func start() {
        guard state != .listening && state != .asking else { return }
        transcript = ""
        lastError = nil
        state = .asking
        Task {
            let speechOK = await withCheckedContinuation { (c: CheckedContinuation<Bool, Never>) in
                SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0 == .authorized) }
            }
            guard speechOK else { state = .denied("Allow Speech Recognition for CoMo Events in Settings to search by voice."); return }
            let micOK = await AVAudioApplication.requestRecordPermission()
            guard micOK else { state = .denied("Allow the Microphone for CoMo Events in Settings to search by voice."); return }
            #if DEBUG
            // Tests: SIMCTL_CHILD_VOICE_FILE=/path/to/clip.aiff recognizes a recorded clip instead of the mic.
            if let path = ProcessInfo.processInfo.environment["VOICE_FILE"] { recognizeFile(URL(fileURLWithPath: path)); return }
            #endif
            do { try begin() } catch {
                state = .failed("The microphone is busy. Try again, or type instead.")
                stopAudio()
            }
        }
    }

    private func begin() throws {
        guard let recognizer, recognizer.isAvailable else { throw NSError(domain: "speech", code: 1) }
        let session = AVAudioSession.sharedInstance()
        try session.setCategory(.record, mode: .measurement, options: [.duckOthers])
        try session.setActive(true, options: .notifyOthersOnDeactivation)
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = true
        req.contextualStrings = Array(hints.prefix(100))
        if recognizer.supportsOnDeviceRecognition && !serverFallback { req.requiresOnDeviceRecognition = true }
        req.taskHint = .search
        request = req
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.sampleRate > 0 else { throw NSError(domain: "speech", code: 2) }
        input.removeTap(onBus: 0)
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [weak self] buf, _ in
            req.append(buf)
            // Loudness for the ring: RMS of the first channel.
            guard let ch = buf.floatChannelData?[0] else { return }
            let n = Int(buf.frameLength)
            var sum: Float = 0
            for i in stride(from: 0, to: n, by: 4) { sum += ch[i] * ch[i] }
            let rms = sqrt(sum / Float(max(n / 4, 1)))
            let lvl = min(1, rms * 12)
            Task { @MainActor in self?.level = lvl }
        }
        engine.prepare()
        try engine.start()
        state = .listening
        task = recognizer.recognitionTask(with: req) { [weak self] result, error in
            let text = result?.bestTranscription.formattedString
            let final = result?.isFinal ?? false
            #if DEBUG
            if let error { print("[voice] recognition error:", error.localizedDescription) }
            #endif
            Task { @MainActor in
                guard let self, self.request === req else { return }   // ignore a replaced or finished request
                if let text, !text.isEmpty { self.transcript = text; self.armSilenceTimer() }
                // On-device model missing or broken before any words: try once more with Apple's server recognizer.
                if error != nil, self.transcript.isEmpty, self.state == .listening, req.requiresOnDeviceRecognition, !self.serverFallback {
                    self.serverFallback = true
                    self.silence?.cancel()
                    self.stopAudio()
                    do { try self.begin() } catch { self.state = .failed("Voice search isn't available right now. Type instead.") }
                    return
                }
                if let error, self.transcript.isEmpty { self.lastError = error.localizedDescription }
                if final || (error != nil && self.state == .listening) { self.finish() }
            }
        }
        armSilenceTimer(first: true)
    }

    #if DEBUG
    private func recognizeFile(_ url: URL) {
        guard let recognizer else { state = .failed("No recognizer"); return }
        print("[voice] recognizing file", url.path, FileManager.default.fileExists(atPath: url.path), recognizer.isAvailable, recognizer.supportsOnDeviceRecognition)
        let req = SFSpeechURLRecognitionRequest(url: url)
        req.contextualStrings = Array(hints.prefix(100))
        state = .listening
        task = recognizer.recognitionTask(with: req) { [weak self] result, error in
            let text = result?.bestTranscription.formattedString
            let final = result?.isFinal ?? false
            Task { @MainActor in
                guard let self else { return }
                print("[voice] file:", text ?? "-", final, error?.localizedDescription ?? "")
                if let text { self.transcript = text }
                if let error, self.transcript.isEmpty { self.lastError = error.localizedDescription }
                if final || error != nil { self.finish() }
            }
        }
    }
    #endif

    /// Wait for a pause: 1.6 s after the last word (6 s if nothing has been said yet).
    private func armSilenceTimer(first: Bool = false) {
        silence?.cancel()
        silence = Task { [weak self] in
            try? await Task.sleep(nanoseconds: first ? 6_000_000_000 : 1_600_000_000)
            guard !Task.isCancelled else { return }
            self?.finish()
        }
    }

    func finish() {
        guard state == .listening else { return }
        silence?.cancel()
        request?.endAudio()
        task?.finish()
        stopAudio()
        let text = transcript.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else {
            state = .failed(lastError == nil || lastError!.lowercased().contains("no speech")
                            ? "I didn't catch that. Tap the mic and try again, or type instead."
                            : "Voice search isn't available right now. Type instead.")
            return
        }
        state = .done
        onFinal?(text)
    }

    func cancel() {
        silence?.cancel()
        task?.cancel()
        stopAudio()
        state = .idle
    }

    private func stopAudio() {
        if engine.isRunning { engine.stop() }
        engine.inputNode.removeTap(onBus: 0)
        request = nil
        task = nil
        level = 0
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }
}
