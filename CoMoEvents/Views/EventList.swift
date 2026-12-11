import SwiftUI

/// Day-grouped card list used by Upcoming and Saved.
struct EventCardList: View {
    @EnvironmentObject var store: EventStore
    let events: [Event]
    var emptyText: String = "No events."
    var header: AnyView? = nil
    /// Set for ranked search results: one section with this title, no day headers, cards show the day.
    var rankedTitle: String? = nil

    var body: some View {
        let groups = rankedTitle == nil ? store.groupedByDay(events) : [(day: Date.distantPast, events: events)]
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 14, pinnedViews: .sectionHeaders) {
                if let header { header }
                if events.isEmpty {
                    ContentUnavailableView(emptyText, systemImage: "sparkles")
                        .padding(.top, 60)
                }
                ForEach(groups, id: \.day) { g in
                    Section {
                        ForEach(g.events) { e in
                            NavigationLink(value: e) { EventCard(event: e, showDay: rankedTitle != nil) }
                                .buttonStyle(CardPressStyle())
                        }
                    } header: {
                        HStack {
                            Text(rankedTitle ?? EventList.header(for: g.day))
                                .lineLimit(1)
                                .font(.subheadline.weight(.bold))
                                .padding(.horizontal, 14).padding(.vertical, 7)
                                .glass(Capsule())
                            Spacer()
                        }
                        .padding(.vertical, 4)
                    }
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
        .scrollIndicators(.hidden)
        .navigationDestination(for: Event.self) { EventDetailView(event: $0) }
    }
}

/// Plain grouped rows, used in the hotspot sheet.
struct EventList: View {
    @EnvironmentObject var store: EventStore
    let events: [Event]
    var emptyText: String = "No events."
    /// Optional content above the day sections (place photos).
    var top: AnyView? = nil

    // A plain ScrollView + LazyVStack instead of List: List's self-sizing collection-view cells
    // cost ~25 ms each during the sheet animation (seen as a 373 ms hang on device).
    var body: some View {
        let groups = store.groupedByDay(events)
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0, pinnedViews: .sectionHeaders) {
                if let top { top }
                if events.isEmpty {
                    ContentUnavailableView(emptyText, systemImage: "calendar.badge.exclamationmark").padding(.top, 40)
                }
                ForEach(groups, id: \.day) { g in
                    Section {
                        ForEach(g.events) { e in
                            NavigationLink(value: e) { EventRow(event: e).padding(.horizontal, 16).padding(.vertical, 6) }
                                .buttonStyle(.plain)
                            Divider().padding(.leading, 84)
                        }
                    } header: {
                        Text(EventList.header(for: g.day))
                            .font(.footnote.weight(.bold)).foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.horizontal, 16).padding(.vertical, 8)
                            .background(.ultraThinMaterial)
                    }
                }
            }
        }
        .navigationDestination(for: Event.self) { EventDetailView(event: $0) }
    }

    static func header(for day: Date) -> String {
        let cal = Calendar.current
        if cal.isDateInToday(day) { return "Today" }
        if cal.isDateInTomorrow(day) { return "Tomorrow" }
        let f = DateFormatter(); f.dateFormat = "EEEE, MMM d"
        return f.string(from: day)
    }
}

struct CardPressStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .scaleEffect(configuration.isPressed ? 0.97 : 1)
            .animation(.spring(duration: 0.25), value: configuration.isPressed)
    }
}
