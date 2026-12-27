from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Start(Input):
    awb: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    tms_api_key: SecretStr

    @field_validator("tms_api_key")
    @classmethod
    def check_key(cls, value):
        key = value.get_secret_value()
        if not key or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("Invalid key")
        return value


class Turn(Input):
    text: str = Field(min_length=1, max_length=2000)


class Reply(BaseModel):
    text: str


class Replies(BaseModel):
    messages: list[Reply]


class Started(Replies):
    conversation_id: str
