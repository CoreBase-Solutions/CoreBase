"""Country pack registry resolved dynamically by company ISO country_code."""

from __future__ import annotations

from corebase.core.errors import NotFoundError
from corebase.localization.az.pack import AzerbaijanPack
from corebase.localization.protocols import CountryPack
from corebase.localization.regional.packs import GeorgiaPack, KazakhstanPack, UzbekistanPack

_PACKS: dict[str, CountryPack] = {
    "AZ": AzerbaijanPack(),
    "GE": GeorgiaPack(),
    "UZ": UzbekistanPack(),
    "KZ": KazakhstanPack(),
}


def get_country_pack(country_code: str) -> CountryPack:
    code = country_code.strip().upper()
    pack = _PACKS.get(code)
    if pack is None:
        raise NotFoundError(f"No localization pack installed for country '{code}'.")
    return pack


def list_country_codes() -> list[str]:
    return sorted(_PACKS.keys())
