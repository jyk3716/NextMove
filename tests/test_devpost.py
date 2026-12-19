import unittest

from service import linked, notice

URL = "https://example-2027.devpost.com/"
MAIN = """Deadline: Jan 11, 2027 @ 8:00am PST
AI Hackathon
Join hackathon
Who can participate
Above legal age of majority in country of residence
All countries/territories, excluding standard exceptions
View full rules
Online | Public"""

RULES = """3. Eligibility
The Hackathon IS open to: Individuals who are at least the age of majority where they reside as of the time of entry ("Eligible Individuals").
One can enter on an individual basis.
The Hackathon IS NOT open to: residents of North Korea.
4. Entry"""


def parse(main=MAIN, rules=RULES):
    lead = dict(site="dev", url=URL, title="AI Hackathon", org="Example", source="listing", official=False)
    rows, _ = linked.enrich([lead], [], rendered={URL: main, URL+"rules": rules})
    row = rows[0]
    card = notice.extract(row)
    return linked.inspect(row, card) if row["official"] else card


class DevpostTests(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(linked.routes(URL), [URL, URL+"rules"])
        for bad in (URL+"rules", URL+"?a=b", "https://example.devpost.com.evil.org/",
                    "https://user@hack.devpost.com/", "https://api.devpost.com/", "http://hack.devpost.com"):
            self.assertFalse(linked.routes(bad))

    def test_student_submission_with_pacific_clock(self):
        from datetime import datetime
        main = MAIN.split("\n", 1)[1].replace("Above legal age of majority in country of residence",
                "Ages 13+ only Students only Companies/professional organizations excluded from participation")
        main += "\nJan 31, 2027 (11:45 PM PT): Submissions due.\nUp to $2,500 for a team of 4"
        rules = ("Join hackathon\nOpen to students aged 13 and up, anywhere in the world. Teams of 1 to 4. "
                 "Submissions are accepted Jan 25, 2027 to Jan 31, 2027 at 11:45 PM PT.")
        card = parse(main, rules)
        self.assertEqual((card["zone"], card["until"]), ("PT", "2027-01-31"))
        self.assertFalse(card["fields"]["deadline"])
        self.assertEqual(linked.registration_date(card, datetime(2027, 1, 31, 16, 59)), "2027-01-30")
        self.assertEqual(linked.registration_date(card, datetime(2027, 1, 31, 17)), "2027-01-31")
        for extra in ("Registration ends Jan 20", "Must be a team of 4", "High school students only",
                      "Jan 30, 2027 (11:45 PM PT): Submissions due."):
            self.assertFalse(parse(main+"\n"+extra, rules).get("verified"), extra)
        for conflict in ("", rules.replace("11:45", "11:40"), rules.replace("31,", "32,"),
                         rules.replace("Teams of 1", "Teams of 2"), rules+" South Korea excluded"):
            self.assertFalse(parse(main, conflict).get("verified"))

    def test_clock(self):
        self.assertEqual(parse()["fields"]["deadline"], "2027-01-12T01:00")
        self.assertEqual(linked.devpost_deadline("Deadline: Dec 31, 2026 @ 12:00pm EST"), "2027-01-01T02:00")
        self.assertEqual(linked.devpost_deadline("Deadline: Jul 1, 2026 @ 12:00am PDT"), "2026-07-01T16:00")
        self.assertIsNone(linked.devpost_deadline(MAIN + "\nDeadline: TBD"))

    def test_exceptions(self):
        for rules in ("", RULES.replace("North Korea", "South Korea"), RULES.replace("individual basis", "organization basis")):
            self.assertFalse(parse(rules=rules).get("verified"))
        for main in [MAIN.replace("Public", "Private"), MAIN.replace("Online", "In person"),
                     MAIN.replace("PST", "PT"), MAIN+"\nStudents only", MAIN+"\nRegistration deadline: tomorrow"]:
            self.assertFalse(parse(main=main).get("verified"))
        self.assertTrue(parse(main=MAIN+"\nSubmissions closed")["closed"])

    def test_future_award_and_student_only(self):
        main = MAIN.replace("Above legal age of majority in country of residence",
                            "Ages 13+ only Students only Companies/professional organizations excluded from participation")
        rules = ("Join hackathon\nCollege students may compete individually. "
                 "Only one team per person. Projects must be new.")
        card = parse(main+"\nJan 28: Winners announced", rules)
        self.assertFalse(card["closed"])
        self.assertEqual(card["fields"]["study_options"], "student,expected")
        self.assertFalse(parse(main, rules.replace("college", "other").replace("College", "Other")).get("verified"))

    def test_country_exclusion_and_offset(self):
        scoped = MAIN.replace("All countries/territories, excluding standard exceptions",
                              "Specific countries/territories excluded\nKorea Democratic People's Republic of")
        self.assertTrue(parse(scoped).get("verified"))
        self.assertFalse(parse(scoped+"\nSouth Korea", RULES.replace("North Korea", "Korea, Republic of")).get("verified"))
        main = "January 18, 2027 at 4:00 PM CST"
        rules = main + ". Entries must be submitted through Devpost by 4:00 PM CST on January 18, 2027."
        self.assertIsNone(linked._student_deadline(main, rules))
        rules += " 1:00 PM CST / 7:00 PM UTC"
        self.assertEqual(linked._student_deadline(main, rules)[0], "2027-01-19T07:00")
        self.assertIsNone(linked._student_deadline(main, rules + " Registration closes earlier."))
