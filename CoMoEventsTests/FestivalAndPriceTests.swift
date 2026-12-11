import XCTest
@testable import CoMoEvents

final class FestivalTests: XCTestCase {
    private var cal: Calendar { var c = Calendar(identifier: .gregorian); c.timeZone = TimeZone(identifier: "America/Chicago")!; return c }
    private func day(_ y: Int, _ m: Int, _ d: Int, _ h: Int = 12) -> Date { cal.date(from: DateComponents(year: y, month: m, day: d, hour: h))! }

    func testChristmasSeason() {
        XCTAssertEqual(Festival.active(on: day(2026, 12, 11), cal: cal), .christmas)
        XCTAssertEqual(Festival.active(on: day(2026, 12, 1), cal: cal), .christmas)
        XCTAssertEqual(Festival.active(on: day(2026, 12, 26), cal: cal), .christmas)
        XCTAssertNil(Festival.active(on: day(2026, 12, 28), cal: cal))
        XCTAssertNil(Festival.active(on: day(2026, 11, 30), cal: cal))
    }
    func testNewYearSpansTheYearEnd() {
        XCTAssertEqual(Festival.active(on: day(2026, 12, 31), cal: cal), .newYear)
        XCTAssertEqual(Festival.active(on: day(2027, 1, 1), cal: cal), .newYear)
        XCTAssertNil(Festival.active(on: day(2027, 1, 3), cal: cal))
    }
    func testHalloweenAndThanksgiving() {
        XCTAssertEqual(Festival.active(on: day(2027, 10, 31), cal: cal), .halloween)
        XCTAssertEqual(Festival.active(on: day(2027, 11, 25), cal: cal), .thanksgiving)   // 4th Thursday 2027
        XCTAssertEqual(Festival.active(on: day(2026, 11, 26), cal: cal), .thanksgiving)   // 4th Thursday 2026
        XCTAssertNil(Festival.active(on: day(2026, 11, 28), cal: cal))
    }
    func testDiwali() {
        XCTAssertEqual(Festival.active(on: day(2027, 10, 29), cal: cal), .diwali)
        XCTAssertEqual(Festival.active(on: day(2028, 10, 17), cal: cal), .diwali)
    }
    func testEid() {
        // Eid al-Fitr 2027 ≈ Mar 9-10, Eid al-Adha 2027 ≈ May 16-17 (Umm al-Qura)
        let fitr = Festival.eid((10, 1), year: 2027, cal: cal)!
        XCTAssertEqual(cal.component(.month, from: fitr), 3)
        XCTAssertTrue((8...11).contains(cal.component(.day, from: fitr)))
        let adha = Festival.eid((12, 10), year: 2027, cal: cal)!
        XCTAssertEqual(cal.component(.month, from: adha), 5)
        XCTAssertTrue((15...18).contains(cal.component(.day, from: adha)))
        XCTAssertEqual(Festival.active(on: fitr, cal: cal), .eidAlFitr)
    }
    func testOrdinaryDay() { XCTAssertNil(Festival.active(on: day(2027, 2, 10), cal: cal)) }
}

final class PriceTests: XCTestCase {
    func testRanges() {
        XCTAssertEqual(Event.priceRange(0, 0), "Free")
        XCTAssertEqual(Event.priceRange(10, 10), "$10")
        XCTAssertEqual(Event.priceRange(10, 15), "$10–15".replacingOccurrences(of: "15", with: "$15"))
        XCTAssertEqual(Event.priceRange(0, 20), "Free–$20")
        XCTAssertEqual(Event.priceRange(12.5, 12.5), "$12.50")
    }
    func testUsualText() {
        XCTAssertEqual(VenuePrice(n: 5, free: 0, lo: 5, hi: 10).usualText, "Usually $5–$10")
        XCTAssertEqual(VenuePrice(n: 6, free: 5, lo: nil, hi: nil).usualText, "Usually free")
        XCTAssertNil(VenuePrice(n: 1, free: 0, lo: 5, hi: 5).usualText)
    }
    func testVenueKey() {
        XCTAssertEqual(VenueInfoStore.key("The Blue Note"), "blue note")
        XCTAssertEqual(VenueInfoStore.key("Harpo’s Bar & Grill"), "harpos bar & grill")
    }
}
