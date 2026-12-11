import SwiftUI

/// Festive looks that switch on by the calendar: Christmas (Santa and snow), New Year, Halloween,
/// Thanksgiving, Diwali, both Eids and the Fourth of July. Profile › Festive themes can turn it off
/// or preview any of them. Dates are computed (Eid from the Umm al-Qura calendar, Thanksgiving = 4th
/// Thursday of November) except Diwali, which follows the Hindu lunisolar calendar and comes from a table.
enum Festival: String, CaseIterable, Identifiable {
    case christmas, newYear, halloween, thanksgiving, diwali, eidAlFitr, eidAlAdha, fourthOfJuly
    var id: String { rawValue }

    var name: String {
        switch self {
        case .christmas: return "Christmas"
        case .newYear: return "New Year"
        case .halloween: return "Halloween"
        case .thanksgiving: return "Thanksgiving"
        case .diwali: return "Diwali"
        case .eidAlFitr: return "Eid al-Fitr"
        case .eidAlAdha: return "Eid al-Adha"
        case .fourthOfJuly: return "Fourth of July"
        }
    }
    var greeting: String {
        switch self {
        case .christmas: return "Merry Christmas, Columbia!"
        case .newYear: return "Happy New Year, Columbia!"
        case .halloween: return "Happy Halloween!"
        case .thanksgiving: return "Happy Thanksgiving!"
        case .diwali: return "Happy Diwali!"
        case .eidAlFitr, .eidAlAdha: return "Eid Mubarak!"
        case .fourthOfJuly: return "Happy Fourth of July!"
        }
    }
    var emoji: String {
        switch self {
        case .christmas: return "🎄"
        case .newYear: return "🎆"
        case .halloween: return "🎃"
        case .thanksgiving: return "🦃"
        case .diwali: return "🪔"
        case .eidAlFitr, .eidAlAdha: return "🌙"
        case .fourthOfJuly: return "🎇"
        }
    }
    /// Search words for "festive events" (SmartSearch concepts and title words).
    var query: String {
        switch self {
        case .christmas: return "christmas holiday lights santa"
        case .newYear: return "new years eve"
        case .halloween: return "halloween"
        case .thanksgiving: return "thanksgiving"
        case .diwali: return "diwali"
        case .eidAlFitr, .eidAlAdha: return "eid"
        case .fourthOfJuly: return "fireworks fourth of july"
        }
    }
    var tint: Color {
        switch self {
        case .christmas: return Color(red: 0.80, green: 0.10, blue: 0.16)
        case .newYear: return Color(red: 0.85, green: 0.65, blue: 0.13)
        case .halloween: return Color(red: 0.95, green: 0.45, blue: 0.05)
        case .thanksgiving: return Color(red: 0.72, green: 0.38, blue: 0.12)
        case .diwali: return Color(red: 0.93, green: 0.42, blue: 0.0)
        case .eidAlFitr, .eidAlAdha: return Color(red: 0.05, green: 0.55, blue: 0.40)
        case .fourthOfJuly: return Color(red: 0.12, green: 0.30, blue: 0.75)
        }
    }
    /// The two soft washes behind every page.
    var wash: (Color, Color) {
        switch self {
        case .christmas: return (Color(red: 0.85, green: 0.1, blue: 0.15), Color(red: 0.05, green: 0.55, blue: 0.25))
        case .newYear: return (Color(red: 1, green: 0.8, blue: 0.2), Color(red: 0.35, green: 0.2, blue: 0.7))
        case .halloween: return (Color(red: 1, green: 0.5, blue: 0.0), Color(red: 0.45, green: 0.15, blue: 0.6))
        case .thanksgiving: return (Color(red: 0.95, green: 0.55, blue: 0.15), Color(red: 0.6, green: 0.3, blue: 0.1))
        case .diwali: return (Color(red: 1, green: 0.6, blue: 0.0), Color(red: 0.85, green: 0.1, blue: 0.5))
        case .eidAlFitr, .eidAlAdha: return (Color(red: 0.1, green: 0.6, blue: 0.4), Color(red: 0.85, green: 0.7, blue: 0.2))
        case .fourthOfJuly: return (Color(red: 0.85, green: 0.1, blue: 0.15), Color(red: 0.1, green: 0.25, blue: 0.75))
        }
    }

    // MARK: dates

    /// Diwali (Lakshmi Puja) dates.
    static let diwaliDates: [Int: (Int, Int)] = [2025: (10, 20), 2026: (11, 8), 2027: (10, 29), 2028: (10, 17),
                                                  2029: (11, 5), 2030: (10, 26), 2031: (11, 14), 2032: (11, 2)]

    /// The festival's own day in `year` and how many days before/after its look stays on.
    func spec(year: Int, cal: Calendar = .current) -> (day: Date, before: Int, after: Int)? {
        func d(_ m: Int, _ day: Int) -> Date? { cal.date(from: DateComponents(year: year, month: m, day: day)) }
        func pack(_ date: Date?, _ b: Int, _ a: Int) -> (day: Date, before: Int, after: Int)? { date.map { ($0, b, a) } }
        switch self {
        case .christmas: return pack(d(12, 25), 24, 1)            // Dec 1 – Dec 26
        case .newYear: return pack(d(12, 31), 1, 1)               // Dec 30 – Jan 1
        case .halloween: return pack(d(10, 31), 7, 0)             // Oct 24 – Oct 31
        case .fourthOfJuly: return pack(d(7, 4), 2, 0)
        case .thanksgiving:
            var c = DateComponents(year: year, month: 11, weekday: 5, weekdayOrdinal: 4)
            c.calendar = cal
            return pack(cal.date(from: c), 3, 1)
        case .diwali:
            guard let (m, day) = Self.diwaliDates[year] else { return nil }
            return pack(d(m, day), 2, 2)
        case .eidAlFitr, .eidAlAdha:
            return pack(Self.eid(self == .eidAlFitr ? (10, 1) : (12, 10), year: year, cal: cal), 1, self == .eidAlFitr ? 2 : 3)
        }
    }

    /// The days this festival's look is on in `year` (inclusive), or nil.
    func window(year: Int, cal: Calendar = .current) -> ClosedRange<Date>? {
        guard let s = spec(year: year, cal: cal),
              let a = cal.date(byAdding: .day, value: -s.before, to: s.day), let b = cal.date(byAdding: .day, value: s.after, to: s.day) else { return nil }
        return cal.startOfDay(for: a)...(cal.date(byAdding: .second, value: 86_399, to: cal.startOfDay(for: b)) ?? b)
    }

    /// The Gregorian date of a Hijri month/day that falls in `year`.
    static func eid(_ md: (Int, Int), year: Int, cal: Calendar) -> Date? {
        let hijri = Calendar(identifier: .islamicUmmAlQura)
        guard let jan1 = cal.date(from: DateComponents(year: year, month: 1, day: 1)) else { return nil }
        let hy = hijri.component(.year, from: jan1)
        for y in [hy, hy + 1] {
            if let date = hijri.date(from: DateComponents(year: y, month: md.0, day: md.1)), cal.component(.year, from: date) == year {
                return date
            }
        }
        return nil
    }

    /// What's on at `date` (the most specific wins: New Year over the tail of Christmas).
    /// When two looks overlap (Diwali 2027 is Oct 29, two days before Halloween), the festival whose own
    /// day is closest wins; Christmas's long season gives way to anything inside it.
    static func active(on date: Date = Date(), cal: Calendar = .current) -> Festival? {
        let y = cal.component(.year, from: date)
        var best: (Festival, Double)?
        for f in allCases {
            for yr in [y, y - 1] {
                guard let w = f.window(year: yr, cal: cal), w.contains(date), let sp = f.spec(year: yr, cal: cal) else { continue }
                let own = cal.startOfDay(for: sp.day).addingTimeInterval(43_200)
                let d = f == .christmas ? .infinity : abs(date.timeIntervalSince(own))
                if best == nil || d < best!.1 { best = (f, d) }
            }
        }
        return best?.0
    }

    /// What the app shows: Profile's choice ("auto", "off" or a festival to preview).
    static var current: Festival? {
        let mode = UserDefaults.standard.string(forKey: FestiveSetting.key) ?? "auto"
        if mode == "off" { return nil }
        if let f = Festival(rawValue: mode) { return f }
        #if DEBUG
        if let f = ProcessInfo.processInfo.environment["FESTIVAL"].flatMap(Festival.init(rawValue:)) { return f }
        #endif
        return active()
    }
}

enum FestiveSetting {
    static let key = "festive.mode"
}

// MARK: - Overlay

/// The moving layer over the map: snow and Santa's sleigh at Christmas, bats at Halloween, falling
/// leaves at Thanksgiving, lamps and sparkles for Diwali, lanterns and stars for Eid, fireworks for
/// New Year and July 4th. Only the flyer (Santa, the turkey…) takes taps; everything else lets the map through.
struct FestiveOverlay: View {
    let festival: Festival
    var onFlyerTap: () -> Void = {}
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var bursts: [Burst] = []
    @State private var bubble: String?
    @State private var tapped = 0

    struct Burst: Identifiable { let id = UUID(); let at: CGPoint; let start: Date; let emoji: [String] }

    var body: some View {
        GeometryReader { geo in
            TimelineView(.animation(minimumInterval: reduceMotion ? 1 : 1.0 / 30, paused: false)) { tl in
                let t = tl.date.timeIntervalSinceReferenceDate
                ZStack {
                    Canvas { ctx, size in drawParticles(&ctx, size: size, t: reduceMotion ? 0 : t) }
                        .allowsHitTesting(false)
                    ForEach(bursts) { b in burstView(b, now: tl.date) }
                    flyer(size: geo.size, t: reduceMotion ? 3 : t)
                }
            }
        }
        .ignoresSafeArea()
        .sensoryFeedback(.success, trigger: tapped)
    }

    // MARK: flyer

    private var flyerEmoji: String {
        switch festival {
        case .christmas: return "🦌🦌🛷"
        case .halloween: return "🦇🎃🦇"
        case .thanksgiving: return "🦃"
        case .diwali: return "🪔✨🪔"
        case .eidAlFitr, .eidAlAdha: return "🏮🌙🏮"
        case .newYear: return "🥳🎉"
        case .fourthOfJuly: return "🦅🇺🇸"
        }
    }
    private var bubbleTexts: [String] {
        switch festival {
        case .christmas: return ["Ho ho ho!", "Merry Christmas!", "Gifts for everyone!", "Ho ho ho! Here's a pick for you"]
        case .halloween: return ["Boo!", "Trick or treat!", "Spooky picks ahead"]
        case .thanksgiving: return ["Gobble gobble!", "Happy Thanksgiving!"]
        case .diwali: return ["Happy Diwali!", "Shubh Deepavali!"]
        case .eidAlFitr, .eidAlAdha: return ["Eid Mubarak!", "Eid Saeed!"]
        case .newYear: return ["Happy New Year!", "Cheers!"]
        case .fourthOfJuly: return ["Happy Fourth!", "Boom!"]
        }
    }
    private var burstEmoji: [String] {
        switch festival {
        case .christmas: return ["🎁", "⭐️", "❄️", "🎄", "🍪", "🎁"]
        case .halloween: return ["🍬", "🍭", "👻", "🦇", "🎃"]
        case .thanksgiving: return ["🍂", "🍁", "🥧", "🌽"]
        case .diwali: return ["✨", "🎆", "🪔", "🌸"]
        case .eidAlFitr, .eidAlAdha: return ["⭐️", "🌙", "✨", "🍬"]
        case .newYear: return ["🎉", "🎊", "✨", "🥂"]
        case .fourthOfJuly: return ["🎆", "⭐️", "🎇"]
        }
    }

    /// Crosses the sky every 26 s (Santa right to left, others left to right), bobbing gently.
    @ViewBuilder private func flyer(size: CGSize, t: Double) -> some View {
        let period = 26.0
        let p = (t.truncatingRemainder(dividingBy: period)) / period          // 0...1
        let ltr = festival != .christmas
        let x = ltr ? -120 + (size.width + 240) * p : size.width + 120 - (size.width + 240) * p
        let walking = festival == .thanksgiving
        let y = walking ? size.height * 0.70 : size.height * 0.47 + sin(t * 1.6) * 14
        let pos = CGPoint(x: reduceMotion ? size.width * 0.78 : x, y: reduceMotion ? size.height * 0.47 : y)
        Button {
            SoundPlayer.tap()
            tapped += 1
            bubble = bubbleTexts.randomElement()
            bursts.append(Burst(at: pos, start: Date(), emoji: burstEmoji))
            if bursts.count > 4 { bursts.removeFirst() }
            Task { try? await Task.sleep(nanoseconds: 1_800_000_000); bubble = nil }
            onFlyerTap()
        } label: {
            VStack(spacing: 2) {
                if let bubble {
                    Text(bubble).font(.caption.weight(.heavy)).foregroundStyle(Theme.ink)
                        .padding(.horizontal, 10).padding(.vertical, 6)
                        .background(.white, in: Capsule()).shadow(radius: 3)
                        .transition(.scale.combined(with: .opacity))
                }
                HStack(spacing: -4) {
                    Text(flyerEmoji).font(.system(size: festival == .christmas ? 30 : 34))
                    if festival == .christmas { Text("🎅").font(.system(size: 34)).offset(y: -4) }
                }
                .scaleEffect(x: festival == .christmas || !ltr ? 1 : -1, y: 1)   // emoji face left; flip to face travel
                .rotationEffect(.degrees(walking ? sin(t * 8) * 4 : sin(t * 1.6) * 5))
                .shadow(color: .black.opacity(0.25), radius: 4, y: 2)
            }
            .padding(10)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .position(pos)
        .accessibilityLabel(festival == .christmas ? "Santa. Tap for a Christmas pick" : "\(festival.name) surprise")
    }

    private func burstView(_ b: Burst, now: Date) -> some View {
        let age = now.timeIntervalSince(b.start)
        return ZStack {
            ForEach(0..<10, id: \.self) { i in
                let angle = Double(i) / 10 * 2 * .pi + 0.3
                let r = 30 + age * 140
                Text(b.emoji[i % b.emoji.count]).font(.system(size: 22))
                    .position(x: b.at.x + cos(angle) * r, y: b.at.y + sin(angle) * r + age * age * 160)
                    .opacity(max(0, 1 - age / 1.6))
            }
        }
        .allowsHitTesting(false)
    }

    // MARK: particles

    private func rnd(_ i: Int, _ salt: Double) -> Double {
        let v = sin(Double(i) * 12.9898 + salt * 78.233) * 43758.5453
        return v - floor(v)
    }

    private func drawParticles(_ ctx: inout GraphicsContext, size: CGSize, t: Double) {
        switch festival {
        case .christmas:
            for i in 0..<70 {   // snow: drifts down and sways
                let speed = 18 + rnd(i, 1) * 34, r = 1.4 + rnd(i, 2) * 2.8
                let y = (rnd(i, 3) * size.height + t * speed).truncatingRemainder(dividingBy: size.height + 20) - 10
                let x = rnd(i, 4) * size.width + sin(t * (0.5 + rnd(i, 5)) + Double(i)) * 14
                ctx.fill(Path(ellipseIn: CGRect(x: x, y: y, width: r * 2, height: r * 2)), with: .color(.white.opacity(0.55 + rnd(i, 6) * 0.4)))
            }
        case .thanksgiving, .halloween:
            let symbols = festival == .halloween ? ["🦇", "🍂", "🦇"] : ["🍂", "🍁", "🍂"]
            for i in 0..<14 {
                let speed = 20 + rnd(i, 1) * 26
                let y = (rnd(i, 3) * size.height + t * speed).truncatingRemainder(dividingBy: size.height + 40) - 20
                let x = rnd(i, 4) * size.width + sin(t * 0.8 + Double(i)) * 30
                var c = ctx
                c.translateBy(x: x, y: y)
                c.rotate(by: .radians(t * (rnd(i, 5) - 0.5) * 2))
                c.opacity = 0.7
                c.draw(Text(symbols[i % symbols.count]).font(.system(size: 14 + rnd(i, 6) * 10)), at: .zero)
            }
        case .diwali, .eidAlFitr, .eidAlAdha, .newYear, .fourthOfJuly:
            let colors: [Color] = festival == .diwali ? [.orange, .yellow, .pink] : festival == .fourthOfJuly ? [.red, .white, .blue]
                : festival == .newYear ? [.yellow, .white, .purple] : [.yellow, .white, .mint]
            for i in 0..<36 {   // twinkling sparkles
                let tw = 0.5 + 0.5 * sin(t * (1.5 + rnd(i, 1) * 2) + Double(i))
                let x = rnd(i, 2) * size.width, y = rnd(i, 3) * size.height * 0.75
                let r = 1.5 + rnd(i, 4) * 2.5 * tw
                ctx.fill(Path(ellipseIn: CGRect(x: x - r, y: y - r, width: r * 2, height: r * 2)),
                         with: .color(colors[i % colors.count].opacity(0.25 + tw * 0.6)))
            }
            if festival == .newYear || festival == .fourthOfJuly || festival == .diwali {
                for k in 0..<3 {   // slow firework rings
                    let period = 4.5, phase = ((t + Double(k) * 1.5).truncatingRemainder(dividingBy: period)) / period
                    let cx = (0.2 + 0.3 * Double(k)) * size.width + rnd(Int(t / period) + k, 7) * 40
                    let cy = size.height * (0.15 + 0.08 * Double(k))
                    for j in 0..<14 {
                        let a = Double(j) / 14 * 2 * .pi, rr = phase * 70
                        ctx.fill(Path(ellipseIn: CGRect(x: cx + cos(a) * rr - 2, y: cy + sin(a) * rr - 2, width: 4, height: 4)),
                                 with: .color(colors[(j + k) % colors.count].opacity(1 - phase)))
                    }
                }
            }
        }
    }
}

/// "🎄 Merry Christmas, Columbia!" pill: tap to see the festive events.
struct FestiveGreeting: View {
    let festival: Festival
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Text(festival.emoji)
                Text(festival.greeting).fontWeight(.bold)
                Image(systemName: "chevron.right").font(.caption2.weight(.bold)).opacity(0.7)
            }
            .font(.caption)
            .foregroundStyle(.white)
            .padding(.horizontal, 12).padding(.vertical, 6)
            .background(LinearGradient(colors: [festival.tint, festival.wash.1], startPoint: .leading, endPoint: .trailing), in: Capsule())
            .shadow(color: festival.tint.opacity(0.35), radius: 6, y: 2)
        }
        .buttonStyle(.plain)
        .accessibilityHint("Shows \(festival.name) events")
    }
}
