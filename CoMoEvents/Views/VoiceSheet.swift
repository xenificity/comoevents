import SwiftUI

/// The microphone sheet on the Map tab: listen, show the words live, then hand them to the map.
/// People can also type the same request, which is how it is tested in the simulator.
struct VoiceSheet: View {
    @StateObject private var listener = SpeechListener()
    @Environment(\.dismiss) private var dismiss
    @State private var typed = ""
    @State private var typing = false
    @FocusState private var fieldFocused: Bool
    let hints: [String]
    let onCommand: (String) -> Void

    static let examples = ["Parties near me right now", "What's at Dive Bar tonight", "Live music this weekend",
                           "Free food on campus today", "Trivia tomorrow", "Dog events this weekend",
                           "Something fun downtown tonight", "Family events near me"]

    var body: some View {
        VStack(spacing: 18) {
            Capsule().fill(.secondary.opacity(0.4)).frame(width: 40, height: 5).padding(.top, 8)
            Text(title).font(.title3.weight(.bold)).multilineTextAlignment(.center)
            Text(listener.transcript.isEmpty ? subtitle : "“\(listener.transcript)”")
                .font(listener.transcript.isEmpty ? .subheadline : .title3.weight(.semibold))
                .foregroundStyle(listener.transcript.isEmpty ? .secondary : .primary)
                .multilineTextAlignment(.center)
                .frame(minHeight: 54)
                .padding(.horizontal, 24)
                .animation(.snappy, value: listener.transcript)

            micButton

            if typing {
                HStack {
                    TextField("Type what you're looking for", text: $typed)
                        .textFieldStyle(.plain).submitLabel(.search).focused($fieldFocused)
                        .onSubmit { submitTyped() }
                    Button("Go") { submitTyped() }.font(.subheadline.weight(.bold)).disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty)
                }
                .padding(.horizontal, 16).padding(.vertical, 12)
                .glass(Capsule())
                .padding(.horizontal, 20)
            } else {
                Button { listener.cancel(); typing = true; fieldFocused = true } label: {
                    Label("Type instead", systemImage: "keyboard").font(.subheadline.weight(.semibold))
                }.buttonStyle(.plain).foregroundStyle(.secondary)
            }

            VStack(alignment: .leading, spacing: 8) {
                Text("Try saying").font(.caption.weight(.bold)).foregroundStyle(.secondary).padding(.horizontal, 20)
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(Self.examples, id: \.self) { ex in
                            Button { run(ex) } label: {
                                Text(ex).font(.caption.weight(.semibold)).padding(.horizontal, 12).padding(.vertical, 8)
                                    .glass(Capsule(), interactive: true)
                            }.buttonStyle(.plain)
                        }
                    }.padding(.horizontal, 20)
                }
            }
            Spacer(minLength: 0)
        }
        .onAppear {
            listener.hints = hints
            listener.onFinal = { text in run(text) }
            listener.start()
        }
        .onDisappear { listener.cancel() }
        .sensoryFeedback(.start, trigger: listener.state == .listening)
    }

    private var title: String {
        switch listener.state {
        case .listening: return "Listening…"
        case .asking: return "One moment…"
        case .denied: return "Voice is off"
        case .failed: return "Didn't catch that"
        case .done: return "Got it"
        case .idle: return typing ? "What are you looking for?" : "Tap the mic and ask"
        }
    }
    private var subtitle: String {
        switch listener.state {
        case .denied(let m), .failed(let m): return m
        default: return "Ask for events near you, at a place, or by kind and time."
        }
    }

    private var micButton: some View {
        let on = listener.state == .listening
        return Button {
            if on { listener.finish() } else { typing = false; listener.start() }
        } label: {
            ZStack {
                Circle().fill(Theme.yellow.opacity(0.25))
                    .frame(width: 128, height: 128)
                    .scaleEffect(on ? 1 + CGFloat(listener.level) * 0.45 : 0.85)
                    .animation(.easeOut(duration: 0.12), value: listener.level)
                Circle().fill(on ? Color.red : Theme.yellow).frame(width: 88, height: 88)
                    .shadow(color: (on ? Color.red : Theme.gold).opacity(0.4), radius: 12, y: 4)
                Image(systemName: on ? "stop.fill" : "mic.fill")
                    .font(.system(size: 34, weight: .bold)).foregroundStyle(on ? .white : Theme.ink)
                    .symbolEffect(.pulse, isActive: on)
            }
        }
        .buttonStyle(.plain)
        .accessibilityLabel(on ? "Stop listening" : "Start listening")
    }

    private func submitTyped() {
        let t = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return }
        run(t)
    }

    private func run(_ text: String) {
        listener.cancel()
        SoundPlayer.tap()
        dismiss()
        onCommand(text)
    }
}
