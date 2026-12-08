"""Hourly Ireland grid figures from the EirGrid 15-minute feed."""

__all__ = ["recommend_mode"]


def __getattr__(name: str):
    if name == "recommend_mode":
        from eirgrid.recommend import recommend_mode

        return recommend_mode
    raise AttributeError(name)
