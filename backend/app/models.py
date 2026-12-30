from pydantic import BaseModel, ConfigDict


class Raw(BaseModel):
    """What an AI model returns. Extra fields are ignored."""
    model_config = ConfigDict(extra="ignore")
