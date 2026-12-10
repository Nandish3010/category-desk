"""Compass growth: synthetic pet-care data, pure-Python growth maths, tools' service layer, REST, console data."""


class GrowthDataNotLoaded(Exception):
    """The active category pack has no growth dataset (brands, SKUs, assets, customers) yet."""


NOT_LOADED_MESSAGE = ("Growth data is not loaded for this category pack, so growth plans, asset ROI, ad sales and customer "
                      "campaigns are not available. Say so plainly; do not invent a plan and do not use another category's data.")
