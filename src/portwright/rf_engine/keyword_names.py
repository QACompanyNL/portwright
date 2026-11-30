"""Which SeleniumLibrary keyword a call means, compared as Robot Framework does.

Shared by every pass that looks at calls, so they cannot disagree: a spelling
one of them misses used to leave a call unconverted without a mark.
"""

from .keyword_mappings import KEYWORD_MAPPINGS, UNSUPPORTED_KEYWORDS
from .user_keywords import UserKeywords

#: Expanded or consumed by the transformer itself, so in neither table.
SPECIAL_KEYWORDS = ("Open Browser", "Select Frame", "Unselect Frame")


def normalize_keyword(name: str) -> str:
    """Case, spaces and underscores do not matter in a keyword name."""
    return name.lower().replace(" ", "").replace("_", "")


_KNOWN = (*KEYWORD_MAPPINGS, *UNSUPPORTED_KEYWORDS, *SPECIAL_KEYWORDS)
_EXACT = frozenset(_KNOWN)
#: Later entries win: "Execute Javascript" (the real name) over the mapping's
#: "Execute JavaScript", which is only meant when written exactly so.
_BY_NORMALIZED = {normalize_keyword(name): name for name in _KNOWN}


class KeywordNames:
    """Resolves the calls of one file."""

    def __init__(
        self,
        user_keywords: UserKeywords | None = None,
        library_alias: str | None = None,
    ) -> None:
        self._user_keywords = user_keywords or UserKeywords()
        self._prefixes = {"seleniumlibrary", "selenium"}
        if library_alias:
            self._prefixes.add(normalize_keyword(library_alias))

    def split_prefix(self, name: str) -> tuple[bool, str]:
        """Whether the call names the library explicitly, and the bare keyword."""
        prefix, dot, bare = name.strip().rpartition(".")
        if dot and normalize_keyword(prefix) in self._prefixes:
            return True, bare.strip()
        return False, name.strip()

    def resolve(self, name: str) -> str | None:
        """The SeleniumLibrary keyword this call means, spelled as in our tables.

        ``None`` when it is not a SeleniumLibrary keyword we know, or when the
        suite has its own keyword of that name.
        """
        explicit, bare = self.split_prefix(name)
        if not explicit and self._user_keywords.shadows(name):
            return None
        if bare in _EXACT:
            return bare
        return _BY_NORMALIZED.get(normalize_keyword(bare))
