import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Scene:
    title: str
    body: str
    narration: str
    accent: tuple[int, int, int]


@dataclass(frozen=True)
class Lesson:
    slug: str
    canonical_query: str
    scenes: tuple[Scene, ...]


LESSONS = {
    "ph-scale": Lesson(
        "ph-scale",
        "How does the pH scale work?",
        (
            Scene(
                "The pH scale",
                "A measure of hydrogen ion concentration",
                "The pH scale tells us how acidic or basic a water based solution is.",
                (52, 211, 153),
            ),
            Scene(
                "7 is neutral",
                "Acidic 0-6  |  Neutral 7  |  Basic 8-14",
                "Pure water is neutral at pH seven. Lower values are acidic, while higher values are basic.",
                (56, 189, 248),
            ),
            Scene(
                "It is logarithmic",
                "1 pH step = 10 times change in H+",
                "The scale is logarithmic. A solution at pH three has ten times more hydrogen ions than one at pH four.",
                (251, 146, 60),
            ),
            Scene(
                "A useful comparison",
                "Lemon juice ~2   Water ~7   Soap ~10",
                "Everyday examples make the scale concrete: lemon juice is acidic, water is neutral, and soap is basic.",
                (244, 114, 182),
            ),
        ),
    ),
    "covalent-bonds": Lesson(
        "covalent-bonds",
        "Why do atoms form covalent bonds?",
        (
            Scene(
                "Covalent bonds",
                "Atoms share pairs of electrons",
                "Atoms form covalent bonds by sharing one or more pairs of electrons.",
                (167, 139, 250),
            ),
            Scene(
                "A lower-energy state",
                "Sharing can fill outer electron shells",
                "Sharing lets each atom reach a more stable, lower energy electron arrangement.",
                (52, 211, 153),
            ),
            Scene(
                "Hydrogen example",
                "H .  +  . H   becomes   H : H",
                "Two hydrogen atoms each contribute one electron. The shared pair attracts both nuclei and holds the molecule together.",
                (56, 189, 248),
            ),
            Scene(
                "Bond strength",
                "Breaking a bond requires energy",
                "The balance of attractions and repulsions sets the bond length and strength. Breaking that bond requires energy.",
                (251, 146, 60),
            ),
        ),
    ),
    "ionic-vs-covalent": Lesson(
        "ionic-vs-covalent",
        "What is the difference between ionic and covalent bonding?",
        (
            Scene(
                "Two ways atoms bond",
                "Ionic: transfer   |   Covalent: share",
                "Ionic and covalent bonds differ mainly in what happens to valence electrons.",
                (56, 189, 248),
            ),
            Scene(
                "Ionic bonding",
                "Electron transfer creates + and - ions",
                "In ionic bonding, electrons transfer between atoms. Oppositely charged ions then attract, as in sodium chloride.",
                (251, 146, 60),
            ),
            Scene(
                "Covalent bonding",
                "Shared electron pairs connect atoms",
                "In covalent bonding, atoms share electron pairs, forming molecules such as water.",
                (167, 139, 250),
            ),
            Scene(
                "Typical properties",
                "Ionic: lattices, high melting   |   Covalent: molecules",
                "Ionic compounds often form crystal lattices and conduct when molten. Molecular covalent substances often melt at lower temperatures.",
                (52, 211, 153),
            ),
        ),
    ),
}


def resolve_lesson(query: str) -> Lesson | None:
    normalized = " ".join(query.lower().strip().rstrip("?.!").split())
    tokens = set(re.findall(r"[a-z0-9]+", normalized))
    if {"ph", "scale"}.issubset(tokens):
        return LESSONS["ph-scale"]
    comparison_terms = {"compare", "comparison", "difference", "versus", "vs"}
    bond_terms = {"bond", "bonds", "bonding"}
    if {"ionic", "covalent"}.issubset(tokens) and tokens.intersection(
        comparison_terms | bond_terms
    ):
        return LESSONS["ionic-vs-covalent"]
    intent_terms = {"explain", "form", "formed", "formation", "forms", "how", "why"}
    if (
        "covalent" in tokens
        and tokens.intersection(bond_terms)
        and tokens.intersection(intent_terms)
    ):
        return LESSONS["covalent-bonds"]
    return None
