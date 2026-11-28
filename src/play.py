from pydantic import BaseModel, ValidationError

class CallerInfo(BaseModel):
    name: str
    budget: int

for value in [50000, "50000", "fifty thousand"]:
    try:
        c = CallerInfo(name="Ramesh", budget=value)
        print(repr(value), "->", repr(c.budget))
    except ValidationError as e:
        print(repr(value), "-> ERROR:", e.errors()[0]["msg"])