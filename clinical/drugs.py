"""Turn a prescription description into its generic drug name."""
import re

SALTS = {
    "hydrochloride", "hydrocholoride", "sodium", "potassium", "sulfate", "succinate", "maleate",
    "acetate", "propionate", "bitartrate", "hydrobromide", "monohydrate", "acid", "macrocrystals",
    "modified", "porcine", "bromide",
}
# Here the second word is part of the drug itself.
KEEP_WHOLE = {
    "sodium chloride", "calcium carbonate", "ferrous sulfate", "zoledronic acid", "alendronic acid",
}
LEADING_PACK = re.compile(r"^(?:NDA\d+\s+)?(?:Abuse-Deterrent\s+)?(?:[\d.]+\s*(?:ML|HR|ACTUAT)\s+)?", re.I)


def _ingredient(text):
    text = re.sub(r"\[.*?\]", "", text)
    text = LEADING_PACK.sub("", text.strip())
    text = re.split(r"\s+\d", text, maxsplit=1)[0]          # cut at the strength, e.g. " 500 MG"
    name = " ".join(text.lower().split())
    if name in KEEP_WHOLE:
        return name
    words = name.split()
    while len(words) > 1 and words[-1] in SALTS:
        words.pop()
    return " ".join(words)


def generic_name(code, description, brands):
    """'24 HR Metformin hydrochloride 500 MG ... Tablet' -> 'metformin'. Mixtures use ' / '."""
    if code in brands:
        return brands[code]
    parts = re.split(r"\s+/\s+|(?<=[a-z])/(?=[A-Z])", description)
    return " / ".join(sorted({p for p in map(_ingredient, parts) if p})) or "unknown"
