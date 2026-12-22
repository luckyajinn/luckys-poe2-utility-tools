"""One module per tool. Each view draws its dock tile summary and its flyout."""

from .exchange import ExchangeView
from .logbook import LogbookView
from .price import PriceView
from .ritual import RitualView

__all__ = ["ExchangeView", "LogbookView", "PriceView", "RitualView"]
