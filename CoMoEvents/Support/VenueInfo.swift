import SwiftUI
import UIKit

/// Photos and usual prices per venue, from comoevent.com/venueinfo.json (scripts/build_venueinfo.py).
/// Photos are the venue's past event pictures (as each listing published them) and its own recent
/// Instagram posts (Meta's official API); each one links back to where it came from.
struct VenuePhoto: Codable, Hashable, Identifiable {
    let u: String          // image URL
    let t: String          // event title or first caption line
    let d: String          // yyyy-MM-dd
    let s: String          // source name ("Instagram", "Eventbrite", …)
    let l: String?         // link to the post or listing
    let h: String?         // Instagram handle, Instagram photos only
    var id: String { u }
    var url: URL? { URL(string: u) }
    var link: URL? { l.flatMap { $0.isEmpty ? nil : URL(string: $0) } }
    var credit: String { h.map { "@\($0) on Instagram" } ?? (s.isEmpty ? "Event listing" : s) }
    var dateText: String {
        guard let date = VenuePhoto.iso.date(from: d) else { return "" }
        return VenuePhoto.out.string(from: date)
    }
    private static let iso: DateFormatter = { let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; f.locale = Locale(identifier: "en_US_POSIX"); return f }()
    private static let out: DateFormatter = { let f = DateFormatter(); f.dateFormat = "MMM d"; return f }()
}

struct VenuePrice: Codable, Hashable {
    let n: Int
    let free: Int
    let lo: Double?
    let hi: Double?
    /// "Usually $5–10", "Usually free", or nil when there are too few priced events to say.
    var usualText: String? {
        if let lo, let hi, n - free >= 2 { return "Usually \(Event.priceRange(lo, hi))" }
        if free >= 2 && free * 2 >= n { return "Usually free" }
        return nil
    }
}

struct VenueInfoRow: Codable, Hashable {
    let name: String
    let photos: [VenuePhoto]?
    let price: VenuePrice?
    let instagram: String?
    let ig: [VenuePhoto]?
    /// Instagram first (what the place looks like now), then past events.
    var allPhotos: [VenuePhoto] { (ig ?? []) + (photos ?? []) }
}

private struct VenueInfoFile: Codable {
    let venues: [String: VenueInfoRow]
    let alias: [String: String]?
}

@MainActor
final class VenueInfoStore: ObservableObject {
    static let shared = VenueInfoStore()
    @Published private(set) var venues: [String: VenueInfoRow] = [:]
    private var alias: [String: String] = [:]
    private var lastRemote: Date?
    static let remoteURL = URL(string: "https://comoevent.com/venueinfo.json")!

    private init() {
        if let u = Bundle.main.url(forResource: "venueinfo", withExtension: "json"), let d = try? Data(contentsOf: u) { load(d) }
    }

    private func load(_ data: Data) {
        guard let f = try? JSONDecoder().decode(VenueInfoFile.self, from: data), !f.venues.isEmpty else { return }
        venues = f.venues; alias = f.alias ?? [:]
    }

    /// At most every 30 minutes (Instagram picture links expire, so the remote copy matters).
    func refresh() async {
        if let t = lastRemote, Date().timeIntervalSince(t) < 1800 { return }
        var req = URLRequest(url: Self.remoteURL); req.timeoutInterval = 15; req.cachePolicy = .reloadRevalidatingCacheData
        guard let (d, r) = try? await URLSession.shared.data(for: req), (r as? HTTPURLResponse)?.statusCode == 200 else { return }
        lastRemote = Date()
        load(d)
    }

    /// Same as scripts/build_venueinfo.py key(): SmartSearch.norm without a leading "the".
    nonisolated static func key(_ name: String?) -> String {
        var k = SmartSearch.norm(name)
        if k.hasPrefix("the ") { k.removeFirst(4) }
        return k
    }

    func info(for venue: String?) -> VenueInfoRow? {
        let k = Self.key(venue)
        guard k.count >= 3 else { return nil }
        if let r = venues[k] ?? alias[k].flatMap({ venues[$0] }) { return r }
        // "Dive Bar Columbia" vs "Dive Bar": one name inside the other, long enough to be safe.
        guard k.count >= 6 else { return nil }
        return venues.first { key, _ in key.count >= 6 && (k.hasPrefix(key + " ") || key.hasPrefix(k + " ")) }?.value
    }

    /// Photos for an event: its venue's gallery; when the venue has none, pictures of similar past
    /// events elsewhere (same distinctive title words: "trivia", "drag", "karaoke"), marked as such.
    func photos(for e: Event, limit: Int = 18) -> (photos: [VenuePhoto], similar: Bool) {
        let own = (info(for: e.venue)?.allPhotos ?? []).filter { $0.u != e.imageUrl }
        if own.count >= 3 { return (Array(own.prefix(limit)), false) }
        let stop = SmartSearch.shared.stop.union(["night", "nights", "live", "weekly", "with", "and", "the", "at", "show", "event", "club", "presents", "columbia", "como", "mizzou", "2026", "2027"])
        let words = Set(e.search.title.filter { $0.count >= 4 && !stop.contains($0) && Int($0) == nil })
        guard !words.isEmpty else { return (own, false) }
        var similar: [(VenuePhoto, Int)] = []
        let mine = Self.key(e.venue)
        for (k, row) in venues where k != mine {
            for p in row.photos ?? [] {
                let pw = Set(SmartSearch.words(p.t))
                let shared = words.intersection(pw).count
                if shared > 0 && p.u != e.imageUrl { similar.append((p, shared)) }
            }
        }
        let more = similar.sorted { $0.1 != $1.1 ? $0.1 > $1.1 : $0.0.d > $1.0.d }.map(\.0)
        var seen = Set<String>(), out = own
        for p in more where seen.insert(SmartSearch.norm(p.t)).inserted { out.append(p); if out.count >= limit { break } }
        return (out, own.isEmpty && !out.isEmpty)
    }
}

// MARK: - Image cache

/// Decoded, downsampled images kept in memory, so galleries scroll without re-decoding.
final class ImageCache {
    static let shared = ImageCache()
    private let cache = NSCache<NSString, UIImage>()
    private var inflight: [String: Task<UIImage?, Never>] = [:]
    private let lock = NSLock()
    private init() { cache.totalCostLimit = 120 * 1024 * 1024 }

    func cached(_ url: URL, size: CGFloat) -> UIImage? { cache.object(forKey: "\(url.absoluteString)#\(Int(size))" as NSString) }

    func image(_ url: URL, size: CGFloat) async -> UIImage? {
        let key = "\(url.absoluteString)#\(Int(size))"
        if let img = cache.object(forKey: key as NSString) { return img }
        lock.lock()
        if let t = inflight[key] { lock.unlock(); return await t.value }
        let task = Task<UIImage?, Never> {
            var req = URLRequest(url: url); req.timeoutInterval = 20
            guard let (data, resp) = try? await URLSession.shared.data(for: req),
                  ((resp as? HTTPURLResponse)?.statusCode ?? 200) < 400 else { return nil }
            return Self.downsample(data, to: size)
        }
        inflight[key] = task
        lock.unlock()
        let img = await task.value
        lock.lock(); inflight[key] = nil; lock.unlock()
        if let img { cache.setObject(img, forKey: key as NSString, cost: Int(img.size.width * img.size.height * img.scale * img.scale * 4)) }
        return img
    }

    /// ImageIO thumbnail at the size it is shown (WebP and JPEG alike), far cheaper than UIImage(data:).
    static func downsample(_ data: Data, to points: CGFloat) -> UIImage? {
        guard let src = CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary) else { return nil }
        let px = points * 3
        let opts: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceShouldCacheImmediately: true,
                                     kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: px]
        guard let cg = CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary) else { return nil }
        return UIImage(cgImage: cg)
    }
}

/// A remote picture that fills its frame, fades in, and hides itself (calls onFail) when the link is dead.
struct RemoteImage: View {
    let url: URL?
    var size: CGFloat = 200
    var fit = false
    var onFail: (() -> Void)? = nil
    @State private var image: UIImage?
    @State private var failed = false

    var body: some View {
        Color.clear
            .overlay {
                if let image {
                    Image(uiImage: image).resizable().aspectRatio(contentMode: fit ? .fit : .fill)
                        .transition(.opacity)
                } else if failed {
                    Image(systemName: "photo").font(.title3).foregroundStyle(.secondary)
                } else {
                    Rectangle().fill(Color.secondary.opacity(0.12)).overlay(ProgressView().controlSize(.small))
                }
            }
            .clipped()
            .task(id: url) {
                guard let url else { failed = true; return }
                if let c = ImageCache.shared.cached(url, size: size) { image = c; return }
                let img = await ImageCache.shared.image(url, size: size)
                withAnimation(.easeOut(duration: 0.2)) { image = img; failed = img == nil }
                if img == nil { onFail?() }
            }
    }
}

// MARK: - Gallery

/// "Photos from Dive Bar": a 3-column grid like an Instagram profile. Tapping opens a swipeable viewer.
struct VenueGallery: View {
    let title: String
    let photos: [VenuePhoto]
    var similar = false
    var instagram: String? = nil
    @State private var open: VenuePhoto?
    @State private var dead: Set<String> = []
    @Environment(\.openURL) private var openURL

    private var shown: [VenuePhoto] { photos.filter { !dead.contains($0.u) } }

    var body: some View {
        if !shown.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Label(similar ? "Photos from similar events" : title, systemImage: "photo.on.rectangle.angled")
                        .font(.subheadline.weight(.bold))
                    Spacer()
                    if let h = instagram, let u = URL(string: "https://www.instagram.com/\(h)/") {
                        Button { Analytics.tap("gallery-instagram"); openURL(u) } label: {
                            Text("@\(h)").font(.caption.weight(.bold)).padding(.horizontal, 10).padding(.vertical, 5).glass(Capsule(), interactive: true)
                        }.buttonStyle(.plain)
                    }
                }
                let cols = Array(repeating: GridItem(.flexible(), spacing: 3), count: 3)
                LazyVGrid(columns: cols, spacing: 3) {
                    ForEach(shown.prefix(12)) { p in
                        Button { SoundPlayer.tap(); open = p; Analytics.tap("gallery-open") } label: {
                            RemoteImage(url: p.url, size: 140) { dead.insert(p.u) }
                                .aspectRatio(1, contentMode: .fill)
                                .overlay(alignment: .topTrailing) {
                                    if p.h != nil { Image(systemName: "camera.fill").font(.system(size: 10, weight: .bold)).foregroundStyle(.white).shadow(radius: 2).padding(5) }
                                }
                                .contentShape(Rectangle())
                        }
                        .buttonStyle(CardPressStyle())
                        .accessibilityLabel("Photo: \(p.t)")
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                Text(similar ? "Pictures of events like this one at other places in Columbia. Tap one to see where it came from."
                             : "From past events here and the place's own posts. Tap a photo to see where it came from.")
                    .font(.caption2).foregroundStyle(.secondary)
            }
            .padding(14)
            .glass(RoundedRectangle(cornerRadius: 22, style: .continuous))
            .fullScreenCover(item: $open) { p in PhotoViewer(photos: shown, start: p) }
        }
    }
}

/// Full-screen, swipeable photos with credit and a link back to the post or listing.
struct PhotoViewer: View {
    let photos: [VenuePhoto]
    let start: VenuePhoto
    @State private var current: String = ""
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL

    var body: some View {
        ZStack(alignment: .top) {
            Color.black.ignoresSafeArea()
            TabView(selection: $current) {
                ForEach(photos) { p in
                    VStack(spacing: 14) {
                        Spacer(minLength: 0)
                        RemoteImage(url: p.url, size: 420, fit: true).frame(maxWidth: .infinity).frame(maxHeight: 520)
                        VStack(alignment: .leading, spacing: 6) {
                            if !p.t.isEmpty { Text(p.t).font(.headline).foregroundStyle(.white).lineLimit(3) }
                            HStack(spacing: 6) {
                                Text(p.credit)
                                if !p.dateText.isEmpty { Text("· \(p.dateText)") }
                            }.font(.caption).foregroundStyle(.white.opacity(0.7))
                            if let link = p.link {
                                Button { Analytics.tap("gallery-source"); openURL(link) } label: {
                                    Label(p.h != nil ? "Open on Instagram" : "Open the listing", systemImage: "arrow.up.right")
                                        .font(.caption.weight(.bold)).foregroundStyle(Theme.ink)
                                        .padding(.horizontal, 12).padding(.vertical, 8).background(Theme.yellow, in: Capsule())
                                }.buttonStyle(.plain)
                            }
                        }
                        .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 20)
                        Spacer(minLength: 0)
                    }
                    .tag(p.id)
                }
            }
            .tabViewStyle(.page(indexDisplayMode: .automatic))
            HStack {
                Text("\((photos.firstIndex { $0.id == current } ?? 0) + 1) of \(photos.count)")
                    .font(.caption.weight(.bold)).foregroundStyle(.white.opacity(0.8))
                Spacer()
                Button { dismiss() } label: {
                    Image(systemName: "xmark").font(.system(size: 15, weight: .bold)).foregroundStyle(.white)
                        .frame(width: 36, height: 36).background(.white.opacity(0.18), in: Circle())
                }
                .accessibilityLabel("Close")
            }
            .padding(.horizontal, 18).padding(.top, 8)
        }
        .onAppear { current = start.id }
        .statusBarHidden()
    }
}
