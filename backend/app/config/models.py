from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class Coordinates(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Event(BaseModel):
    model_config = ConfigDict(extra="allow")
    name_en: str
    name_ta: str
    venue: str
    venue_geo: Coordinates


class Organiser(BaseModel):
    label_en: str
    label_ta: str
    name_en: str
    name_ta: str
    short_name: str
    affiliate: str
    legal_name: str
    logo: str
    logo_alt_en: str
    logo_alt_ta: str
    instagram_label: str
    instagram_url: HttpUrl
    whatsapp_channel_url: HttpUrl


class Contact(BaseModel):
    name_en: str
    name_ta: str
    phone: str = Field(pattern=r"^\+[1-9]\d{7,14}$")
    display_phone: str

    @model_validator(mode="after")
    def matching_display(self):
        if self.display_phone.replace(" ", "") != self.phone:
            raise ValueError("Display phone must match the E.164 phone.")
        return self


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid")
    geojson: str
    gpx: str
    distance_m: float = Field(gt=0)
    elevation_gain_m: float = Field(ge=0)
    start_finish: Coordinates
    water_km: list[float]
    direction: str

    @model_validator(mode="after")
    def water_on_course(self):
        if any(not 0 < distance < self.distance_m / 1000 for distance in self.water_km):
            raise ValueError("Water stations must lie within the course distance.")
        return self


class Medal(BaseModel):
    title_en: str
    title_ta: str
    image: str
    fallback: str
    alt_en: str
    alt_ta: str
    caption_en: str
    caption_ta: str
    disclaimer: str


class EventConfig(BaseModel):
    event: Event
    organiser: Organiser
    contacts: list[Contact] = Field(min_length=1)
    routes: dict[str, Route]
    medal: Medal
    categories: list[dict]
    registration: dict
    demo: dict

    def check_assets(self, public_root: Path):
        root = public_root.resolve()
        paths = [self.organiser.logo, self.medal.image, self.medal.fallback]
        for route in self.routes.values():
            paths.extend([route.geojson, route.gpx])
        for asset in paths:
            if not asset.startswith("/"):
                raise ValueError("Assets must use root-relative paths.")
            path = (root / asset.lstrip("/")).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError(f"Missing or invalid public asset: {asset}")

    def public(self):
        return self.model_dump(mode="json", exclude={"demo"})