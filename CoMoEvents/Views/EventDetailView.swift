import SwiftUI
import MapKit

struct EventDetailView: View {
    @EnvironmentObject var store: EventStore
    @EnvironmentObject var friends: FriendsStore
    @EnvironmentObject var community: CommunityStore
    @EnvironmentObject var attendance: AttendanceStore
    @EnvironmentObject var account: AccountManager
    @Environment(\.openURL) private var openURL
    let event: Event
    @ObservedObject private var venueInfo = VenueInfoStore.shared
    @State private var shareItems: [Any]?
    @State private var showCalendar = false
    @State private var calendarDenied = false
    @State private var reportSheet = false
    @State private var reportMessage: String?
    @State private var confirmBlock = false
    @State private var showProblem = false
    @State private var askInviteName = false
    @State private var inviteName = ""
    @State private var working = false
    @Environment(\.dismiss) private var dismissView

    var body: some View {
        ZStack {
            Theme.page
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    hero
                    VStack(alignment: .leading, spacing: 18) {
                        facts
                        attendanceCard
                        WhosInCard(event: event) { startInvite() }
                        whosInRow
                        if let c = event.coordinate {
                            Map(initialPosition: .region(MKCoordinateRegion(center: c, latitudinalMeters: 900, longitudinalMeters: 900)),
                                interactionModes: []) {
                                Marker(event.venue ?? event.title, coordinate: c).tint(event.kind.color)
                            }
                            .frame(height: 170)
                            .clipShape(RoundedRectangle(cornerRadius: 22, style: .continuous))
                            .overlay(RoundedRectangle(cornerRadius: 22, style: .continuous).stroke(.white.opacity(0.3), lineWidth: 0.8))
                            .onTapGesture { openDirections() }
                        }
                        let g = venueInfo.photos(for: event)
                        VenueGallery(title: "Photos from \(event.venue ?? "this place")", photos: g.photos, similar: g.similar,
                                     instagram: g.similar ? nil : venueInfo.info(for: event.venue)?.instagram)
                        if let d = event.description, !d.isEmpty {
                            Text(d).font(.body).lineSpacing(3)
                                .padding(16)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .glass(RoundedRectangle(cornerRadius: 22, style: .continuous))
                        }
                        if !event.audiences.isEmpty {
                            HStack(spacing: 6) {
                                Text("Good for").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                                ForEach(event.audiences) { a in
                                    Label(a.label, systemImage: a.symbol).font(.caption.weight(.bold))
                                        .padding(.horizontal, 9).padding(.vertical, 5).glass(Capsule())
                                }
                            }
                        }
                        let going = friends.friendsGoing(to: event)
                        if !going.isEmpty {
                            HStack(spacing: 8) {
                                Image(systemName: "person.2.fill").foregroundStyle(Theme.gold)
                                Text(going.count == 1 ? "\(going[0].name) is going" : "\(going.map(\.name).joined(separator: ", ")) are going")
                                    .font(.subheadline.weight(.semibold))
                            }
                            .padding(12).frame(maxWidth: .infinity, alignment: .leading)
                            .glass(RoundedRectangle(cornerRadius: 16, style: .continuous), tint: Theme.yellow.opacity(0.5))
                        }
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Source: \(event.sourceName)")
                            if let also = event.alsoOn, !also.isEmpty {
                                Text("Also listed on \(also.count) other site\(also.count == 1 ? "" : "s").")
                            }
                        }
                        .font(.caption).foregroundStyle(.secondary)
                    }
                    .padding(16)
                }
            }
            .scrollIndicators(.hidden)
            .ignoresSafeArea(edges: .top)
            .safeAreaInset(edge: .bottom, spacing: 0) { actionBar }
        }
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { Analytics.eventOpened(event); TasteProfile.shared.learn(event, 1); SoundPlayer.tap() }
        .task { await VenueInfoStore.shared.refresh() }
        .toolbarBackground(.hidden, for: .navigationBar)
        .toolbar(.hidden, for: .tabBar)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    Button { share() } label: { Label("Share", systemImage: "square.and.arrow.up") }
                    Button { Task { await addToCalendar() } } label: { Label("Add to Calendar", systemImage: "calendar.badge.plus") }
                    Button { Task { await shareStory() } } label: { Label("Share to Instagram Story", systemImage: "camera.circle") }
                    if event.effectiveEnd >= Date() {
                        Button { startInvite() } label: { Label("Who's in? Invite friends", systemImage: "person.2.badge.plus") }
                    }
                    if !event.isCommunity {
                        Button(role: .destructive) { showProblem = true } label: { Label("Report a problem", systemImage: "exclamationmark.bubble") }
                    }
                    if event.isCommunity {
                        Button(role: .destructive) { reportSheet = true } label: { Label("Report this post", systemImage: "flag") }
                        if event.submitterID != nil {
                            Button(role: .destructive) { confirmBlock = true } label: { Label("Block this poster", systemImage: "hand.raised") }
                        }
                    }
                } label: {
                    Image(systemName: "ellipsis").font(.system(size: 16, weight: .bold)).frame(width: 36, height: 36).glass(Circle(), interactive: true)
                }
            }
        }
        .sheet(isPresented: Binding(get: { shareItems != nil }, set: { if !$0 { shareItems = nil } })) {
            if let items = shareItems { ActivitySheet(items: items).presentationDetents([.medium, .large]) }
        }
        .sheet(isPresented: $showCalendar) { CalendarEditSheet(event: event).ignoresSafeArea() }
        .sheet(isPresented: $showProblem) { ReportProblemView(event: event) { reportMessage = $0 } }
        .alert("Who's in?", isPresented: $askInviteName) {
            TextField("Your first name", text: $inviteName).textInputAutocapitalization(.words)
            Button("Make invite link") { Task { await sendInvite(host: inviteName) } }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Friends open the link in any browser and tap “I'm in”. No app needed. Your first name shows on the invite.") }
        .overlay { if working { ProgressView().padding(20).glass(RoundedRectangle(cornerRadius: 16)) } }
        .alert("Calendar access is off", isPresented: $calendarDenied) {
            Button("Open Settings") { if let u = URL(string: UIApplication.openSettingsURLString) { openURL(u) } }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Allow CoMo Events to add events in Settings › Privacy › Calendars.") }
        .confirmationDialog("Report this post", isPresented: $reportSheet, titleVisibility: .visible) {
            ForEach(["Spam or scam", "Wrong or misleading", "Inappropriate", "Not an event"], id: \.self) { reason in
                Button(reason) { Task { reportMessage = (await community.report(event, reason: reason)) ?? "Thanks. A moderator will take a look." } }
            }
        }
        .alert("CoMo Events", isPresented: Binding(get: { reportMessage != nil }, set: { if !$0 { reportMessage = nil } })) { Button("OK") {} } message: { Text(reportMessage ?? "") }
        .confirmationDialog("Block this poster?", isPresented: $confirmBlock, titleVisibility: .visible) {
            Button("Block and hide their posts", role: .destructive) {
                community.block(submitterOf: event)
                store.communityEvents = community.approved
                Task { _ = await community.report(event, reason: "Blocked by a user") }
                dismissView()
            }
        } message: { Text("You won't see anything this person posts. A report is also sent to the moderator.") }
    }

    private func share() {
        Analytics.tap("share")
        var items: [Any] = []
        if let img = renderShareCard(for: event) { items.append(img) }
        // The event link is already inside shareText; passing it again as a URL item makes the
        // share sheet preview the web page instead of the card.
        items.append(event.shareText)
        shareItems = items
    }

    /// "Who's in?": use the profile name, or ask once.
    private func startInvite() {
        let name = account.profile.displayName.isEmpty ? (UserDefaults.standard.string(forKey: "como.inviteName") ?? "") : account.profile.displayName
        if name.isEmpty { inviteName = ""; askInviteName = true } else { Task { await sendInvite(host: name) } }
    }

    private func sendInvite(host: String) async {
        let host = host.trimmingCharacters(in: .whitespaces)
        guard !host.isEmpty else { return }
        UserDefaults.standard.set(host, forKey: "como.inviteName")
        working = true
        defer { working = false }
        do { shareItems = try await WhosIn.shareText(for: event, host: host); await InviteStore.shared.refresh(event) }
        catch { reportMessage = error.localizedDescription }
    }

    /// A 1080 x 1920 picture for Instagram Stories. The share sheet's Instagram button offers "Stories".
    private func shareStory() async {
        Analytics.tap("story-share")
        working = true
        defer { working = false }
        if let img = await StoryShare.image(for: event) { shareItems = [img] }
    }

    private func addToCalendar() async {
        Analytics.tap("calendar")
        if await CalendarAccess.requestWriteAccess() { showCalendar = true } else { calendarDenied = true }
    }

    // MARK: pieces

    /// "Who's in?" until an invite exists (then WhosInCard shows the answers).
    @ViewBuilder private var whosInRow: some View {
        if event.effectiveEnd >= Date() && InviteStore.shared.byEvent[event.id] == nil {
            Button { startInvite() } label: {
                HStack(spacing: 10) {
                    Image(systemName: "person.2.badge.plus").font(.title3).foregroundStyle(Theme.gold)
                    VStack(alignment: .leading, spacing: 1) {
                        Text("Who's in?").font(.subheadline.weight(.bold))
                        Text("Send friends a link. They tap “I'm in”, no app needed.").font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Image(systemName: "chevron.right").font(.caption.weight(.bold)).foregroundStyle(.secondary)
                }
                .padding(14)
                .glass(RoundedRectangle(cornerRadius: 18, style: .continuous), interactive: true)
            }
            .buttonStyle(.plain)
        }
    }

    private var hero: some View {
        Color.clear
            .frame(height: 340)
            .overlay {
                if let url = event.imageUrl.flatMap(URL.init) {
                    AsyncImage(url: url) { p in
                        if let img = p.image { img.resizable().scaledToFill() } else { event.kind.gradient }
                    }
                } else {
                    ZStack {
                        event.kind.gradient
                        Image(systemName: event.kind.symbol).font(.system(size: 140, weight: .bold)).foregroundStyle(.white.opacity(0.15))
                    }
                }
            }
            .clipped()
            .overlay {
                LinearGradient(colors: [.clear, .black.opacity(0.25), .black.opacity(0.9)], startPoint: .center, endPoint: .bottom)
            }
            .overlay(alignment: .bottomLeading) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    ForEach(event.kinds, id: \.self) { k in
                        Label(k.label, systemImage: k.symbol)
                            .font(.caption.weight(.bold)).foregroundStyle(Theme.ink)
                            .padding(.horizontal, 10).padding(.vertical, 5)
                            .background(k == event.kind ? Theme.yellow : Theme.yellow.opacity(0.6), in: Capsule())
                    }
                    if event.isHappeningNow { NowBadge() }
                }
                Text(event.title).font(.title.bold()).foregroundStyle(.white).lineLimit(3).minimumScaleFactor(0.8)
                if let o = event.organizer, !o.isEmpty { Text(o).font(.subheadline).foregroundStyle(.white.opacity(0.85)) }
            }
            .padding(16)
            }
    }

    /// Going / I'm here / Went, with everyone's counts and friends who are there.
    private var attendanceCard: some View {
        let c = attendance.count(for: event)
        let mine = attendance.status(for: event)
        let started = event.startDate <= Date().addingTimeInterval(2 * 3600)
        let over = event.effectiveEnd < Date()
        return VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 14) {
                Label("\(c.going) going", systemImage: "hand.thumbsup.fill")
                if c.here > 0 { Label("\(c.here) here now", systemImage: "location.fill").foregroundStyle(.green) }
                if c.went > 0 { Label("\(c.went) went", systemImage: "checkmark.seal.fill") }
            }
            .font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            HStack(spacing: 8) {
                ForEach(AttendanceStore.Status.allCases, id: \.self) { st in
                    let enabled = (st == .going && !over) || (st == .here && started && !over) || (st == .went && started)
                    if enabled {
                        Button {
                            Task { await attendance.set(mine == st ? nil : st, for: event) }
                        } label: {
                            Label(st.label, systemImage: st.symbol)
                                .font(.caption.weight(.bold))
                                .padding(.horizontal, 12).padding(.vertical, 8)
                                .foregroundStyle(mine == st ? Theme.ink : .primary)
                                .glass(Capsule(), tint: mine == st ? (st == .here ? Color.green : Theme.yellow) : nil, interactive: true)
                        }
                        .buttonStyle(.plain)
                        .sensoryFeedback(.success, trigger: mine == st)
                    }
                }
            }
            let here = friends.friendsHere(at: event)
            if !here.isEmpty {
                Label("\(here.map(\.name).joined(separator: ", ")) \(here.count == 1 ? "is" : "are") here now", systemImage: "person.fill.checkmark")
                    .font(.caption.weight(.semibold)).foregroundStyle(.green)
            }
            if !community.iCloudAvailable && CoMoAPI.session == nil {
                Text("Counts sync when you're signed in (iCloud, or Google or Facebook in Profile).").font(.caption2).foregroundStyle(.secondary)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glass(RoundedRectangle(cornerRadius: 22, style: .continuous))
    }

    private var facts: some View {
        VStack(alignment: .leading, spacing: 12) {
            fact("clock.fill", event.whenText)
            if !event.placeText.isEmpty { fact("mappin.and.ellipse", event.placeText) }
            priceFact
            if let ph = event.phone { fact("phone.fill", ph) }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glass(RoundedRectangle(cornerRadius: 22, style: .continuous))
    }

    /// "$10–14" from the feed's range, the listing's own words when they say more, and what this place
    /// usually charges (venueinfo.json) so people know the cover before they go.
    @ViewBuilder private var priceFact: some View {
        let usual = venueInfo.info(for: event.venue)?.price?.usualText
        let range = event.priceMin.flatMap { lo in event.priceMax.map { Event.priceRange(lo, $0) } }
        if range != nil || event.price != nil || usual != nil {
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: "tag.fill").foregroundStyle(Theme.gold).frame(width: 22)
                VStack(alignment: .leading, spacing: 3) {
                    if let range {
                        Text(range == "Free" ? "Free" : "Price \(range)").font(.subheadline.weight(.bold))
                    }
                    if let p = event.price, p != range, p.lowercased() != "free" || range == nil {
                        Text(p).font(range == nil ? .subheadline.weight(.medium) : .caption).foregroundStyle(range == nil ? .primary : .secondary)
                    }
                    if range == nil && event.price == nil {
                        Text("Price not listed").font(.subheadline.weight(.medium))
                    }
                    if let usual, let v = event.venue {
                        Text("\(usual) at \(v), going by past events").font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
        }
    }

    private func fact(_ symbol: String, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: symbol).foregroundStyle(Theme.gold).frame(width: 22)
            Text(text).font(.subheadline.weight(.medium))
        }
    }

    private var actionBar: some View {
        HStack(spacing: 10) {
            if let link = event.primaryLink {
                Button { Analytics.tap(event.ticketUrl != nil ? "tickets" : "more-info"); openURL(link) } label: {
                    // One line, whatever the width: with Call and Directions the bar has six buttons
                    Label(event.ticketUrl != nil ? "Tickets" : "More info", systemImage: "arrow.up.right")
                        .font(.subheadline.weight(.bold))
                        .lineLimit(1).minimumScaleFactor(0.75)
                        .foregroundStyle(Theme.ink)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .background(Theme.yellow, in: Capsule())
                }
                .buttonStyle(CardPressStyle())
                .layoutPriority(1)
            }
            roundButton("square.and.arrow.up") { share() }
            roundButton("calendar.badge.plus") { Task { await addToCalendar() } }
            if let tel = event.telURL {
                roundButton("phone.fill") { openURL(tel) }
            }
            if event.coordinate != nil || event.address != nil {
                roundButton("car.fill") { openDirections() }
            }
            HeartButton(event: event, size: 20, onLight: true)
                .frame(width: 46, height: 46)
        }
        .padding(12)
        .glass(RoundedRectangle(cornerRadius: 34, style: .continuous))
        .padding(.horizontal, 12)
        .padding(.bottom, 6)
    }

    private func roundButton(_ symbol: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: 18, weight: .semibold))
                .frame(width: 46, height: 46)
                .glass(Circle(), interactive: true)
        }
        .buttonStyle(.plain)
    }

    private func openDirections() {
        Analytics.tap("directions")
        if let c = event.coordinate {
            let item = MKMapItem(placemark: MKPlacemark(coordinate: c))
            item.name = event.venue ?? event.title
            item.openInMaps(launchOptions: [MKLaunchOptionsDirectionsModeKey: MKLaunchOptionsDirectionsModeDefault])
        } else if let a = event.address,
                  let url = URL(string: "maps://?daddr=\(a.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? a)") {
            openURL(url)
        }
    }
}
