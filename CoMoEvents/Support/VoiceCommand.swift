import Foundation

/// What a spoken (or typed) request asks for. Pure parsing, no UI and no stores, so it is unit tested
/// (CoMoEventsTests/VoiceCommandTests.swift). MapScreen.run(_:) carries it out.
///
///   "parties near me right now"        → categories [party, nightlife], nearMe, live
///   "what's happening at dive bar tonight" → place "dive bar", window today
///   "free food on campus tomorrow"     → freeFood, place "campus", day tomorrow
///   "live music this weekend"          → categories [music], window weekend
///   "open my saved events"             → open tab saved
struct VoiceCommand: Equatable {
    enum Nav: Equatable { case map, upcoming, places, saved, profile }
    enum Day: Equatable { case tomorrow }

    var nav: Nav? = nil
    var clear = false
    var darkMode: Bool? = nil
    var window: TimeWindow? = nil
    var day: Day? = nil
    /// "live", "right now", "happening now": only events going on at this moment.
    var live = false
    var nearMe = false
    /// Metres around the person for nearMe ("walking distance" is tighter).
    var radius: Double = 1600
    /// Words naming a place or area: "dive bar", "downtown", "the blue note". Resolved by the map.
    var place: String? = nil
    var categories: Set<Category> = []
    var freeFood = false
    var dogs = false
    var freeOnly = false
    var audience: Audience? = nil
    /// Anything left that names a kind of event ("jazz", "trivia", "karaoke") for SmartSearch.
    var query: String = ""
    /// The words as heard, for the banner.
    var heard: String = ""

    var isEmpty: Bool {
        nav == nil && !clear && darkMode == nil && window == nil && day == nil && !live && !nearMe && place == nil
            && categories.isEmpty && !freeFood && !dogs && !freeOnly && audience == nil && query.isEmpty
    }

    /// Short label for the map banner: "Parties · near you · now".
    var label: String {
        var parts: [String] = []
        if freeFood { parts.append("Free food") }
        if dogs { parts.append("Dog events") }
        if !categories.isEmpty && !freeFood {
            let main = categories.contains(.party) ? [Category.party] : categories.sorted { $0.rawValue < $1.rawValue }
            parts.append(main.map(\.label).joined(separator: " & "))
        }
        if !query.isEmpty { parts.append(query.capitalized) }
        if freeOnly { parts.append("free") }
        if parts.isEmpty { parts.append("Events") }
        if let place { parts.append("at " + place.capitalized) }
        if nearMe { parts.append("near you") }
        if live { parts.append("now") }
        else if day == .tomorrow { parts.append("tomorrow") }
        else if let w = window { parts.append(w == .today ? "today" : w == .weekend ? "this weekend" : w == .week ? "this week" : w == .now ? "now" : "") }
        return parts.filter { !$0.isEmpty }.joined(separator: " · ")
    }

    // MARK: parsing

    private static let fillers: Set<String> = [
        "show", "me", "find", "search", "for", "what", "whats", "what's", "is", "are", "there", "any", "anything", "some", "something",
        "events", "event", "happening", "going", "on", "the", "a", "an", "please", "can", "could", "you", "i", "want", "to", "see",
        "do", "things", "thing", "stuff", "hey", "ok", "okay", "list", "get", "give", "tell", "about", "where", "wheres", "which",
        "places", "place", "spots", "spot", "good", "best", "fun", "cool", "lets", "let", "us", "we", "my", "of", "in", "at", "near",
        "around", "and", "or", "with", "that", "this", "these", "those", "it", "be", "will", "would", "like", "go", "out", "how",
        "plans", "plan", "today", "tonight", "now", "right", "currently", "open", "take", "bring", "up", "all", "every", "everything",
        "nearby", "close", "by", "area", "local", "here", "happen", "happens", "on.", "has", "have", "got", "looking", "look",
        "options", "ideas", "idea", "suggest", "recommend", "who", "when", "time", "times", "date", "dates", "next", "upcoming",
        "soon", "later", "evening", "night", "tomorrow", "weekend", "week", "live", "currently", "moment", "free", "food", "dogs",
        "dog", "parties", "party", "music", "concert", "concerts", "kids", "family"
    ]

    private static let categoryWords: [(words: [String], cats: [Category])] = [
        (["party", "parties", "partying", "club", "clubs", "clubbing", "rave", "raves", "dj", "djs", "dance party", "turn up", "rager"], [.party, .nightlife]),
        (["bar", "bars", "drinks", "drinking", "nightlife", "happy hour", "pub", "pubs", "brewery", "breweries", "night out", "going out"], [.nightlife]),
        (["music", "concert", "concerts", "live music", "band", "bands", "gig", "gigs", "show music", "jazz", "rock", "country", "hip hop"], [.music]),
        (["food", "eat", "eating", "dinner", "lunch", "brunch", "breakfast", "restaurant", "restaurants", "tasting", "food truck"], [.food]),
        (["art", "arts", "theater", "theatre", "museum", "museums", "comedy", "film", "films", "movie", "movies", "gallery", "play", "plays", "dance", "ballet", "opera"], [.arts]),
        (["sports", "sport", "game", "games", "football", "basketball", "baseball", "soccer", "volleyball", "wrestling", "run", "race", "5k"], [.sports]),
        (["family", "kids", "kid", "children", "child", "toddler", "toddlers", "family friendly"], [.family]),
        (["campus", "students", "student", "university", "college", "mizzou events"], [.campus]),
        (["church", "temple", "worship", "religious", "mosque", "prayer", "faith", "service", "services", "mass", "bible"], [.religious]),
        (["community", "volunteer", "volunteering", "meetup", "meetups", "club meeting", "workshop", "workshops", "class", "classes"], [.community]),
    ]
    /// Words that name a kind of event better than a category does: kept as the search query.
    private static let keepAsQuery: Set<String> = ["jazz", "rock", "country", "hip hop", "comedy", "trivia", "karaoke", "bingo", "yoga",
        "drag", "open mic", "poetry", "film", "movie", "movies", "ballet", "opera", "football", "basketball", "baseball", "soccer",
        "volleyball", "wrestling", "brunch", "tasting", "workshop", "workshops", "5k", "race", "christmas", "holiday", "diwali", "eid",
        "halloween", "thanksgiving", "market", "farmers market", "trivia night", "game night", "board games", "bowling", "art walk",
        "first friday", "dance", "salsa", "hindu", "temple", "church", "mosque"]

    /// `places`: known place names (normalized, e.g. "rose music hall", "dive bar"). A name heard in the request
    /// is taken as the place first, so "Rose Music Hall" is a place and not a music search.
    static func parse(_ raw: String, places: [String] = []) -> VoiceCommand {
        var c = VoiceCommand()
        c.heard = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        var t = " " + SmartSearch.norm(raw.replacingOccurrences(of: "’", with: "'")) + " "
        func has(_ phrase: String) -> Bool { t.contains(" \(phrase) ") }
        func eat(_ phrase: String) -> Bool {
            guard has(phrase) else { return false }
            t = t.replacingOccurrences(of: " \(phrase) ", with: " ")
            return true
        }
        func eatAny(_ phrases: [String]) -> Bool { phrases.reduce(false) { eat($1) || $0 } }

        // Navigation and settings first: "open my saved events" is not a search.
        if eatAny(["dark mode", "night mode", "turn on dark", "switch to dark"]) { c.darkMode = true; return c }
        if eatAny(["light mode", "day mode", "turn on light", "switch to light"]) { c.darkMode = false; return c }
        if eatAny(["clear", "reset", "show everything", "show all events", "cancel", "start over", "clear filters", "remove filters"]),
           t.split(separator: " ").allSatisfy({ fillers.contains(String($0)) }) { c.clear = true; return c }
        let navs: [([String], Nav)] = [(["saved events", "my saved", "my favorites", "favorites", "saved"], .saved),
                                       (["my profile", "profile", "settings", "my account"], .profile),
                                       (["places tab", "open places", "all places", "browse places"], .places),
                                       (["upcoming tab", "open upcoming", "event list", "list view"], .upcoming)]
        for (ws, n) in navs where ws.contains(where: has) {
            let open = has("open") || has("go to") || has("show") || has("take me to") || t.split(separator: " ").count <= 3
            if open && !has("near") && !has("tonight") { c.nav = n; return c }
        }

        // Time
        if eatAny(["right now", "happening now", "going on now", "at the moment", "currently", "live now", "open now", "this minute", "as we speak"]) { c.live = true; c.window = .now }
        if !c.live, has("live"), !has("live music"), !has("live band"), !has("live bands"), !has("live show") {
            _ = eatAny(["happening live", "going on live", "live"]); c.live = true; c.window = .now
        }
        if eatAny(["tonight", "today", "this evening", "this afternoon", "this morning", "later today"]) { c.window = c.window ?? .today }
        if eatAny(["tomorrow", "tomorrow night", "tomorrow evening"]) { c.day = .tomorrow; c.window = .week }
        if eatAny(["this weekend", "weekend", "saturday", "sunday", "friday night", "on the weekend"]) { c.window = c.window ?? .weekend }
        if eatAny(["this week", "next few days", "next 7 days", "next seven days", "coming days", "soon", "upcoming", "coming up"]) { c.window = c.window ?? .week }
        if eatAny(["anytime", "any time", "all upcoming", "ever"]) { c.window = .all }

        // Near me
        if eatAny(["walking distance", "walkable", "within walking"]) { c.nearMe = true; c.radius = 1000 }
        if eatAny(["near me", "nearby", "around me", "close to me", "close by", "closeby", "in my area", "around here", "near here", "my area",
                   "my location", "where i am", "near my location", "close", "my neighborhood"]) { c.nearMe = true }

        // Filters with their own switches
        if eatAny(["free food", "free pizza", "free snacks", "free lunch", "free dinner", "free meal", "free meals"]) { c.freeFood = true }
        if eatAny(["dog", "dogs", "puppy", "puppies", "dog friendly", "pet", "pets", "adoption"]) { c.dogs = true }
        if eatAny(["for free", "free events", "free stuff", "free things", "no cover", "free entry", "free"]) { c.freeOnly = true }
        if eatAny(["for singles", "singles"]) { c.audience = .singles }
        if eatAny(["for couples", "date night", "date ideas", "romantic", "couples"]) { c.audience = .couples }
        if eatAny(["with friends", "for groups", "group"]) { c.audience = .groups }

        // A known place named anywhere in the request (longest name first).
        for name in places.sorted(by: { $0.count > $1.count }) where name.count >= 4 && has(name) {
            c.place = name
            _ = eat(name)
            t = t.replacingOccurrences(of: #" (at|in|on|near|around|inside|by|over at|from)( the)? +$"#, with: " ", options: .regularExpression)
            t = t.replacingOccurrences(of: #" (at|in|on|near|around|inside|by|from)( the)? (?=\w)"#, with: " ", options: .regularExpression)
            break
        }

        // Place: "at X", "in X", "near X", "around X" (X is not "me"), up to the end.
        let placeRx = try! NSRegularExpression(pattern: #" (?:at|in|on|near|around|inside|by|over at|from) (?!me |my |here |the moment |night )(.+?) $"#)
        if c.place == nil, let m = placeRx.firstMatch(in: t, range: NSRange(t.startIndex..., in: t)), let r = Range(m.range(at: 1), in: t) {
            var p = String(t[r]).trimmingCharacters(in: .whitespaces)
            // "going on at the dive bar": the regex starts at "on"; drop leading prepositions and "the".
            var stripped = true
            while stripped {
                stripped = false
                for lead in ["the ", "at ", "in ", "on ", "near ", "around ", "by ", "over "] where p.hasPrefix(lead) { p.removeFirst(lead.count); stripped = true }
            }
            // "in columbia" / "in town" are not a place filter
            if !["columbia", "town", "como", "columbia mo", "columbia missouri", "the city", "city"].contains(p), !p.isEmpty,
               !p.split(separator: " ").allSatisfy({ fillers.contains(String($0)) }) {
                c.place = p
                t = String(t[..<r.lowerBound]) + " "
                // drop the dangling preposition
                t = t.replacingOccurrences(of: #" (at|in|on|near|around|inside|by|over at|from) $"#, with: " ", options: .regularExpression)
            }
        }

        // Categories, keeping specific kinds ("jazz", "trivia") as the search query.
        var query: [String] = []
        for q in keepAsQuery.sorted(by: { $0.count > $1.count }) where has(q) {
            query.append(q); _ = eat(q)
        }
        for (ws, cats) in categoryWords {
            for w in ws.sorted(by: { $0.count > $1.count }) where eat(w) { c.categories.formUnion(cats) }
        }
        // Sports, arts and music words kept in the query already name their category; don't double up.
        if !query.isEmpty, c.categories.count == 1, [Category.sports, .arts, .music, .religious].contains(c.categories.first!) {
            c.categories = []
        }
        if c.freeFood { c.categories.remove(.food) }

        // Leftover content words become part of the search ("salsa", "anime", "chess").
        let left = t.split(separator: " ").map(String.init).filter { !fillers.contains($0) && $0.count >= 3 && Int($0) == nil }
        query += left
        c.query = query.joined(separator: " ")

        // A request that is only a place name ("dive bar", "blue note") is that place.
        if c.place == nil && c.categories.isEmpty && !c.freeFood && !c.dogs && c.query.split(separator: " ").count >= 1
            && !keepAsQuery.contains(c.query) && left.count == query.count && left.count <= 4 {
            c.place = c.query
            c.query = ""
        }
        return c
    }
}
