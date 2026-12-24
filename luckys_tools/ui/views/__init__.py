"""One module per tool. Each view draws its dock tile summary and its flyout."""

from .breach import BreachView
from .exchange import ExchangeView
from .logbook import LogbookView
from .price import PriceView
from .ritual import RitualView

__all__ = ["BreachView", "ExchangeView", "LogbookView", "PriceView", "RitualView"]
