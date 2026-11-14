"""Projects & Tasks: independent module tables and tenant-scoped references."""

from alembic import op

revision = "0015_projects"
down_revision = "0014_customer_imports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE projects_projects (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
            name varchar(200) NOT NULL CHECK (length(trim(name)) > 0),
            description varchar(5000) NOT NULL DEFAULT '',
            status varchar(20) NOT NULL DEFAULT 'active' CHECK (status IN
            ('active','on_hold','completed')),
            owner_user_id uuid, customer_party_id uuid,
            version integer NOT NULL DEFAULT 1,
            request_id uuid, request_hash varchar(64), UNIQUE (tenant_id, request_id),
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz
            NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            FOREIGN KEY (tenant_id, owner_user_id) REFERENCES users(tenant_id, id),
            FOREIGN KEY (tenant_id, customer_party_id) REFERENCES parties(tenant_id, id)
        );
        CREATE TABLE projects_tasks (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
            project_id uuid NOT NULL,
            title varchar(300) NOT NULL CHECK (length(trim(title)) > 0),
            description varchar(5000) NOT NULL DEFAULT '',
            status varchar(20) NOT NULL DEFAULT 'todo' CHECK (status IN
            ('todo','in_progress','done')),
            priority varchar(20) NOT NULL DEFAULT 'medium' CHECK (priority IN
            ('low','medium','high','urgent')),
            assignee_user_id uuid, due_date date, version integer NOT NULL DEFAULT 1,
            request_id uuid, request_hash varchar(64), UNIQUE (tenant_id, request_id),
            created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz
            NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            FOREIGN KEY (tenant_id, project_id) REFERENCES projects_projects(tenant_id, id),
            FOREIGN KEY (tenant_id, assignee_user_id) REFERENCES users(tenant_id, id)
        );
            CREATE INDEX ix_projects_tasks_board ON projects_tasks(tenant_id,
            project_id, status, created_at, id);
            CREATE INDEX ix_projects_tasks_assignee ON projects_tasks(tenant_id,
            assignee_user_id, due_date, id);
        CREATE TABLE projects_comments (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
            task_id uuid NOT NULL,
            author_user_id uuid NOT NULL, body varchar(5000) NOT NULL CHECK
            (length(trim(body)) > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, task_id) REFERENCES projects_tasks(tenant_id, id),
            FOREIGN KEY (tenant_id, author_user_id) REFERENCES users(tenant_id, id)
        );
            CREATE INDEX ix_projects_comments_task ON projects_comments(tenant_id,
            task_id, created_at, id);
        CREATE TABLE projects_links (
            id uuid PRIMARY KEY, tenant_id uuid NOT NULL REFERENCES tenants(id),
            task_id uuid NOT NULL,
            kind varchar(20) NOT NULL CHECK (kind IN ('deal','ticket')), reference_id uuid NOT NULL,
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, task_id) REFERENCES projects_tasks(tenant_id, id),
            UNIQUE (tenant_id, task_id, kind, reference_id)
        );
    """)
    for table in ("projects_projects", "projects_tasks", "projects_comments", "projects_links"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant_scope ON {table}
            USING (tenant_id = NULLIF(current_setting('corebase.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('corebase.tenant_id',
            true), '')::uuid)""")
    op.execute("GRANT SELECT, INSERT, UPDATE ON projects_projects, projects_tasks TO corebase_app")
    op.execute("GRANT SELECT, INSERT ON projects_comments TO corebase_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON projects_links TO corebase_app")


def downgrade() -> None:
    raise NotImplementedError("Projects migrations are forward-only")
