import XCTest
@testable import CoMoEvents

/// Spoken requests → VoiceCommand. Phrasings people actually use, including speech-recognizer quirks
/// (no punctuation, "what's" heard as "whats", lowercase venue names).
final class VoiceCommandTests: XCTestCase {
    private let places = ["dive bar", "blue note", "rose music hall", "myhouse nightclub", "social room", "harpos bar & grill"]
    private func p(_ s: String) -> VoiceCommand { VoiceCommand.parse(s, places: places) }

    func testPartiesNearMeRightNow() {
        let c = p("Show me parties near me right now")
        XCTAssertTrue(c.categories.contains(.party))
        XCTAssertTrue(c.nearMe)
        XCTAssertTrue(c.live)
        XCTAssertNil(c.place)
        XCTAssertEqual(c.query, "")
    }

    func testPartiesHappeningLiveInMyArea() {
        let c = p("parties happening live in my area")
        XCTAssertTrue(c.categories.contains(.party))
        XCTAssertTrue(c.nearMe)
        XCTAssertTrue(c.live)
        XCTAssertNil(c.place)
    }

    func testWhatsAtDiveBarTonight() {
        for s in ["What's happening at Dive Bar tonight", "whats happening at dive bar tonight", "what is going on at the dive bar tonight"] {
            let c = p(s)
            XCTAssertEqual(c.place, "dive bar", s)
            XCTAssertEqual(c.window, .today, s)
            XCTAssertFalse(c.live, s)
            XCTAssertEqual(c.query, "", s)
        }
    }

    func testPlaceNameAlone() {
        XCTAssertEqual(p("Blue Note").place, "blue note")
        XCTAssertEqual(p("show me rose music hall").place, "rose music hall")
        XCTAssertEqual(p("MyHouse").place, "myhouse")
        // A place the app doesn't know is still taken from "at …"
        XCTAssertEqual(VoiceCommand.parse("what's on at the shot bar tonight").place, "shot bar")
    }

    func testKnownPlaceWithKind() {
        let c = p("live music at rose music hall tonight")
        XCTAssertEqual(c.place, "rose music hall")
        XCTAssertTrue(c.categories.contains(.music))
        XCTAssertEqual(c.window, .today)
        XCTAssertFalse(c.live)
    }

    func testEventsInDowntownThisWeekend() {
        let c = p("events in downtown this weekend")
        XCTAssertEqual(c.place, "downtown")
        XCTAssertEqual(c.window, .weekend)
    }

    func testLiveMusicIsMusicNotNow() {
        let c = p("live music this weekend")
        XCTAssertTrue(c.categories.contains(.music))
        XCTAssertFalse(c.live)
        XCTAssertEqual(c.window, .weekend)
    }

    func testFreeFoodOnCampusTomorrow() {
        let c = p("free food on campus tomorrow")
        XCTAssertTrue(c.freeFood)
        XCTAssertFalse(c.freeOnly)
        XCTAssertEqual(c.place, "campus")
        XCTAssertEqual(c.day, .tomorrow)
        XCTAssertFalse(c.categories.contains(.food))
    }

    func testKindsBecomeTheQuery() {
        let c = p("trivia tonight")
        XCTAssertEqual(c.query, "trivia")
        XCTAssertEqual(c.window, .today)
        XCTAssertNil(c.place)
        let j = p("jazz at the blue note this weekend")
        XCTAssertEqual(j.query, "jazz")
        XCTAssertEqual(j.place, "blue note")
        XCTAssertEqual(j.window, .weekend)
        XCTAssertTrue(j.categories.isEmpty)
        XCTAssertEqual(p("karaoke near me").query, "karaoke")
    }

    func testDogsAndFamily() {
        XCTAssertTrue(p("dog events this weekend").dogs)
        let f = p("family events near me")
        XCTAssertTrue(f.categories.contains(.family))
        XCTAssertTrue(f.nearMe)
    }

    func testFreeEvents() {
        let c = p("free things to do tonight")
        XCTAssertTrue(c.freeOnly)
        XCTAssertEqual(c.window, .today)
    }

    func testWalkingDistance() {
        let c = p("bars within walking distance")
        XCTAssertTrue(c.nearMe)
        XCTAssertEqual(c.radius, 1000)
        XCTAssertTrue(c.categories.contains(.nightlife))
    }

    func testNavigation() {
        XCTAssertEqual(p("open my saved events").nav, .saved)
        XCTAssertEqual(p("go to profile").nav, .profile)
        XCTAssertEqual(p("open places").nav, .places)
        XCTAssertEqual(p("dark mode").darkMode, true)
        XCTAssertEqual(p("switch to light mode").darkMode, false)
        XCTAssertTrue(p("clear").clear)
        XCTAssertTrue(p("show everything").clear)
    }

    func testInColumbiaIsNotAPlace() {
        let c = p("concerts in columbia this week")
        XCTAssertNil(c.place)
        XCTAssertTrue(c.categories.contains(.music))
        XCTAssertEqual(c.window, .week)
    }

    func testUnknownWordsAreSearched() {
        let c = p("salsa dancing tonight")
        XCTAssertTrue(c.query.contains("salsa"))
        XCTAssertEqual(c.window, .today)
    }

    func testEmpty() {
        XCTAssertTrue(p("").isEmpty)
        XCTAssertTrue(p("um show me").isEmpty || p("um show me").place == "um")
    }

    func testLabel() {
        XCTAssertEqual(p("parties near me right now").label, "Party · near you · now")
        XCTAssertEqual(p("free food today").label, "Free food · today")
    }
}
