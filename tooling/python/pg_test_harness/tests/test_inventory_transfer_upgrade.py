"""Existing stock movements survive the transfer and count upgrades."""

from decimal import Decimal

import psycopg
import pytest
from alembic import command

from pg_test_harness import PG_BIN
from pg_test_harness.tests.test_migration_0010_proofs import (
    _alembic_cfg,
    _create_db_with_roles,
    _provision_into,
)

pytestmark = pytest.mark.skipif(PG_BIN is None, reason="real PostgreSQL required")


def test_transfer_upgrade_preserves_existing_stock(pg_cluster):
    pair = _create_db_with_roles(pg_cluster, "inventory_transfer_upgrade")
    config = _alembic_cfg(pair.migrator_dsn)
    command.upgrade(config, "0018_purchase_line_positions")
    tenant_id = _provision_into(pair)
    with psycopg.connect(pair.migrator_dsn) as connection:
        ledger = connection.execute(
            """
            WITH company AS (
                INSERT INTO companies (id, tenant_id, name)
                VALUES (gen_random_uuid(), %(tenant)s, 'Existing company') RETURNING id
            ), branch AS (
                INSERT INTO branches (id, tenant_id, company_id, name)
                SELECT gen_random_uuid(), %(tenant)s, id, 'Existing branch' FROM company
                RETURNING id, company_id
            ), warehouse AS (
                INSERT INTO inventory_warehouses (id, tenant_id, branch_id, company_id, code, name)
                SELECT gen_random_uuid(), %(tenant)s, id, company_id, 'MAIN', 'Main' FROM branch
                RETURNING id, company_id
            ), unit AS (
                INSERT INTO units_of_measure (id, tenant_id, code, dimension)
                VALUES (gen_random_uuid(), %(tenant)s, 'each', 'count') RETURNING id
            ), product AS (
                INSERT INTO inventory_products (id, tenant_id, code, name, unit_of_measure_id)
                SELECT gen_random_uuid(), %(tenant)s, 'PART', 'Part', id FROM unit RETURNING id
            ), receipt AS (
                INSERT INTO inventory_receipts
                    (id, tenant_id, warehouse_id, company_id, receipt_number, status, received_at)
                SELECT gen_random_uuid(), %(tenant)s, id, company_id,
                       'GRN-00000001', 'received', now()
                FROM warehouse RETURNING id, warehouse_id
            )
            INSERT INTO inventory_stock_ledger
                (id, tenant_id, warehouse_id, product_id, direction, quantity,
                 entry_kind, source_type, source_id, receipt_id)
            SELECT gen_random_uuid(), %(tenant)s, receipt.warehouse_id, product.id, 1, 1.234567,
                   'receipt', 'inventory.receipt', receipt.id, receipt.id
            FROM receipt CROSS JOIN product
            RETURNING id, source_id, warehouse_id, product_id
            """,
            {"tenant": tenant_id},
        ).fetchone()
        assert ledger is not None

    command.upgrade(config, "0019_inventory_transfers")

    with psycopg.connect(pair.app_dsn) as connection:
        connection.execute("SELECT set_config('corebase.tenant_id', %s, true)", (tenant_id,))
        assert connection.execute(
            "SELECT id, source_id, warehouse_id, product_id, quantity, transfer_id"
            " FROM inventory_stock_ledger WHERE id = %s",
            (ledger[0],),
        ).fetchone() == (*ledger, Decimal("1.234567"), None)
        assert connection.execute("SELECT count(*) FROM inventory_transfers").fetchone() == (0,)

    with psycopg.connect(pair.app_dsn) as connection:
        connection.execute("SELECT set_config('corebase.tenant_id', %s, true)", (tenant_id,))
        transferred = connection.execute(
            """
            WITH destination AS (
                INSERT INTO inventory_warehouses (id, tenant_id, branch_id, company_id, code, name)
                SELECT gen_random_uuid(), tenant_id, branch_id, company_id, 'SECOND', 'Second'
                FROM inventory_warehouses WHERE id = %(source)s RETURNING id, company_id
            ), transfer AS (
                INSERT INTO inventory_transfers
                    (id, tenant_id, company_id, source_warehouse_id,
                     destination_warehouse_id, transfer_number)
                SELECT gen_random_uuid(), %(tenant)s, company_id, %(source)s, id, 'TRF-00000001'
                FROM destination RETURNING id, source_warehouse_id, destination_warehouse_id
            )
            INSERT INTO inventory_stock_ledger
                (id, tenant_id, warehouse_id, product_id, direction, quantity,
                 entry_kind, source_type, source_id, transfer_id)
            SELECT gen_random_uuid(), %(tenant)s, moves.warehouse_id, %(product)s,
                   moves.direction, 0.234567, moves.kind, 'inventory.transfer', transfer.id,
                   transfer.id
            FROM transfer CROSS JOIN LATERAL (
                VALUES (source_warehouse_id, -1, 'transfer_out'),
                       (destination_warehouse_id, 1, 'transfer_in')
            ) AS moves(warehouse_id, direction, kind)
            RETURNING id, transfer_id, direction, quantity
            """,
            {"tenant": tenant_id, "source": ledger[2], "product": ledger[3]},
        ).fetchall()
        assert len(transferred) == 2

    command.upgrade(config, "0020_inventory_stock_counts")

    with psycopg.connect(pair.app_dsn) as connection:
        connection.execute("SELECT set_config('corebase.tenant_id', %s, true)", (tenant_id,))
        assert connection.execute(
            "SELECT id, transfer_id, direction, quantity FROM inventory_stock_ledger"
            " WHERE transfer_id = %s AND stock_count_id IS NULL ORDER BY direction",
            (transferred[0][1],),
        ).fetchall() == sorted(transferred, key=lambda row: row[2])
        assert connection.execute(
            "SELECT SUM(direction * quantity) FROM inventory_stock_ledger WHERE product_id = %s",
            (ledger[3],),
        ).fetchone() == (Decimal("1.234567"),)
        assert connection.execute("SELECT count(*) FROM inventory_stock_counts").fetchone() == (0,)
