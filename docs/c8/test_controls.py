import unittest
from evaluate import predict


class Controls(unittest.TestCase):
    def test_revised(self):
        for text, label in [
            ("Placement only Application |deadline: 9 July 2027", "review"),
            ("Offer |deadline 9 July 2027", "none"),
            (
                "Applications |close on 12 April 2027. Salary depending on experience",
                "2027-04-12",
            ),
            ("Applications |close on 12 April except for Bristol", "review"),
            (
                "Opening and |closing date Applications open 1 May and close on 9 June",
                "06-09",
            ),
            ("Opening and |closing date Applications open 1 May", "none"),
            ("There is no |closing date", "no_fixed"),
            ("There is no |deadline. We recruit on a rolling basis.", "rolling"),
            ("Application |deadline 31 February 2027", "review"),
            ("Minimum |2.1 in physics", "grade"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(predict(text, "revised"), label)
