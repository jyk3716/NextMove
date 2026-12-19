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
