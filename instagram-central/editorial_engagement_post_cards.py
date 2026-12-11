"""Static editorial card for posts whose carousel products are known.

The product list of a carousel is editorial metadata, not something the
Meta Insights API returns. It is keyed by the post shortcode taken from
the publication record's own permalink, so it only ever attaches to the
exact post it describes. Any other post gets no product list.
"""
import re

_SHORTCODE = re.compile(r"^https://(?:www\.)?instagram\.com/p/([A-Za-z0-9_-]+)/?$")

# Porta Beck carousel, published 10/12/2026, https://www.instagram.com/p/DgyIALVDDwC/
# 02 is a 12-gauge shotgun shell (cartucho de espingarda calibre 12),
# not a video-game cartridge.
_CARDS = {
    "DgyIALVDDwC": {
        "products": [
            ("01", "Bender", ""),
            ("02", "Cartucho 12", "cartucho de espingarda calibre 12"),
            ("03", "Disco Voador", ""),
            ("04", "Homer Capeta", ""),
            ("05", "Caneta Posca", ""),
        ],
    },
}


def shortcode(permalink):
    """Shortcode of an instagram.com/p/ permalink, or None."""
    if not isinstance(permalink, str):
        return None
    found = _SHORTCODE.match(permalink.strip())
    return found.group(1) if found else None


def products_for(permalink):
    """Product list for the post at this permalink, or () when unknown."""
    code = shortcode(permalink)
    if code is None:
        return ()
    card = _CARDS.get(code)
    return tuple(card["products"]) if card else ()
