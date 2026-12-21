"""Faza 3: HR Core, Staffing Table, Timesheets & 2026-2028 AZ Payroll schema (Forced RLS).

Revision ID: 20261221_0014
Revises: 20261221_0013
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "20261221_0014"
down_revision = "20261221_0013"
branch_labels = None
depends_on = None

HR_TABLES = (
    "hr_departments",
    "hr_positions",
    "hr_employees",
    "hr_timesheets",
    "hr_payroll_runs",
    "hr_payroll_lines",
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE hr_departments (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            code VARCHAR(32) NOT NULL,
            name VARCHAR(200) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_hr_dept_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_hr_dept_company_code UNIQUE (tenant_id, company_id, code),
            CONSTRAINT fk_hr_dept_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE hr_positions (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            department_id UUID NULL,
            code VARCHAR(32) NOT NULL,
            title VARCHAR(200) NOT NULL,
            fte_units NUMERIC(6, 2) NOT NULL DEFAULT 1.00,
            base_salary NUMERIC(20, 6) NOT NULL DEFAULT 0,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_hr_pos_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_hr_pos_company_code UNIQUE (tenant_id, company_id, code),
            CONSTRAINT ck_hr_pos_fte CHECK (fte_units > 0 AND fte_units <= 100),
            CONSTRAINT ck_hr_pos_salary CHECK (base_salary >= 0),
            CONSTRAINT fk_hr_pos_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_hr_pos_dept FOREIGN KEY (tenant_id, department_id)
                REFERENCES hr_departments(tenant_id, id) ON DELETE SET NULL (department_id)
        );

        CREATE TABLE hr_employees (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            department_id UUID NULL,
            position_id UUID NULL,
            employee_code VARCHAR(32) NOT NULL,
            full_name VARCHAR(200) NOT NULL,
            fin_code VARCHAR(16) NULL,
            id_card_number VARCHAR(64) NULL,
            ssn_number VARCHAR(64) NULL,
            bank_iban VARCHAR(64) NULL,
            email VARCHAR(254) NULL,
            phone VARCHAR(64) NULL,
            address VARCHAR(300) NULL,
            sector VARCHAR(24) NOT NULL DEFAULT 'private_non_oil',
            tax_exemption_azn NUMERIC(20, 6) NOT NULL DEFAULT 0,
            fte NUMERIC(6, 2) NOT NULL DEFAULT 1.00,
            gross_salary NUMERIC(20, 6) NOT NULL DEFAULT 0,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            contract_type VARCHAR(24) NOT NULL DEFAULT 'indefinite',
            work_place_type VARCHAR(16) NOT NULL DEFAULT 'primary',
            hire_date DATE NOT NULL,
            termination_date DATE NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'active',
            version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_hr_emp_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_hr_emp_company_code UNIQUE (tenant_id, company_id, employee_code),
            CONSTRAINT ck_hr_emp_sector CHECK (sector IN ('private_non_oil', 'state_oil')),
            CONSTRAINT ck_hr_emp_contract CHECK (contract_type IN ('indefinite', 'fixed_term')),
            CONSTRAINT ck_hr_emp_workplace CHECK (work_place_type IN ('primary', 'secondary')),
            CONSTRAINT ck_hr_emp_status CHECK (status IN ('active', 'on_leave', 'terminated')),
            CONSTRAINT ck_hr_emp_salary CHECK (gross_salary >= 0),
            CONSTRAINT ck_hr_emp_fte CHECK (fte > 0 AND fte <= 2),
            CONSTRAINT fk_hr_emp_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_hr_emp_dept FOREIGN KEY (tenant_id, department_id)
                REFERENCES hr_departments(tenant_id, id) ON DELETE SET NULL (department_id),
            CONSTRAINT fk_hr_emp_pos FOREIGN KEY (tenant_id, position_id)
                REFERENCES hr_positions(tenant_id, id) ON DELETE SET NULL (position_id)
        );
        CREATE INDEX ix_hr_employees_company_status ON hr_employees (tenant_id, company_id, status);

        CREATE TABLE hr_timesheets (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            employee_id UUID NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            work_days_norm INTEGER NOT NULL DEFAULT 22,
            worked_days INTEGER NOT NULL DEFAULT 22,
            overtime_hours NUMERIC(10, 2) NOT NULL DEFAULT 0,
            vacation_days INTEGER NOT NULL DEFAULT 0,
            sick_days_employer INTEGER NOT NULL DEFAULT 0,
            sick_days_dsmf INTEGER NOT NULL DEFAULT 0,
            unpaid_leave_days INTEGER NOT NULL DEFAULT 0,
            bonus_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            deduction_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            notes TEXT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_hr_ts_emp_ym UNIQUE (tenant_id, employee_id, year, month),
            CONSTRAINT ck_hr_ts_month CHECK (month >= 1 AND month <= 12),
            CONSTRAINT fk_hr_ts_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_hr_ts_emp FOREIGN KEY (tenant_id, employee_id)
                REFERENCES hr_employees(tenant_id, id) ON DELETE CASCADE
        );

        CREATE TABLE hr_payroll_runs (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            company_id UUID NOT NULL,
            run_number VARCHAR(48) NOT NULL,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL,
            pay_date DATE NOT NULL,
            currency VARCHAR(3) NOT NULL DEFAULT 'AZN',
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            total_gross NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_income_tax NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_dsmf_emp NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_dsmf_er NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_its_emp NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_its_er NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_isi_emp NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_isi_er NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_net NUMERIC(20, 6) NOT NULL DEFAULT 0,
            total_employer_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            created_by UUID NOT NULL,
            approved_by UUID NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_hr_prun_tenant_id UNIQUE (tenant_id, id),
            CONSTRAINT uq_hr_prun_company_ym UNIQUE (tenant_id, company_id, year, month),
            CONSTRAINT ck_hr_prun_status CHECK (status IN ('draft', 'approved', 'paid')),
            CONSTRAINT fk_hr_prun_company FOREIGN KEY (tenant_id, company_id)
                REFERENCES companies(tenant_id, id) ON DELETE RESTRICT
        );

        CREATE TABLE hr_payroll_lines (
            id UUID PRIMARY KEY,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
            run_id UUID NOT NULL,
            employee_id UUID NOT NULL,
            employee_name VARCHAR(200) NOT NULL,
            fin_code VARCHAR(16) NULL,
            sector VARCHAR(24) NOT NULL DEFAULT 'private_non_oil',
            base_gross NUMERIC(20, 6) NOT NULL DEFAULT 0,
            prorated_gross NUMERIC(20, 6) NOT NULL DEFAULT 0,
            bonus_amount NUMERIC(20, 6) NOT NULL DEFAULT 0,
            vacation_pay NUMERIC(20, 6) NOT NULL DEFAULT 0,
            sick_pay_employer NUMERIC(20, 6) NOT NULL DEFAULT 0,
            gross_total NUMERIC(20, 6) NOT NULL DEFAULT 0,
            income_tax NUMERIC(20, 6) NOT NULL DEFAULT 0,
            dsmf_employee NUMERIC(20, 6) NOT NULL DEFAULT 0,
            dsmf_employer NUMERIC(20, 6) NOT NULL DEFAULT 0,
            its_employee NUMERIC(20, 6) NOT NULL DEFAULT 0,
            its_employer NUMERIC(20, 6) NOT NULL DEFAULT 0,
            isi_employee NUMERIC(20, 6) NOT NULL DEFAULT 0,
            isi_employer NUMERIC(20, 6) NOT NULL DEFAULT 0,
            other_deductions NUMERIC(20, 6) NOT NULL DEFAULT 0,
            net_salary NUMERIC(20, 6) NOT NULL DEFAULT 0,
            employer_total_cost NUMERIC(20, 6) NOT NULL DEFAULT 0,
            applied_tax_year INTEGER NOT NULL DEFAULT 2026,
            tax_rule_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
            CONSTRAINT fk_hr_pline_run FOREIGN KEY (tenant_id, run_id)
                REFERENCES hr_payroll_runs(tenant_id, id) ON DELETE CASCADE,
            CONSTRAINT fk_hr_pline_emp FOREIGN KEY (tenant_id, employee_id)
                REFERENCES hr_employees(tenant_id, id) ON DELETE RESTRICT
        );
        CREATE INDEX ix_hr_plines_run ON hr_payroll_lines (tenant_id, run_id);
        """
    )

    for tbl in HR_TABLES:
        op.execute(
            f"""
            ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;
            CREATE POLICY tenant_isolation_{tbl} ON {tbl}
                USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {tbl} TO corebase_app;
            """
        )


def downgrade() -> None:
    for tbl in reversed(HR_TABLES):
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")
