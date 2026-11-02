"""The DATA dictionary is the wire/storage format, without BE field renaming."""
from typing import Annotated, Literal

from pydantic import Field, field_validator

from api.catalog_models import PageInfo
from api.models import ApiModel
from parsing.error_dictionary import ErrorDictionary

NonEmpty = Annotated[str, Field(min_length=1)]
DictionaryStatus = Literal['draft', 'validated', 'approved']


class ErrorDictionaryWrite(ApiModel):
    dictionary: ErrorDictionary

    @field_validator('dictionary', mode='before')
    @classmethod
    def strict_dictionary(cls, value):
        return ErrorDictionary.model_validate(value, strict=True)


class ErrorDictionaryRecord(ApiModel):
    dictionary_version: NonEmpty
    dictionary: ErrorDictionary


class ErrorDictionarySummary(ApiModel):
    dictionary_version: NonEmpty
    name: NonEmpty
    version: int = Field(ge=1)
    status: DictionaryStatus


class ErrorDictionaryPage(ApiModel):
    items: list[ErrorDictionarySummary]
    page: PageInfo
