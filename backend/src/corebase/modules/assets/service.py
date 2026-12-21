"""Fixed Assets services: AZ Tax Code Art. 114 (7/20/25%) & IFRS straight-line parallel engine."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.audit import AuditService
from corebase.core.errors import ConflictError, NotFoundError
from corebase.core.hooks import emit_hook
from corebase.core.models import Company
from corebase.core.money import MONEY_SCALE, parse_exact_decimal, quantize_currency
from corebase.core.policy import Actor, PolicyService
from corebase.modules.assets.models import DepreciationEntry, FixedAsset
from corebase.modules.assets.schemas import DepreciationRunIn, FixedAssetCreate

ART114_RATES: dict[str, Decimal] = {
    "buildings_7": Decimal("7.00"),
    "machinery_20": Decimal("20.00"),
    "vehicles_25": Decimal("25.00"),
    "computers_25": Decimal("25.00"),
    "other_10": Decimal("10.00"),
}


async def list_assets(
    session: AsyncSession, actor: Actor, *, company_id: UUID | None = None
) -> list[FixedAsset]:
    allowed = await PolicyService.allowed_company_ids(
        session, actor, "accounting.entry.read", company_id=company_id
    )
    filters: list[ColumnElement[bool]] = []
    if allowed is not None:
        filters.append(FixedAsset.company_id.in_(allowed))
    return list(
        (
            await session.scalars(
                select(FixedAsset).where(*filters).order_by(FixedAsset.asset_code.asc())
            )
        ).all()
    )


async def create_asset(session: AsyncSession, actor: Actor, data: FixedAssetCreate) -> FixedAsset:
    await PolicyService.require(
        session, actor, "accounting.entry.draft", company_id=data.company_id
    )
    if await session.get(Company, data.company_id) is None:
        raise NotFoundError("Company not found.")

    cost = quantize_currency(parse_exact_decimal(data.acquisition_cost), data.currency)
    salvage = quantize_currency(parse_exact_decimal(data.salvage_value), data.currency)
    if salvage >= cost:
        raise ConflictError("Salvage value must be strictly less than acquisition cost.")

    tax_rate = ART114_RATES.get(data.category, Decimal("20.00"))
    asset = FixedAsset(
        tenant_id=actor.tenant_id,
        company_id=data.company_id,
        asset_code=data.asset_code.upper(),
        name=data.name,
        category=data.category,
        acquisition_date=data.acquisition_date,
        acquisition_cost=cost,
        salvage_value=salvage,
        useful_life_months=data.useful_life_months,
        tax_rate_percent=tax_rate,
        ifrs_accum_dep=Decimal("0").quantize(MONEY_SCALE),
        ifrs_nbv=cost,
        tax_accum_dep=Decimal("0").quantize(MONEY_SCALE),
        tax_nbv=cost,
        currency=data.currency,
        status="active",
    )
    session.add(asset)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError(f"Asset code '{asset.asset_code}' already exists.") from exc
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="assets.asset.created",
        resource_type="fixed_asset",
        resource_id=asset.id,
        payload={"code": asset.asset_code, "cost": format(cost, "f"), "tax_rate": str(tax_rate)},
    )
    await session.commit()
    return asset


async def run_monthly_depreciation(
    session: AsyncSession, actor: Actor, data: DepreciationRunIn
) -> tuple[list[DepreciationEntry], Decimal, Decimal]:
    """Post parallel IFRS straight-line & AZ Tax Art. 114 monthly depreciation + Auto-GL hook."""
    await PolicyService.require(session, actor, "accounting.entry.post", company_id=data.company_id)
    assets = list(
        (
            await session.scalars(
                select(FixedAsset)
                .where(FixedAsset.company_id == data.company_id, FixedAsset.status == "active")
                .with_for_update()
            )
        ).all()
    )
    existing_ids = set(
        (
            await session.scalars(
                select(DepreciationEntry.asset_id).where(
                    DepreciationEntry.company_id == data.company_id,
                    DepreciationEntry.year == data.year,
                    DepreciationEntry.month == data.month,
                )
            )
        ).all()
    )

    entries: list[DepreciationEntry] = []
    tot_ifrs = Decimal("0")
    tot_tax = Decimal("0")

    for asset in assets:
        if asset.id in existing_ids:
            continue
        depreciable = max(Decimal("0"), asset.acquisition_cost - asset.salvage_value)
        monthly_ifrs = quantize_currency(
            depreciable / Decimal(max(1, asset.useful_life_months)), asset.currency
        )
        max_ifrs_rem = max(Decimal("0"), asset.ifrs_nbv - asset.salvage_value)
        ifrs_amt = min(monthly_ifrs, max_ifrs_rem)

        # AZ Tax Code Art. 114 declining balance (annual rate / 12 applied to current tax NBV)
        monthly_tax = quantize_currency(
            asset.tax_nbv * asset.tax_rate_percent / Decimal("1200"), asset.currency
        )
        tax_amt = min(monthly_tax, asset.tax_nbv)
        if ifrs_amt <= 0 and tax_amt <= 0:
            continue

        asset.ifrs_accum_dep = quantize_currency(asset.ifrs_accum_dep + ifrs_amt, asset.currency)
        asset.ifrs_nbv = quantize_currency(asset.ifrs_nbv - ifrs_amt, asset.currency)
        asset.tax_accum_dep = quantize_currency(asset.tax_accum_dep + tax_amt, asset.currency)
        asset.tax_nbv = quantize_currency(asset.tax_nbv - tax_amt, asset.currency)

        entry = DepreciationEntry(
            tenant_id=actor.tenant_id,
            company_id=data.company_id,
            asset_id=asset.id,
            year=data.year,
            month=data.month,
            ifrs_amount=ifrs_amt,
            tax_amount=tax_amt,
            ifrs_nbv_after=asset.ifrs_nbv,
            tax_nbv_after=asset.tax_nbv,
            created_by=actor.user_id,
        )
        session.add(entry)
        entries.append(entry)
        tot_ifrs += ifrs_amt
        tot_tax += tax_amt

    tot_ifrs = quantize_currency(tot_ifrs, "AZN").quantize(MONEY_SCALE)
    tot_tax = quantize_currency(tot_tax, "AZN").quantize(MONEY_SCALE)
    await session.flush()

    if entries:
        _, last_day = calendar.monthrange(data.year, data.month)
        AuditService.record(
            session,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="assets.depreciation.posted",
            resource_type="depreciation_run",
            resource_id=f"{data.company_id}:{data.year}-{data.month:02d}",
            payload={
                "count": len(entries),
                "total_ifrs": format(tot_ifrs, "f"),
                "total_tax": format(tot_tax, "f"),
            },
        )
        await emit_hook(
            "assets.depreciation.posted",
            session,
            actor,
            {
                "company_id": data.company_id,
                "year": data.year,
                "month": data.month,
                "entry_date": date(data.year, data.month, last_day),
                "total_ifrs": tot_ifrs,
                "currency": "AZN",
            },
        )
    await session.commit()
    return entries, tot_ifrs, tot_tax


async def dispose_asset(session: AsyncSession, actor: Actor, asset_id: UUID) -> FixedAsset:
    asset = await session.scalar(
        select(FixedAsset).where(FixedAsset.id == asset_id).with_for_update()
    )
    if asset is None:
        raise NotFoundError("Fixed asset not found.")
    await PolicyService.require(
        session, actor, "accounting.entry.post", company_id=asset.company_id
    )
    if asset.status == "disposed":
        return asset
    asset.status = "disposed"
    asset.disposal_date = datetime.now(UTC).date()
    AuditService.record(
        session,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="assets.asset.disposed",
        resource_type="fixed_asset",
        resource_id=asset.id,
        payload={"ifrs_nbv": format(asset.ifrs_nbv, "f"), "tax_nbv": format(asset.tax_nbv, "f")},
    )
    await session.commit()
    return asset
