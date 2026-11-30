"""Registered calls. Model text is never executable code."""
from dataclasses import dataclass
import inspect
import json
from jsonschema import Draft202012Validator

@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    function: object

    def __post_init__(self):
        Draft202012Validator.check_schema(self.schema)
        self.validator=Draft202012Validator(self.schema)

    async def call(self, arguments):
        json.dumps(arguments,allow_nan=False)
        self.validator.validate(arguments)
        result=self.function(**arguments)
        if inspect.isawaitable(result):result=await result
        json.dumps(result,allow_nan=False)
        return result
