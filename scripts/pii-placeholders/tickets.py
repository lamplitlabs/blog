"""Invented delivery tickets with known answers, and the ways to hide the people in them.

Phone numbers are from ranges reserved for fiction; mail addresses use example domains.
"""
import hashlib
import random

from pii_swap import Swap

FIRST = ("Anna Jonas Priya Mateo Aylin Oliver Chloe Tomasz Ngozi Hiroshi Fatima Lukas Sofia Daniel Ingrid Rahul "
         "Elena Samuel Yara Pavel Hannah Omar Greta Diego Mei Viktor Nadia Callum Leila Bruno").split()
LAST = ("Keller Weber Raman Alvarez Demir Hughes Martin Nowak Okafor Tanaka Haddad Fischer Rossi Cohen Larsen Mehta "
        "Petrova Wright Costa Novak Schmidt Farouk Lindgren Romero Chen Orlov Haas Murray Karimi Silva").split()
FAKE_FIRST = "Clara Felix Marta Simon Julia Robert".split()
FAKE_LAST = "Brandt Moreau Jensen Carter Lopez Winter".split()
ITEMS = ["a desk lamp", "two office chairs", "a coffee grinder", "a pair of boots", "a bookshelf", "a phone case"]

INTRO = ["My parcel with {item} never reached me.", "I ordered {item} and the box did not arrive at my door.",
         "The tracking page says {item} was delivered, but not to me."]
NEIGHBOUR = ["The driver left it with {neighbour}, who lives downstairs.", "It turns out {neighbour} next door signed for it.",
             "According to the card in my letterbox, {neighbour} accepted it."]
AGENT = ["Last week {agent} from your team promised me a refund of the shipping fee.",
         "I already spoke to {agent} at your help desk, who promised to refund the shipping fee.",
         "{agent} from support told me on Monday that the shipping fee would be refunded."]
CONTACT = ["Please call me on {phone} or write to {email}.", "You can reach me at {email} or by phone on {phone}."]


def phone(rng):
    return rng.choice([f"+44 20 7946 0{rng.randint(100, 999)}", f"+1 212 555 01{rng.randint(10, 99)}",
                       f"+49 30 23125 {rng.randint(100, 999)}"])


def ticket(i):
    rng = random.Random(f"ticket-{i}")
    people = [f"{a} {b}" for a, b in zip(rng.sample(FIRST, 3), rng.sample(LAST, 3))]
    customer, neighbour, agent = people
    facts = dict(customer=customer, neighbour=neighbour, agent=agent, phone=phone(rng),
                 email=customer.lower().replace(" ", ".") + rng.choice(["@example.com", "@example.org"]))
    body = [rng.choice(NEIGHBOUR), rng.choice(AGENT)]
    rng.shuffle(body)
    lines = [rng.choice(INTRO).replace("{item}", rng.choice(ITEMS)), *body, rng.choice(CONTACT)]
    text = "Hello,\n" + " ".join(lines).format(**facts) + f"\nRegards,\n{customer}"
    return facts, text


def fake(kind, n):
    i = n - 1
    if kind == "PERSON":
        return f"{FAKE_FIRST[i]} {FAKE_LAST[i]}"
    if kind == "FIRST":
        return FAKE_FIRST[i]
    if kind == "LAST":
        return FAKE_LAST[i]
    return {"EMAIL": "clara.brandt@example.net", "PHONE": "+33 1 99 00 12 34"}[kind]


class ByFunction(Swap):
    """Swap with stand-ins from a function instead of a format string."""

    def __init__(self, known, make):
        class Style:
            @staticmethod
            def format(kind, n):
                return make(kind, n)
        super().__init__(known, Style)


def known(facts, parts=False):
    people = [facts["customer"], facts["neighbour"], facts["agent"]]
    out = {"PERSON": people, "EMAIL": [facts["email"]], "PHONE": [facts["phone"]]}
    if parts:
        out["FIRST"] = [p.split()[0] for p in people]
        out["LAST"] = [p.split()[1] for p in people]
    return out


def swap_for(style, facts, seed=0):
    if style in ("tag", "tag-no-note"):
        return Swap(known(facts))
    if style == "tag in text order":  # so that PERSON_1 is not always the customer
        k, text = known(facts), ticket(seed)[1]
        return Swap({**k, "PERSON": sorted(k["PERSON"], key=text.index)})
    if style == "random id":
        return ByFunction(known(facts), lambda kind, n: f"{kind}_" + hashlib.sha256(f"{seed}{kind}{n}".encode()).hexdigest()[:12])
    if style == "random tag":
        return ByFunction(known(facts), lambda kind, n: f"<{kind}_" + hashlib.sha256(f"{seed}{kind}{n}".encode()).hexdigest()[:12] + ">")
    if style == "fake":
        return ByFunction(known(facts), fake)
    if style == "fake+parts":
        return ByFunction(known(facts, parts=True), fake)
    raise ValueError(style)


class TypeOnly:
    """<PERSON> for everybody: what a plain redactor writes. Restoring can only guess the first value."""

    def __init__(self, facts):
        self.known = known(facts)
        self.values = {f"<{k}>": v[0] for k, v in self.known.items()}

    def hide(self, text):
        for kind, values in self.known.items():
            for v in values:
                text = text.replace(v, f"<{kind}>")
        return text

    def restore(self, text):
        for k, v in self.values.items():
            text = text.replace(k, v)
        return text


def make(style, facts, seed=0):
    return TypeOnly(facts) if style == "type only" else None if style == "raw" else swap_for(style, facts, seed)
