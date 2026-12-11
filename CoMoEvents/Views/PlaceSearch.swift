import SwiftUI
import MapKit

/// A place someone picked on the map: one of our places, an Apple Maps point of interest, a street address
/// or an area ("downtown"). Areas and addresses show events nearby; places show events at that place.
struct PlaceTarget: Identifiable {
    let id = UUID()
    let name: String
    let coordinate: CLLocationCoordinate2D
    var address: String? = nil
    var place: Place? = nil
    var mapItem: MKMapItem? = nil
    /// Neighbourhood, street or campus: show everything within `radius`, not just one building.
    var isArea = false
    var radius: CLLocationDistance { isArea ? 450 : 60 }

    /// Events at this place (same name, or within the radius), soonest first; nothing that already ended.
    func events(in all: [Event], now: Date = Date()) -> [Event] {
        let here = CLLocation(latitude: coordinate.latitude, longitude: coordinate.longitude)
        let k = VenueInfoStore.key(place?.name ?? name).replacingOccurrences(of: " ", with: "")
        return all.filter { e in
            guard e.effectiveEnd >= now else { return false }
            if let c = e.coordinate, CLLocation(latitude: c.latitude, longitude: c.longitude).distance(from: here) <= radius { return true }
            guard !isArea, k.count >= 4 else { return false }
            let v = VenueInfoStore.key(e.venue).replacingOccurrences(of: " ", with: "")
            return !v.isEmpty && (v == k || (v.count > 6 && k.contains(v)) || (k.count > 6 && v.contains(k)))
        }
        .sorted { $0.startDate < $1.startDate }
    }

    static func from(_ p: Place) -> PlaceTarget {
        PlaceTarget(name: p.name, coordinate: p.coordinate, address: p.address, place: p)
    }
    @MainActor static func from(_ item: MKMapItem) -> PlaceTarget {
        let pm = item.placemark
        let street = [pm.subThoroughfare, pm.thoroughfare].compactMap { $0 }.joined(separator: " ")
        let isPOI = item.pointOfInterestCategory != nil
        let ours = PlacesStore.shared.match(name: item.name, near: pm.coordinate)
        // A street, a neighbourhood or a city part (no business, no house number) is an area.
        let area = !isPOI && ours == nil && pm.subThoroughfare == nil
        return PlaceTarget(name: ours?.name ?? item.name ?? street, coordinate: ours?.coordinate ?? pm.coordinate,
                           address: ours?.address ?? (street.isEmpty ? pm.locality : street), place: ours, mapItem: item, isArea: area)
    }
}

/// Named parts of town people search for that no map lists as a place.
enum Areas {
    static let all: [(name: String, words: [String], lat: Double, lng: Double)] = [
        ("Downtown (The District)", ["downtown", "district", "the district"], 38.9517, -92.3341),
        ("Mizzou campus", ["campus", "mizzou", "university", "mu"], 38.9404, -92.3277),
        ("North Village Arts District", ["north village", "arts district"], 38.9555, -92.3305),
        ("Broadway & 9th", ["broadway", "9th street", "ninth street"], 38.9516, -92.3280),
        ("Stephens College", ["stephens"], 38.9546, -92.3245),
        ("Columbia College", ["columbia college"], 38.9583, -92.3237),
        ("Forum / Nifong", ["forum", "nifong"], 38.9196, -92.3378),
        ("Columbia Mall / Stadium Blvd", ["mall", "columbia mall", "stadium"], 38.9606, -92.3769),
    ]
    static func match(_ q: String) -> [PlaceTarget] {
        let n = SmartSearch.norm(q)
        guard n.count >= 3 else { return [] }
        return all.filter { a in a.words.contains { $0.hasPrefix(n) || n.contains($0) } || SmartSearch.norm(a.name).contains(n) }
            .map { PlaceTarget(name: $0.name, coordinate: CLLocationCoordinate2D(latitude: $0.lat, longitude: $0.lng), isArea: true) }
    }
}

/// Search for a place on the Map tab: our ranked places, venues in the feed, areas of town, and anything
/// Apple Maps knows (addresses, businesses). Empty: the liveliest places right now.
struct PlaceSearchView: View {
    @EnvironmentObject var store: EventStore
    @ObservedObject private var placesStore = PlacesStore.shared
    @StateObject private var completer = AppleCompleter()
    @State private var query = ""
    @State private var searching = false
    @Environment(\.dismiss) private var dismiss
    let onPick: (PlaceTarget) -> Void

    private var ours: [Place] {
        let q = SmartSearch.norm(query)
        guard !q.isEmpty else { return Array(placesStore.places.filter { $0.popular == true }.prefix(20)) }
        let words = q.split(separator: " ").map(String.init)
        let squashed = q.replacingOccurrences(of: " ", with: "")
        return placesStore.places.filter { p in
            let hay = SmartSearch.norm("\(p.name) \(p.kind ?? "") \(p.group.label) \(p.address ?? "")")
            // "myhouse" / "myh" should find "My House Nightclub": compare without spaces too.
            if squashed.count >= 3, SmartSearch.norm(p.name).replacingOccurrences(of: " ", with: "").contains(squashed) { return true }
            return words.allSatisfy { w in hay.contains(w) || hay.split(separator: " ").contains { SmartSearch.wordSim(w, String($0)) > 0 } }
        }
        .sorted { a, b in
            func starts(_ p: Place) -> Bool {
                let n = SmartSearch.norm(p.name)
                return n.hasPrefix(q) || n.replacingOccurrences(of: " ", with: "").hasPrefix(squashed)
            }
            let pa = starts(a), pb = starts(b)
            if pa != pb { return pa }
            return (a.score ?? 0) > (b.score ?? 0)
        }
        .prefix(25).map { $0 }
    }

    /// Venues in the feed that aren't in the places list (campus buildings, churches, parks…).
    private var venues: [PlaceTarget] {
        let q = SmartSearch.norm(query)
        guard q.count >= 2 else { return [] }
        var seen = Set(ours.map { VenueInfoStore.key($0.name) }), out: [PlaceTarget] = []
        for e in store.events {
            guard let v = e.venue, let c = e.coordinate else { continue }
            let k = VenueInfoStore.key(v)
            let nv = SmartSearch.norm(v)
            guard nv.contains(q) || nv.replacingOccurrences(of: " ", with: "").contains(q.replacingOccurrences(of: " ", with: "")),
                  seen.insert(k).inserted else { continue }
            out.append(PlaceTarget(name: v, coordinate: c, address: e.address))
            if out.count >= 8 { break }
        }
        return out
    }

    var body: some View {
        NavigationStack {
            List {
                let areas = Areas.match(query)
                if !areas.isEmpty {
                    Section("Areas") { ForEach(areas) { a in row(a.name, "Events nearby", "map.fill", Theme.gold) { pick(a) } } }
                }
                if !ours.isEmpty {
                    Section(query.isEmpty ? "Liveliest places in Columbia" : "Places") {
                        ForEach(ours) { p in
                            let n = PlacesStore.events(at: p, in: store.events).count
                            row(p.name, [p.kind ?? p.group.label, n > 0 ? "\(n) event\(n == 1 ? "" : "s") coming up" : nil].compactMap { $0 }.joined(separator: " · "),
                                p.group.symbol, p.group.color, rank: p.popular == true ? p.rank : nil) { pick(.from(p)) }
                        }
                    }
                }
                let vs = venues
                if !vs.isEmpty {
                    Section("Event venues") { ForEach(vs) { v in row(v.name, v.address ?? "", "mappin.circle.fill", .blue) { pick(v) } } }
                }
                let ourKeys = Set(ours.map { VenueInfoStore.key($0.name).replacingOccurrences(of: " ", with: "") })
                let apple = completer.results.filter { !ourKeys.contains(VenueInfoStore.key($0.title).replacingOccurrences(of: " ", with: "")) }
                if !query.isEmpty && !apple.isEmpty {
                    Section("Apple Maps") {
                        ForEach(apple, id: \.self) { c in
                            row(c.title, c.subtitle, "apple.logo", .secondary) { Task { if let t = await completer.resolve(c) { pick(t) } } }
                        }
                    }
                }
                if query.isEmpty {
                    Section {
                        Text("Try a bar, a street, a park or “downtown”. Ranked by how lively each place is: events we've seen there, events coming up, its Instagram, and whether it's downtown.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
            .listStyle(.insetGrouped)
            .scrollDismissesKeyboard(.immediately)
            .searchable(text: $query, isPresented: $searching, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search a place, street or area")
            .onChange(of: query) { _, q in completer.update(q) }
            .navigationTitle("Find a place")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .topBarTrailing) { Button("Done") { dismiss() } } }
            .onAppear { DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { searching = true } }
            .task { await placesStore.refresh() }
        }
    }

    private func pick(_ t: PlaceTarget) {
        SoundPlayer.tap(); Analytics.tap("place-search")
        dismiss()
        onPick(t)
    }

    private func row(_ title: String, _ subtitle: String, _ symbol: String, _ color: Color, rank: Int? = nil, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 12) {
                Image(systemName: symbol).font(.system(size: 14, weight: .bold)).foregroundStyle(.white)
                    .frame(width: 32, height: 32).background(color, in: RoundedRectangle(cornerRadius: 9, style: .continuous))
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                    if !subtitle.isEmpty { Text(subtitle).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
                }
                Spacer(minLength: 4)
                if let rank { Label("#\(rank)", systemImage: "flame.fill").font(.caption2.weight(.heavy)).foregroundStyle(Theme.gold) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

/// Apple Maps autocomplete limited to Columbia.
@MainActor
final class AppleCompleter: NSObject, ObservableObject, MKLocalSearchCompleterDelegate {
    @Published var results: [MKLocalSearchCompletion] = []
    private let completer = MKLocalSearchCompleter()
    static let columbia = MKCoordinateRegion(center: CLLocationCoordinate2D(latitude: 38.9517, longitude: -92.3341),
                                             latitudinalMeters: 16_000, longitudinalMeters: 16_000)
    override init() {
        super.init()
        completer.delegate = self
        completer.region = Self.columbia
        completer.resultTypes = [.pointOfInterest, .address]
    }
    func update(_ q: String) {
        let t = q.trimmingCharacters(in: .whitespaces)
        if t.count < 2 { results = []; completer.cancel(); return }
        completer.queryFragment = t
    }
    nonisolated func completerDidUpdateResults(_ c: MKLocalSearchCompleter) {
        // The region only biases Apple's suggestions: keep the ones in Missouri (or with no address line).
        let r = Array(c.results.filter { m in
            let sub = m.subtitle
            return sub.isEmpty || sub.range(of: #"\bMO\b|Missouri"#, options: .regularExpression) != nil
        }.prefix(6))
        Task { @MainActor in self.results = r }
    }
    nonisolated func completer(_ c: MKLocalSearchCompleter, didFailWithError error: Error) {}

    func resolve(_ c: MKLocalSearchCompletion) async -> PlaceTarget? {
        let req = MKLocalSearch.Request(completion: c)
        req.region = Self.columbia
        guard let item = try? await MKLocalSearch(request: req).start().mapItems.first else { return nil }
        return PlaceTarget.from(item)
    }
}

/// One place: what's on there now and later, its photos, its usual cover, and how to get there.
struct PlaceSheet: View {
    @EnvironmentObject var store: EventStore
    @ObservedObject private var venueInfo = VenueInfoStore.shared
    let target: PlaceTarget
    @Environment(\.openURL) private var openURL
    @State private var appleCard = false

    private var info: VenueInfoRow? { target.isArea ? nil : venueInfo.info(for: target.place?.name ?? target.name) }

    var body: some View {
        let events = target.events(in: store.events)
        NavigationStack {
            ZStack {
                Theme.page
                EventCardList(events: events, emptyText: target.isArea ? "Nothing listed around here yet." : "No events listed here yet.",
                              header: AnyView(header(events)))
            }
            .navigationTitle(target.name)
            .navigationBarTitleDisplayMode(.inline)
        }
        .modifier(AppleCardModifier(item: target.mapItem, isPresented: $appleCard))
        .task { await venueInfo.refresh() }
    }

    private func header(_ events: [Event]) -> some View {
        let now = Date()
        let live = events.filter { $0.startDate <= now }.count
        return VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .top, spacing: 10) {
                VStack(alignment: .leading, spacing: 4) {
                    if let p = target.place {
                        HStack(spacing: 6) {
                            Text(p.kind ?? p.group.label).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                            if p.popular == true, let r = p.rank {
                                Label("#\(r) liveliest", systemImage: "flame.fill").font(.caption2.weight(.heavy)).foregroundStyle(Theme.ink)
                                    .padding(.horizontal, 7).padding(.vertical, 3).background(Theme.yellow, in: Capsule())
                            }
                        }
                    }
                    Text(live > 0 ? "\(live) happening now · \(events.count - live) coming up" : "\(events.count) event\(events.count == 1 ? "" : "s") coming up")
                        .font(.subheadline.weight(.bold))
                    if let a = target.address { Text(a).font(.caption).foregroundStyle(.secondary).lineLimit(2) }
                    if let usual = info?.price?.usualText {
                        Label("\(usual), going by past events", systemImage: "tag.fill").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    }
                    if let b = target.place?.blurb, !b.isEmpty { Text(b).font(.caption).lineLimit(3) }
                }
                Spacer(minLength: 0)
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    pill("Directions", "arrow.triangle.turn.up.right.diamond.fill", primary: true) {
                        Analytics.tap("directions")
                        var c = URLComponents(string: "https://maps.apple.com/")!
                        c.queryItems = [URLQueryItem(name: "daddr", value: "\(target.coordinate.latitude),\(target.coordinate.longitude)"),
                                        URLQueryItem(name: "q", value: target.name)]
                        if let u = c.url { openURL(u) }
                    }
                    if #available(iOS 18.0, *), target.mapItem != nil {
                        pill("Photos & hours", "photo.on.rectangle") { Analytics.tap("apple-place-card"); appleCard = true }
                    }
                    if let w = target.place?.website ?? target.mapItem?.url?.absoluteString, let u = URL(string: w) {
                        pill("Website", "safari") { openURL(u) }
                    }
                    if let ph = target.place?.phone ?? target.mapItem?.phoneNumber,
                       let u = URL(string: "tel://" + ph.filter { $0.isNumber || $0 == "+" }) {
                        pill("Call", "phone.fill") { openURL(u) }
                    }
                    if let h = target.place?.instagram ?? info?.instagram, let u = URL(string: "https://www.instagram.com/\(h)/") {
                        pill("Instagram", "camera") { openURL(u) }
                    }
                }
            }
            if let info, !info.allPhotos.isEmpty {
                VenueGallery(title: "Photos from \(info.name)", photos: info.allPhotos, instagram: info.instagram)
            }
        }
        .padding(.top, 6)
    }

    private func pill(_ title: String, _ symbol: String, primary: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Label(title, systemImage: symbol).font(.caption.weight(.bold))
                .padding(.horizontal, 12).padding(.vertical, 8)
                .foregroundStyle(primary ? Theme.ink : .primary)
                .modifier(PillBackground(primary: primary))
        }
        .buttonStyle(.plain)
    }
}

private struct PillBackground: ViewModifier {
    let primary: Bool
    func body(content: Content) -> some View {
        if primary { content.background(Theme.yellow, in: Capsule()) } else { content.glass(Capsule(), interactive: true) }
    }
}

/// Apple's own place card (photos, hours, ratings from Apple's partners) on iOS 18+.
private struct AppleCardModifier: ViewModifier {
    let item: MKMapItem?
    @Binding var isPresented: Bool
    func body(content: Content) -> some View {
        if #available(iOS 18.0, *), let item {
            content.mapItemDetailSheet(isPresented: $isPresented, item: item)
        } else {
            content
        }
    }
}
