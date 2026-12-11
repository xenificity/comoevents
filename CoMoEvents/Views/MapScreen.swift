import SwiftUI
import MapKit

struct MapScreen: View {
    @EnvironmentObject var store: EventStore
    @EnvironmentObject var location: LocationManager
    @EnvironmentObject var friends: FriendsStore
    @EnvironmentObject var usage: UsageCounter
    @EnvironmentObject var router: Router

    @State private var window: TimeWindow = .today
    @State private var position: MapCameraPosition = .region(
        MKCoordinateRegion(center: CLLocationCoordinate2D(latitude: 38.9480, longitude: -92.3300),
                           latitudinalMeters: 5000, longitudinalMeters: 5000))
    @State private var selected: Hotspot?
    @State private var detail: Event?
    @State private var showList = false
    @State private var cameraDistance: Double = 9000
    @State private var categories: Set<Category> = []
    // Place search, voice and the places layer
    @State private var placeTarget: PlaceTarget?
    @State private var pendingPlace: PlaceTarget?
    @State private var showSearch = false
    @State private var showVoice = false
    @State private var voice: VoiceMatch?
    @State private var note: String?
    @State private var giftPick: Event?
    @AppStorage("map.places") private var showPlaces = true
    @AppStorage(FestiveSetting.key) private var festiveMode = "auto"
    @AppStorage("appearance") private var appearance = ""

    // Filtering ~1,000 events and clustering them is too much to redo on every redraw (every location
    // fix, pin tap or friend refresh redraws this screen), so the results are cached and rebuilt only
    // when an input changes. See `recompute()`.
    @State private var visible: [Event] = []
    @State private var hotspots: [Hotspot] = []
    @State private var heatRings: [HeatRing] = []
    @State private var nextUp: [Event] = []
    @Namespace private var mapScope

    /// Cluster cell grows as the camera pulls back, so pins never pile up.
    private var cellDegrees: Double { max(0.0015, 0.0015 * cameraDistance / 1800) }
    /// Close enough to the ground that each venue gets its own named pin.
    private var zoomedIn: Bool { cameraDistance <= 6000 }
    /// Everything the cached lists depend on, in one value so a single onChange covers it.
    private var inputs: String {
        "\(voice?.id.uuidString ?? "")|\(window.rawValue)|\(categories.map(\.rawValue).sorted().joined())|\(store.audience?.rawValue ?? "")|\(store.freeFoodOnly)|\(store.dogsOnly)|\(store.events.count)|\(store.generatedAt?.timeIntervalSince1970 ?? 0)|\(String(format: "%.5f", cellDegrees))"
    }

    private func recompute() {
        let list = voice?.events ?? store.events(in: window, categories: categories, audience: store.audience)
        visible = list
        hotspots = Hotspot.buildWithStars(from: list, cellDegrees: cellDegrees, byVenue: zoomedIn)
        heatRings = HeatRing.build(hotspots)
        let now = Date()
        func live(_ e: Event) -> Bool { e.startDate <= now && e.effectiveEnd >= now }
        nextUp = Array(list.sorted { a, b in
            let la = live(a), lb = live(b)
            if la != lb { return la }
            return a.startDate < b.startDate
        }.prefix(12))
    }

    var body: some View {
        NavigationStack {
            ZStack(alignment: .top) {
                mapView
                    // MapKit's own spot for these is the top-right corner, under the moon button: draw them ourselves instead.
                    .mapControls { }
                    .ignoresSafeArea(edges: .bottom)

                if let f = festival {
                    FestiveOverlay(festival: f) { festiveSurprise(f) }
                        .transition(.opacity)
                }

                VStack(spacing: 8) {
                    MapCompass(scope: mapScope)
                    MapUserLocationButton(scope: mapScope)
                }
                .buttonBorderShape(.circle)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomTrailing)
                .padding(.trailing, 16).padding(.bottom, 8)

                // Floating top controls
                VStack(spacing: 8) {
                    HStack(spacing: 8) {
                        Button { SoundPlayer.tap(); showSearch = true } label: {
                            HStack(spacing: 8) {
                                Image(systemName: "magnifyingglass").font(.system(size: 15, weight: .semibold))
                                Text("Search a place or area").font(.subheadline).foregroundStyle(.secondary).lineLimit(1)
                                Spacer(minLength: 0)
                            }
                            .padding(.horizontal, 14).frame(height: 40)
                            .contentShape(Capsule())
                        }
                        .buttonStyle(.plain)
                        .glass(Capsule(), interactive: true)
                        .accessibilityLabel("Search a place")
                        Button { SoundPlayer.tap(); showVoice = true } label: {
                            Image(systemName: "mic.fill").font(.system(size: 16, weight: .bold)).foregroundStyle(Theme.ink)
                                .frame(width: 40, height: 40).background(Theme.yellow, in: Circle())
                                .shadow(color: Theme.gold.opacity(0.4), radius: 5, y: 2)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Search by voice")
                        AppearanceButton()
                    }
                    AudienceBar()
                    HStack(spacing: 4) {
                        ForEach(TimeWindow.allCases) { w in
                            let on = window == w
                            Button {
                                SoundPlayer.tap(); withAnimation(.snappy(duration: 0.3)) { window = w }
                            } label: {
                                Text(w.rawValue)
                                    .font(.footnote.weight(.bold))
                                    .padding(.horizontal, 11).padding(.vertical, 8)
                                    .foregroundStyle(on ? Theme.ink : .primary)
                                    .background(on ? Theme.yellow : .clear, in: Capsule())
                                    .contentShape(Capsule())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    .padding(4)
                    .glass(Capsule())
                    .sensoryFeedback(.selection, trigger: window)

                    if let v = voice {
                        HStack(spacing: 8) {
                            Image(systemName: v.fromVoice ? "mic.fill" : "sparkles").foregroundStyle(Theme.gold)
                            Text(v.label).fontWeight(.semibold).lineLimit(1)
                            Text("\(v.events.count)").font(.caption.weight(.heavy)).padding(.horizontal, 6).padding(.vertical, 1)
                                .background(Theme.yellow, in: Capsule()).foregroundStyle(Theme.ink)
                            Button { clearVoice() } label: {
                                Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel("Show all events again")
                        }
                        .font(.caption)
                        .padding(.horizontal, 12).padding(.vertical, 6)
                        .glass(Capsule(), tint: Theme.yellow.opacity(0.35))
                        .transition(.scale.combined(with: .opacity))
                    } else {
                        HStack(spacing: 6) {
                            Image(systemName: "mappin.and.ellipse").foregroundStyle(Theme.gold)
                            Text("\(visible.count) events").fontWeight(.semibold)
                            if !store.updatedText.isEmpty { Text("· \(store.updatedText)").foregroundStyle(.secondary) }
                            if usage.total > 0 { Text("· \(usage.total.formatted()) using").foregroundStyle(.secondary) }
                        }
                        .font(.caption)
                        .padding(.horizontal, 12).padding(.vertical, 6)
                        .glass(Capsule())
                    }
                    if let n = note {
                        Text(n).font(.caption.weight(.semibold)).multilineTextAlignment(.center)
                            .padding(.horizontal, 12).padding(.vertical, 6)
                            .glass(Capsule(), tint: Color.orange.opacity(0.3))
                            .onTapGesture { note = nil }
                            .transition(.opacity)
                    }
                    if let f = festival, voice == nil {
                        FestiveGreeting(festival: f) { showFestive(f) }
                    }

                    GameDayBanner()

                    CategoryLegend(selected: $categories, showPlaces: $showPlaces)
                        .padding(.horizontal, -12)
                }
                .padding(.horizontal, 12)
                .padding(.top, 4)
            }
            .mapScope(mapScope)
            .safeAreaInset(edge: .bottom, spacing: 0) {
                VStack(spacing: 0) {
                if let g = giftPick, let f = festival {
                    Button { detail = g; giftPick = nil } label: {
                        HStack(spacing: 10) {
                            Text(f == .christmas ? "🎁" : f.emoji).font(.system(size: 30))
                            VStack(alignment: .leading, spacing: 2) {
                                Text(f == .christmas ? "Santa's pick for you" : "\(f.name) pick for you").font(.caption.weight(.heavy)).foregroundStyle(f.tint)
                                Text(g.title).font(.subheadline.weight(.semibold)).lineLimit(1)
                                Text(g.whenText).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                            }
                            Spacer(minLength: 4)
                            Image(systemName: "chevron.right").font(.caption.weight(.bold)).foregroundStyle(.secondary)
                        }
                        .padding(12)
                        .glass(RoundedRectangle(cornerRadius: 18, style: .continuous), tint: f.tint.opacity(0.18), interactive: true)
                    }
                    .buttonStyle(.plain)
                    .padding(.horizontal, 16).padding(.bottom, 4)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
                }
                if !nextUp.isEmpty {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(voice != nil ? "Results" : window == .now ? "Happening now" : "Next up")
                                .font(.footnote.weight(.bold))
                                .padding(.horizontal, 10).padding(.vertical, 5)
                                .glass(Capsule(), tint: Theme.yellow)
                            Spacer()
                            Button { showList = true } label: {
                                Label("All \(visible.count)", systemImage: "list.bullet")
                                    .font(.footnote.weight(.semibold))
                                    .padding(.horizontal, 10).padding(.vertical, 5)
                                    .glass(Capsule(), interactive: true)
                            }
                            .buttonStyle(.plain)
                        }
                        .padding(.horizontal, 16)
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 10) {
                                ForEach(nextUp) { e in
                                    Button {
                                        focus(on: e)
                                    } label: { MiniCard(event: e) }
                                    .buttonStyle(CardPressStyle())
                                }
                            }
                            .padding(.horizontal, 16)
                        }
                    }
                    .padding(.vertical, 8)
                }
                }
            }
            .navigationTitle("CoMo Events")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar(.hidden, for: .navigationBar)
            .environment(\.solidGlass, true)   // pins must not show through the floating controls
            .sheet(item: $selected) { h in
                HotspotSheet(hotspot: h)
                    .presentationDetents([.fraction(0.42), .large])
                    .presentationBackgroundInteraction(.enabled(upThrough: .fraction(0.42)))
            }
            .sheet(item: $detail) { e in
                NavigationStack { EventDetailView(event: e) }
                    .presentationDetents([.large])
            }
            .sheet(item: $placeTarget) { t in
                PlaceSheet(target: t)
                    .presentationDetents([.fraction(0.5), .large])
                    .presentationBackgroundInteraction(.enabled(upThrough: .fraction(0.5)))
            }
            .sheet(isPresented: $showSearch, onDismiss: showPendingPlace) {
                PlaceSearchView { t in focusPlace(t, afterSheet: true) }
            }
            .sheet(isPresented: $showVoice, onDismiss: showPendingPlace) {
                VoiceSheet(hints: voiceHints) { text in Task { await run(text, fromVoice: true) } }
                    .presentationDetents([.fraction(0.62)])
            }
            .sheet(isPresented: $showList) {
                NavigationStack {
                    ZStack {
                        Theme.page
                        EventCardList(events: visible, emptyText: "Nothing in this window.")
                    }
                    .navigationTitle(voice.map { "\($0.label) · \(visible.count)" } ?? "\(window.rawValue) · \(visible.count)")
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { ToolbarItem(placement: .topBarTrailing) { Button("Done") { showList = false } } }
                }
            }
            .onAppear {
                location.request()
                if store.events(in: .today).count < 3 { window = .week }
                recompute()
            }
            .onChange(of: inputs) { _, _ in recompute() }
            .animation(.snappy, value: voice?.id)
            .animation(.snappy, value: giftPick?.id)
            .animation(.snappy, value: note)
            .task { await PlacesStore.shared.refresh(); await VenueInfoStore.shared.refresh() }
        }
    }

    // MARK: map

    private var festival: Festival? { _ = festiveMode; return Festival.current }

    /// Apple's own points of interest (bars, restaurants, cafes, theaters, parks…) so every place in town is on
    /// the map, even ones with no events. Tapping one (iOS 18+) opens its place sheet with what's on there.
    private var mapStyle: MapStyle {
        .standard(elevation: .realistic, pointsOfInterest: showPlaces
                  ? .including([.nightlife, .restaurant, .cafe, .brewery, .winery, .bakery, .theater, .movieTheater, .museum,
                                .stadium, .park, .amusementPark, .university, .library, .beach, .campground, .nationalPark, .zoo, .fitnessCenter])
                  : .excludingAll)
    }

    @MapContentBuilder private var mapContent: some MapContent {
        UserAnnotation()
        // Heat: soft, edgeless yellow-to-amber rings under busy spots; overlaps deepen the colour.
        ForEach(heatRings) { r in
            MapCircle(center: r.center, radius: r.radius)
                .foregroundStyle(r.color)
        }
        ForEach(hotspots) { h in
            Annotation(h.title, coordinate: h.coordinate, anchor: .center) {
                HotspotPin(hotspot: h, highlighted: selected == h, showName: h.placeName != nil && (zoomedIn || h.count >= 5),
                           friendsAt: friends.friends.isEmpty ? ([], []) : friends.friends(atAny: Set(h.events.map(\.id))))
                    .onTapGesture {
                        SoundPlayer.tap(); withAnimation(.snappy) { selected = h }
                    }
            }
            .annotationTitles(.hidden)
        }
    }

    @ViewBuilder private var mapView: some View {
        if #available(iOS 18.0, *) {
            SelectableMap(position: $position, scope: mapScope, style: mapStyle, onFeature: openFeature) { mapContent }
                .onMapCameraChange(frequency: .onEnd) { ctx in
                    withAnimation(.snappy(duration: 0.35)) { cameraDistance = ctx.camera.distance }
                }
        } else {
            Map(position: $position, scope: mapScope) { mapContent }
                .mapStyle(mapStyle)
                .onMapCameraChange(frequency: .onEnd) { ctx in
                    withAnimation(.snappy(duration: 0.35)) { cameraDistance = ctx.camera.distance }
                }
        }
    }

    @available(iOS 18.0, *)
    private func openFeature(_ f: MapFeature) {
        SoundPlayer.tap(); Analytics.tap("map-poi")
        Task {
            if let item = try? await MKMapItemRequest(feature: f).mapItem {
                placeTarget = PlaceTarget.from(item)
            } else {
                placeTarget = PlaceTarget(name: f.title ?? "Place", coordinate: f.coordinate)
            }
        }
    }

    /// Fly to a place from search or voice, then open its sheet once the search sheet is gone.
    private func focusPlace(_ t: PlaceTarget, afterSheet: Bool = false) {
        withAnimation(.easeInOut(duration: 0.8)) {
            position = .camera(MapCamera(centerCoordinate: t.coordinate, distance: t.isArea ? 2600 : 900, heading: 0, pitch: 45))
        }
        // A sheet can't open while the search or voice sheet is still closing: wait for its onDismiss.
        // Shown by the closing sheet's onDismiss, or by this timer if that already ran (whichever comes first).
        pendingPlace = t
        Task {
            try? await Task.sleep(nanoseconds: afterSheet ? 1_200_000_000 : 450_000_000)
            showPendingPlace()
        }
    }

    private func showPendingPlace() {
        guard let t = pendingPlace, !showSearch, !showVoice else { return }
        pendingPlace = nil
        placeTarget = t
    }

    // MARK: voice

    private var voiceHints: [String] {
        var names = PlacesStore.shared.places.prefix(80).map(\.name)
        names += ["near me", "right now", "tonight", "this weekend", "free food", "live music", "parties", "trivia", "karaoke", "downtown", "campus"]
        return names
    }

    private func clearVoice() {
        SoundPlayer.tap()
        withAnimation(.snappy) { voice = nil; note = nil }
    }

    /// Carry out a spoken or typed request (VoiceCommand) on the map.
    func run(_ text: String, fromVoice: Bool) async {
        // Names the parser should recognise as places: our places plus venues in the feed (short or generic names left out).
        var names = Set(PlacesStore.shared.places.map { VenueInfoStore.key($0.name) })
        for e in store.events { if let v = e.venue, e.coordinate != nil { names.insert(VenueInfoStore.key(v)) } }
        let generic: Set<String> = ["online", "tbd", "columbia", "downtown", "campus", "home", "park", "church", "library"]
        let c = VoiceCommand.parse(text, places: names.filter { $0.count >= 5 && !generic.contains($0) && $0.split(separator: " ").count <= 5 })
        Analytics.tap(fromVoice ? "voice" : "voice-typed")
        note = nil
        if let dark = c.darkMode { appearance = dark ? "dark" : "light"; return }
        if c.clear { categories = []; store.freeFoodOnly = false; store.dogsOnly = false; store.audience = nil; voice = nil; return }
        if let n = c.nav {
            switch n {
            case .map: router.tab = .map
            case .upcoming: router.tab = .upcoming
            case .places: router.tab = .places
            case .saved: router.tab = .saved
            case .profile: router.tab = .profile
            }
            return
        }
        if c.isEmpty { note = "Didn't catch that. Try “parties near me” or “what's at Dive Bar tonight”."; return }

        var target: PlaceTarget? = nil
        if let p = c.place { target = await resolvePlace(p) }
        let onlyPlace = c.categories.isEmpty && c.query.isEmpty && !c.freeFood && !c.dogs && !c.freeOnly && !c.nearMe
            && c.window == nil && !c.live && c.day == nil && c.audience == nil
        if let t = target, onlyPlace { focusPlace(t, afterSheet: fromVoice); return }
        if let p = c.place, target == nil {
            // Not a place after all ("salsa", "anime"): search for it instead.
            var c2 = c; c2.place = nil; c2.query = (c.query + " " + p).trimmingCharacters(in: .whitespaces)
            return await show(c2, target: nil, text: text, fromVoice: fromVoice)
        }
        await show(c, target: target, text: text, fromVoice: fromVoice)
    }

    private func show(_ c: VoiceCommand, target: PlaceTarget?, text: String, fromVoice: Bool) async {
        let now = Date()
        func matches(_ c: VoiceCommand) -> [Event] {
            var list = store.events.filter { $0.effectiveEnd >= now }
            if c.live { list = list.filter { $0.startDate <= now } }
            else if c.day == .tomorrow { list = list.filter { Calendar.current.isDateInTomorrow($0.startDate) } }
            else { list = list.filter { (c.window ?? .week).contains($0, now: now) } }
            if !c.categories.isEmpty { list = list.filter { $0.belongs(to: c.categories) } }
            if c.freeFood { list = list.filter(\.isFreeFood) }
            if c.dogs { list = list.filter(\.isDogEvent) }
            if c.freeOnly { list = list.filter { $0.isFree || ($0.price ?? "").lowercased() == "free" } }
            if let a = c.audience { list = list.filter { $0.suits(a) } }
            if c.nearMe {
                let me = location.location ?? CLLocation(latitude: 38.9517, longitude: -92.3341)
                list = list.filter { e in e.coordinate.map { CLLocation(latitude: $0.latitude, longitude: $0.longitude).distance(from: me) <= c.radius } ?? false }
            }
            if let t = target { list = t.events(in: list, now: now) }
            if !c.query.isEmpty {
                list = SmartSearch.shared.search(c.query, in: list, now: now).hits.map(\.event)
            } else {
                list = SmartSearch.shared.rankWithinDays(list)
            }
            return list
        }
        var used = c
        var list = matches(c)
        var extra: String? = nil
        if c.nearMe && location.location == nil { extra = "Location is off, so this is near downtown." }
        // Nothing live right now: the rest of today instead, and say so.
        if list.isEmpty && c.live {
            used.live = false; used.window = .today
            list = matches(used)
            if !list.isEmpty { extra = "Nothing on right this minute. Here's the rest of today." }
        }
        // Still nothing near you: widen to all of Columbia.
        if list.isEmpty && c.nearMe {
            used.nearMe = false
            list = matches(used)
            if !list.isEmpty { extra = "Nothing close by. Here's all of Columbia." }
        }
        var label = used.label
        if let t = target { label = label.replacingOccurrences(of: "at " + (c.place ?? "").capitalized, with: "at " + t.name) }
        if list.isEmpty {
            note = "No events found for “\(text)”. Try another time or place."
            return
        }
        note = extra
        voice = VoiceMatch(label: label, events: list, fromVoice: fromVoice)
        // Frame the results: the place, the person, or all result pins.
        let coords = list.compactMap(\.coordinate)
        if let t = target {
            withAnimation(.easeInOut(duration: 0.8)) { position = .camera(MapCamera(centerCoordinate: t.coordinate, distance: t.isArea ? 2800 : 1200, heading: 0, pitch: 45)) }
        } else if used.nearMe, let me = location.location {
            withAnimation(.easeInOut(duration: 0.8)) { position = .region(MKCoordinateRegion(center: me.coordinate, latitudinalMeters: used.radius * 2.4, longitudinalMeters: used.radius * 2.4)) }
        } else if !coords.isEmpty {
            let lats = coords.map(\.latitude), lngs = coords.map(\.longitude)
            let center = CLLocationCoordinate2D(latitude: (lats.min()! + lats.max()!) / 2, longitude: (lngs.min()! + lngs.max()!) / 2)
            let span = MKCoordinateSpan(latitudeDelta: max(0.012, (lats.max()! - lats.min()!) * 1.5), longitudeDelta: max(0.012, (lngs.max()! - lngs.min()!) * 1.5))
            withAnimation(.easeInOut(duration: 0.8)) { position = .region(MKCoordinateRegion(center: center, span: span)) }
        }
        if coords.isEmpty { showList = true }
    }

    /// A spoken place name → one of our places, an area, a venue in the feed, or Apple Maps.
    private func resolvePlace(_ p: String) async -> PlaceTarget? {
        if let a = Areas.match(p).first { return a }
        if let pl = PlacesStore.shared.match(name: p, near: nil) { return .from(pl) }
        let k = VenueInfoStore.key(p).replacingOccurrences(of: " ", with: "")
        if k.count >= 4, let e = store.events.first(where: { e in
            let v = VenueInfoStore.key(e.venue).replacingOccurrences(of: " ", with: "")
            return e.coordinate != nil && (v == k || (k.count > 5 && v.contains(k)))
        }), let c = e.coordinate {
            return PlaceTarget(name: e.venue ?? p, coordinate: c, address: e.address)
        }
        // Fuzzy: one typo in a place name ("dive bars", "blue notes")
        if let pl = PlacesStore.shared.places.first(where: { SmartSearch.wordSim(k, VenueInfoStore.key($0.name).replacingOccurrences(of: " ", with: "")) > 0 }) {
            return .from(pl)
        }
        if let m = await VenueLookup.find(p), let c = m.coordinate, !m.fromTable {
            return PlaceTarget(name: m.name, coordinate: c, address: m.address)
        }
        return nil
    }

    // MARK: festive

    private func festiveEvents(_ f: Festival) -> [Event] {
        let now = Date()
        let soon = store.events.filter { $0.effectiveEnd >= now && $0.startDate < now.addingTimeInterval(21 * 86_400) }
        var hits = SmartSearch.shared.search(f.query, in: soon, now: now).hits.map(\.event)
        if hits.isEmpty { hits = soon.filter { $0.badge != nil } }
        return hits
    }

    private func showFestive(_ f: Festival) {
        SoundPlayer.tap(); Analytics.tap("festive-" + f.rawValue)
        let list = festiveEvents(f)
        if list.isEmpty { note = "\(f.greeting) No \(f.name) events listed yet."; return }
        voice = VoiceMatch(label: "\(f.emoji) \(f.name) events", events: list, fromVoice: false)
    }

    /// Santa (or the turkey, the lanterns…) was tapped: after the burst, a festive pick slides up.
    private func festiveSurprise(_ f: Festival) {
        Analytics.tap("festive-flyer")
        let picks = festiveEvents(f).prefix(8)
        let pool = picks.isEmpty ? Array(nextUp.prefix(6)) : Array(picks)
        guard let pick = pool.randomElement() else { return }
        Task {
            try? await Task.sleep(nanoseconds: 700_000_000)
            giftPick = pick
            try? await Task.sleep(nanoseconds: 7_000_000_000)
            if giftPick?.id == pick.id { giftPick = nil }
        }
    }

    private func focus(on e: Event) {
        if let c = e.coordinate {
            withAnimation(.easeInOut(duration: 0.6)) {
                position = .camera(MapCamera(centerCoordinate: c, distance: 1400, heading: 0, pitch: 45))
            }
            selected = hotspots.first { $0.events.contains(e) }
        } else {
            detail = e
        }
    }
}

/// One translucent disc of the busy-area heat layer.
struct HeatRing: Identifiable {
    let id: String
    let center: CLLocationCoordinate2D
    let radius: CLLocationDistance
    let color: Color

    /// Four stacked discs per hotspot with two or more events: wide and faint yellow outside,
    /// small and warmer amber in the middle, so the eye reads a gradient with no edge.
    static func build(_ hotspots: [Hotspot]) -> [HeatRing] {
        let amber = Color(red: 1.0, green: 0.62, blue: 0.0)
        let steps: [(Double, Color)] = [(1.0, Theme.yellow.opacity(0.10)), (0.74, Theme.yellow.opacity(0.12)),
                                        (0.5, Theme.gold.opacity(0.13)), (0.3, amber.opacity(0.15))]
        return hotspots.filter { $0.count >= 2 }.prefix(80).flatMap { h -> [HeatRing] in
            let base = min(200 + Double(h.count) * 26, 620)
            return steps.enumerated().map { i, s in
                HeatRing(id: "\(h.id)#\(i)", center: h.coordinate, radius: base * s.0, color: s.1)
            }
        }
    }
}

struct HotspotPin: View {
    let hotspot: Hotspot
    let highlighted: Bool
    var showName = false
    var friendsAt: (here: [FriendsStore.Friend], going: [FriendsStore.Friend]) = ([], [])
    @State private var appeared = false
    private var size: CGFloat { hotspot.badge != nil ? min(32 + CGFloat(hotspot.count) * 0.6, 40) : min(24 + CGFloat(hotspot.count) * 0.6, 32) }

    var body: some View {
        ZStack(alignment: .topTrailing) {
            // Small, quiet disc with the category symbol; the heat layer underneath shows how busy an area is.
            ZStack {
                if let badge = hotspot.badge {
                    // Seasonal star (🎃): warm disc with a glow so these stand out as the season's top picks.
                    Circle()
                        .fill(RadialGradient(colors: [Color(red: 1, green: 0.97, blue: 0.88), Color(red: 1, green: 0.77, blue: 0.42)],
                                             center: UnitPoint(x: 0.35, y: 0.3), startRadius: 0, endRadius: size * 0.7))
                        .overlay(Circle().stroke(highlighted ? Theme.yellow : Color(red: 1, green: 0.54, blue: 0), lineWidth: highlighted ? 3 : 2))
                        .shadow(color: Color.orange.opacity(0.45), radius: 6)
                    Text(badge).font(.system(size: size * 0.58))
                } else {
                    Circle()
                        .fill(hotspot.dominant.color.opacity(0.92))
                        .overlay(Circle().stroke(highlighted ? Theme.yellow : .white, lineWidth: highlighted ? 3 : 1.5))
                        .shadow(color: .black.opacity(0.18), radius: 2, y: 1)
                    Image(systemName: hotspot.dominant.symbol)
                        .font(.system(size: size * 0.5, weight: .semibold))
                        .foregroundStyle(.white)
                }
            }
            .frame(width: size, height: size)
            .overlay(alignment: .bottom) {
                // The place's name under its pin, so people can find a venue at a glance.
                if showName, let name = hotspot.placeName {
                    Text(name)
                        .font(.system(size: 10, weight: .semibold))
                        .lineLimit(1)
                        .frame(maxWidth: 120)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Color(.systemBackground).opacity(0.92), in: Capsule())
                        .overlay(Capsule().stroke(Color.primary.opacity(0.08), lineWidth: 0.5))
                        .shadow(color: .black.opacity(0.15), radius: 2, y: 1)
                        .fixedSize()
                        .offset(y: (friendsAt.here.isEmpty && friendsAt.going.isEmpty) ? 17 : 30)
                        .allowsHitTesting(false)
                }
            }
            // Friends at this spot: green = here now, yellow = going/saved
            let fr = friendsAt.here + friendsAt.going
            if !fr.isEmpty {
                HStack(spacing: -6) {
                    ForEach(Array(fr.prefix(3).enumerated()), id: \.offset) { i, f in
                        Text(f.initials.isEmpty ? "?" : String(f.initials.prefix(1)))
                            .font(.system(size: 8, weight: .heavy, design: .rounded))
                            .foregroundStyle(i < friendsAt.here.count ? .white : Theme.ink)
                            .frame(width: 15, height: 15)
                            .background(i < friendsAt.here.count ? Color.green : Theme.yellow, in: Circle())
                            .overlay(Circle().stroke(.white, lineWidth: 1.5))
                    }
                    if fr.count > 3 { Text("+\(fr.count - 3)").font(.system(size: 9, weight: .heavy)).foregroundStyle(.white).padding(.leading, 8) }
                }
                .offset(x: 6, y: size - 6)
            }
            // Count badge
            if hotspot.count > 1 {
                Text(hotspot.count > 99 ? "99+" : "\(hotspot.count)")
                    .font(.system(size: 9, weight: .heavy, design: .rounded))
                    .foregroundStyle(Theme.ink)
                    .padding(.horizontal, 4).padding(.vertical, 1)
                    .background(Theme.yellow, in: Capsule())
                    .overlay(Capsule().stroke(.white, lineWidth: 1))
                    .offset(x: 6, y: -4)
            }
        }
        .scaleEffect(highlighted ? 1.25 : (appeared ? 1 : 0.4))
        .opacity(appeared ? 1 : 0)
        .animation(.spring(duration: 0.3), value: highlighted)
        .onAppear { withAnimation(.bouncy(duration: 0.5)) { appeared = true } }
    }
}

/// "Free food" toggle: events that mention free pizza, snacks or a meal.
struct FreeFoodChip: View {
    @EnvironmentObject var store: EventStore
    var compact = false
    var body: some View {
        let on = store.freeFoodOnly
        Button {
            SoundPlayer.tap()
            withAnimation(.snappy(duration: 0.25)) { store.freeFoodOnly.toggle() }
            if store.freeFoodOnly { Analytics.tap("free-food") }
        } label: {
            HStack(spacing: 5) {
                Image(systemName: "fork.knife").font(.system(size: compact ? 11 : 12, weight: .bold)).foregroundStyle(.white)
                    .frame(width: 22, height: 22).background(Category.food.color, in: Circle())
                Text("Free food").font(compact ? .caption2.weight(.bold) : .caption.weight(.bold))
            }
            .padding(.leading, 4).padding(.trailing, 10).padding(.vertical, compact ? 4 : 6)
            .foregroundStyle(on ? Theme.ink : .primary)
            .glass(Capsule(), tint: on ? Theme.yellow : nil, interactive: true)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Free food only")
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// "Dogs" toggle: adoptions, pet photos, yappy hours and dog-friendly nights.
struct DogsChip: View {
    @EnvironmentObject var store: EventStore
    var compact = false
    var body: some View {
        let on = store.dogsOnly
        Button {
            SoundPlayer.tap()
            withAnimation(.snappy(duration: 0.25)) { store.dogsOnly.toggle() }
            if store.dogsOnly { Analytics.tap("dogs") }
        } label: {
            HStack(spacing: 5) {
                Image(systemName: "pawprint.fill").font(.system(size: compact ? 11 : 12, weight: .bold)).foregroundStyle(.white)
                    .frame(width: 22, height: 22).background(Color(red: 0.69, green: 0.48, blue: 0.31), in: Circle())
                Text("Dogs").font(compact ? .caption2.weight(.bold) : .caption.weight(.bold))
            }
            .padding(.leading, 4).padding(.trailing, 10).padding(.vertical, compact ? 4 : 6)
            .foregroundStyle(on ? Theme.ink : .primary)
            .glass(Capsule(), tint: on ? Theme.yellow : nil, interactive: true)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Dog events only")
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// Small legend so the symbols explain themselves.
struct CategoryLegend: View {
    @Binding var selected: Set<Category>
    var showPlaces: Binding<Bool>? = nil
    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                if let showPlaces {
                    let on = showPlaces.wrappedValue
                    Button {
                        SoundPlayer.tap(); withAnimation(.snappy(duration: 0.25)) { showPlaces.wrappedValue.toggle() }
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "storefront.fill").font(.system(size: 11, weight: .bold)).foregroundStyle(.white)
                                .frame(width: 22, height: 22).background(Color.gray, in: Circle())
                            Text("All places").font(.caption2.weight(.bold))
                        }
                        .padding(.leading, 4).padding(.trailing, 10).padding(.vertical, 4)
                        .foregroundStyle(on ? Theme.ink : .primary)
                        .glass(Capsule(), tint: on ? Theme.yellow : nil, interactive: true)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Show all places on the map")
                    .accessibilityAddTraits(on ? .isSelected : [])
                }
                FreeFoodChip(compact: true)
                DogsChip(compact: true)
                ForEach(Category.allCases) { c in
                    let on = selected.contains(c)
                    Button {
                        SoundPlayer.tap(); withAnimation(.snappy(duration: 0.25)) { if on { selected.remove(c) } else { selected.insert(c) } }
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: c.symbol)
                                .font(.system(size: 11, weight: .bold))
                                .foregroundStyle(.white)
                                .frame(width: 22, height: 22)
                                .background(c.color, in: Circle())
                            Text(c.label).font(.caption2.weight(.bold))
                        }
                        .padding(.leading, 4).padding(.trailing, 10).padding(.vertical, 4)
                        .foregroundStyle(.primary)
                        .glass(Capsule(), tint: on ? c.color.opacity(0.6) : nil, interactive: true)
                        .opacity(selected.isEmpty || on ? 1 : 0.55)
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, 12)
        }
    }
}

struct HotspotSheet: View {
    let hotspot: Hotspot
    @Environment(\.openURL) private var openURL
    @ObservedObject private var venueInfo = VenueInfoStore.shared

    /// Photos and usual prices for a single named place (none for mixed clusters).
    private var info: VenueInfoRow? { hotspot.placeName.flatMap { venueInfo.info(for: $0) } }

    /// Address of the place (the first event that has one).
    private var address: String? { hotspot.events.compactMap { $0.address }.first { !$0.isEmpty } }

    var body: some View {
        NavigationStack {
            ZStack {
                Theme.page
                VStack(spacing: 0) {
                    placeHeader
                    EventList(events: hotspot.events, emptyText: "", top: info.map { i in
                        AnyView(VenueGallery(title: "Photos from \(i.name)", photos: i.allPhotos, instagram: i.instagram)
                            .padding(.horizontal, 16).padding(.bottom, 10))
                    })
                }
            }
            .navigationTitle(hotspot.title)
            .navigationBarTitleDisplayMode(.inline)
        }
    }

    /// What's happening at this place, where it is, and a way to get there.
    private var placeHeader: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                Text("\(hotspot.count) event\(hotspot.count == 1 ? "" : "s") here")
                    .font(.subheadline.weight(.semibold))
                if let a = address {
                    Text(a).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                }
                if let usual = info?.price?.usualText {
                    Label(usual, systemImage: "ticket").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 8)
            Button {
                Analytics.tap("directions")
                let c = hotspot.coordinate
                let q = (hotspot.placeName ?? "").addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
                if let url = URL(string: "https://maps.apple.com/?daddr=\(c.latitude),\(c.longitude)&q=\(q)") { openURL(url) }
            } label: {
                Label("Directions", systemImage: "arrow.triangle.turn.up.right.diamond.fill")
                    .font(.caption.weight(.bold))
                    .padding(.horizontal, 12).padding(.vertical, 8)
                    .foregroundStyle(Theme.ink)
                    .background(Theme.yellow, in: Capsule())
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
    }
}

/// Results of a voice or festive request shown on the map instead of the time-window list.
struct VoiceMatch: Equatable {
    let id = UUID()
    let label: String
    let events: [Event]
    let fromVoice: Bool
}

/// The map with Apple's points of interest selectable (iOS 18+): a tap on a bar or restaurant reports the feature.
@available(iOS 18.0, *)
private struct SelectableMap<C: MapContent>: View {
    @Binding var position: MapCameraPosition
    let scope: Namespace.ID
    let style: MapStyle
    let onFeature: (MapFeature) -> Void
    @MapContentBuilder let content: () -> C
    @State private var selection: MapSelection<Int>?

    var body: some View {
        Map(position: $position, selection: $selection, scope: scope) { content() }
            .mapStyle(style)
            .onChange(of: selection) { _, s in
                guard let f = s?.feature else { return }
                onFeature(f)
                selection = nil
            }
    }
}
