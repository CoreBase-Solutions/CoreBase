"""Primitives shared by explicit order-to-stock adapters."""

from decimal import Decimal, localcontext
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from corebase_inventory.catalog import InventoryCatalogService


class StockHandoffBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    warehouse_id: UUID


class StockHandoffOut(BaseModel):
    id: UUID
    number: str
    status: str


async def lock_handoff(session: AsyncSession, document_id: UUID) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": str(document_id)},
    )


async def stock_lines(session: AsyncSession, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not 1 <= len(lines) <= 200:
        raise HTTPException(409, "The order must contain 1 to 200 item lines.")
    products = await InventoryCatalogService(session).active_products_by_code(
        sorted({line["product_code"] for line in lines})
    )
    quantities: dict[UUID, Decimal] = {}
    with localcontext() as context:
        context.prec = 28  # Up to 200 quantities of NUMERIC(20,6).
        for line in lines:
            code = line["product_code"]
            product = products.get(code)
            if product is None:
                raise HTTPException(409, f"Set up an active Inventory product with code {code}.")
            if product["unit_of_measure"] != line["unit_of_measure"]:
                raise HTTPException(
                    409, f"The Inventory stock unit for {code} must match the order unit."
                )
            product_id = UUID(product["id"])
            quantities[product_id] = quantities.get(product_id, Decimal(0)) + Decimal(
                line["quantity"]
            )
    return [
        {"product_id": product_id, "quantity": quantity}
        for product_id, quantity in quantities.items()
    ]
