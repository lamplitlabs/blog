import json
import random
import unittest

from pii_swap import StreamRestorer, Swap

KNOWN = {"PERSON": ["Anna Keller", "Jonas Weber"], "EMAIL": ["anna@example.com"]}


class SwapTest(unittest.TestCase):
    def test_round_trip_and_same_value_same_stand_in(self):
        s = Swap(KNOWN)
        hidden = s.hide("Anna Keller asked Jonas Weber. Anna Keller: anna@example.com")
        self.assertEqual(hidden, "<PERSON_1> asked <PERSON_2>. <PERSON_1>: <EMAIL_1>")
        self.assertEqual(s.restore(hidden), "Anna Keller asked Jonas Weber. Anna Keller: anna@example.com")

    def test_stand_in_typed_by_the_sender_is_not_filled_in(self):
        s = Swap(KNOWN)
        text = "I am Anna Keller. Who is <PERSON_2>?"
        self.assertEqual(s.restore(s.hide(text)), text)

    def test_ten_is_not_one_and_a_zero(self):
        s = Swap({"PERSON": [f"Name{chr(65 + i)}" for i in range(10)]}, style="{kind}_{n}")
        self.assertEqual(s.restore(s.hide("NameJ")), "NameJ")

    def test_whole_words_only(self):
        self.assertEqual(Swap({"PERSON": ["Mark"]}).hide("Mark's Market, Mark."), "<PERSON_1>'s Market, <PERSON_1>.")

    def test_quotes_survive_json(self):
        s = Swap({"PERSON": ['Maya "May" Ortiz']})
        answer = json.dumps({"name": s.hide('Maya "May" Ortiz')})
        self.assertEqual(s.restore_json(json.loads(answer)), {"name": 'Maya "May" Ortiz'})
        with self.assertRaises(ValueError):
            json.loads(s.restore(answer))

    def test_any_chunking_gives_the_whole_text_result(self):
        table = {"<P_1>": "Anna", "<P_10>": "Jo", "Clara": "Anna", "Clara Brandt": "Anna Keller"}
        whole = Swap({})
        whole.values = table
        rng = random.Random(1)
        parts = ["<P_1>", "<P_10>", "<P_", "Clara", " Brandt", "Cla", "<", ">", " ", "x"]
        for _ in range(5000):
            text = "".join(rng.choices(parts, k=12))
            r, out, i = StreamRestorer(table), "", 0
            while i < len(text):
                n = rng.randint(1, 7)
                out += r.feed(text[i:i + n])
                i += n
            self.assertEqual(out + r.close(), whole.restore(text))


if __name__ == "__main__":
    unittest.main()
