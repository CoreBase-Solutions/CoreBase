"""Optional Projects bridges. Sibling module imports stay in this outer layer."""

from collections.abc import Sequence
from uuid import UUID

from corebase_core import PolicyService, get_settings, tenant_session
from corebase_projects import RelatedRecord


class DeploymentProjectReferences:
    def __init__(self, modules: Sequence[str]):
        self.modules = set(modules)

    async def resolve(
        self, kind: str, reference_id: UUID, tenant_id: UUID, policy: PolicyService
    ) -> RelatedRecord | None:
        if kind == "deal" and "crm" in self.modules:
            policy.require("corebase.crm.deal.read")
            from corebase_crm import CrmDealService

            async with tenant_session(get_settings(), tenant_id, commit=False) as session:
                row = await CrmDealService(session).get_deal(reference_id)
            if row:
                return RelatedRecord(
                    title=str(row["title"]),
                    url=f"/app/crm/Deals%20%2F%20Pipeline?record={reference_id}",
                )
        if kind == "ticket" and "helpdesk" in self.modules:
            policy.require("corebase.helpdesk.ticket.read")
            from corebase_helpdesk import HelpdeskTicketService, TicketNotFoundError

            try:
                async with tenant_session(get_settings(), tenant_id, commit=False) as session:
                    ticket = await HelpdeskTicketService(session).get_ticket(
                        tenant_id=tenant_id, ticket_id=reference_id
                    )
                    return RelatedRecord(
                        title=ticket.title, url=f"/app/helpdesk/Tickets?record={reference_id}"
                    )
            except TicketNotFoundError:
                return None
        return None
