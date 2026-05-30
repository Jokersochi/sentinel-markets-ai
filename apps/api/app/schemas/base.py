"""Base schema classes."""

from pydantic import BaseModel

__all__ = [
    "BaseSchema",
]


class BaseSchema(BaseModel):
    """Base schema with config."""

    model_config = {"populate_by_name": True}
