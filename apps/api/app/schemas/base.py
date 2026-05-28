"""Base schema classes."""

from pydantic import BaseModel


class BaseSchema(BaseModel):
    """Base schema with config."""

    model_config = {"populate_by_name": True}
