"""Two shapes of data: what the AI model returns (Raw*), and what the app works with after checking it."""
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Pay = Literal["any", "upi", "credit_card", "debit_card", "cash_on_delivery", "emi", "wallet"]
Timing = Literal["now", "later", "unclear"]
Box = list[int]


class Raw(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RawAmount(Raw):
    value: Optional[float] = Field(None, description="The number only, no currency sign. null if it isn't readable")
    text: str = Field("", description="The exact words on the screenshot around the number, including its label")
    box_2d: Optional[Box] = Field(None, description="[ymin, xmin, ymax, xmax] of the number, scaled 0-1000")


class RawProduct(Raw):
    title: str = ""
    brand: Optional[str] = None
    model: Optional[str] = Field(None, description="Model name or number, without brand, colour or storage")
    storage: Optional[str] = None
    ram: Optional[str] = None
    size: Optional[str] = None
    colour: Optional[str] = None


class RawFee(Raw):
    label: str
    amount: RawAmount
    pay: Pay = Field("any", description="any, unless the fee is only for one way of paying")


class RawOffer(Raw):
    label: str = Field(description="Short name, for example 'SBI credit card offer'")
    kind: Literal["discount", "coupon", "exchange"] = "discount"
    amount: Optional[RawAmount] = Field(None, description="Money off. null if the offer only gives a percentage")
    percent: Optional[float] = None
    cap: Optional[float] = Field(None, description="Largest saving allowed for a percentage offer")
    min_spend: Optional[float] = None
    pay: Pay = "any"
    bank: Optional[str] = Field(None, description="Bank or card name, for example 'SBI' or 'Flipkart Axis'")
    timing: Timing = Field("now", description="now = off the price today, later = cashback, unclear = can't tell")
    up_to: bool = Field(False, description="true if the page says 'up to'")
    text: str = Field("", description="The offer exactly as written")


class RawShot(Raw):
    shop: str = "Unknown shop"
    currency: str = Field("INR", description="ISO code, for example INR, USD, EUR")
    product: RawProduct = RawProduct()
    price: RawAmount = Field(default_factory=RawAmount, description="The selling price now, never the crossed-out one")
    delivery: Optional[RawAmount] = Field(None, description="Delivery charge. value 0 if free. null if not shown")
    fees: list[RawFee] = []
    offers: list[RawOffer] = []


class RawReading(Raw):
    shots: list[RawShot]


# ---- after checking

class Amount(BaseModel):
    value: Optional[Decimal] = None
    text: str = Field("", max_length=400)
    box: Optional[list[float]] = Field(None, max_length=4)       # left, top, right, bottom as fractions of the picture
    status: Literal["confirmed", "check", "you"] = "check"
    why: str = Field("", max_length=200)


class Fee(BaseModel):
    label: str = Field(max_length=120)
    amount: Amount
    pay: Pay = "any"


class Offer(BaseModel):
    label: str = Field(max_length=160)
    kind: Literal["discount", "coupon", "exchange"] = "discount"
    amount: Optional[Amount] = None
    percent: Optional[Decimal] = None
    cap: Optional[Decimal] = None
    min_spend: Optional[Decimal] = None
    pay: Pay = "any"
    bank: Optional[str] = Field(None, max_length=60)
    timing: Timing = "now"
    up_to: bool = False
    text: str = Field("", max_length=400)


class Shot(BaseModel):
    shop: str = Field(max_length=60)
    currency: str = Field(max_length=3)
    product: RawProduct
    price: Amount
    delivery: Optional[Amount] = None
    fees: list[Fee] = Field(default=[], max_length=10)
    offers: list[Offer] = Field(default=[], max_length=40)


class Match(BaseModel):
    verdict: Literal["same", "colour", "unsure", "different"]
    reasons: list[str] = []


class Line(BaseModel):
    label: str
    value: Decimal
    status: str
    ref: str              # which amount on the screenshot this came from, for example "0.offers.2"


class Total(BaseModel):
    shot: int
    total: Optional[Decimal]
    lines: list[Line] = []
    later: list[Line] = []          # cashback: shown, never taken off today's price
    skipped: list[str] = []         # offers that were not used, and why
    notes: list[str] = []
    sure: bool = False


class Row(BaseModel):
    key: str
    label: str
    totals: list[Total]
    winner: Optional[int] = None
    saving: Optional[Decimal] = None
    message: str = ""


class Result(BaseModel):
    shots: list[Shot]
    match: Match
    rows: list[Row]
    reader: str = ""
    learned: int = 0
