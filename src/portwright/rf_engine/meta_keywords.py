"""BuiltIn keywords that take another keyword name (plus its arguments) as
their own arguments.

Shared by the main transformer, which converts the nested keyword, and the
residue detector, which flags whatever the transformer couldn't reach. Kept in
its own module to avoid a circular import between the two.
"""

META_KEYWORDS_LOWER = frozenset(
    {
        "run keyword",
        "run keyword if",
        "run keyword unless",
        "run keyword and expect error",
        "run keyword and ignore error",
        "run keyword and return status",
        "run keyword and continue on failure",
        "wait until keyword succeeds",
        "repeat keyword",
        "register keyword to run on failure",
    }
)

#: Leading arguments each meta-keyword consumes before the nested keyword name
#: appears. Used only as a lower bound for the scan — the nested keyword is
#: identified by name lookup, not by counting, since several of these take a
#: variable number of leading arguments.
_MIN_LEADING_ARGS = {
    "run keyword": 0,
    "run keyword if": 1,
    "run keyword unless": 1,
    "run keyword and expect error": 1,
    "run keyword and ignore error": 0,
    "run keyword and return status": 0,
    "run keyword and continue on failure": 0,
    "wait until keyword succeeds": 2,
    "repeat keyword": 1,
    "register keyword to run on failure": 0,
}


def is_meta_keyword(keyword_lower: str) -> bool:
    """Does this keyword take another keyword as an argument?"""
    return keyword_lower in META_KEYWORDS_LOWER


def min_leading_args(keyword_lower: str) -> int:
    """How many arguments to skip before looking for the nested keyword name."""
    return _MIN_LEADING_ARGS.get(keyword_lower, 0)
