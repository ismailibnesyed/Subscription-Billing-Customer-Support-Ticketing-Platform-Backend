# ----------------------------------------------------------------------
# app/routers/search.py
# Purpose: Tenant-scoped global search across customers, invoices, tickets, and organizations.
# ----------------------------------------------------------------------

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.enums import Role
from app.models import Customer, Invoice, Organization, Ticket, User

router = APIRouter(tags=["search"])


class SearchResultItem(BaseModel):
    id: str
    type: str
    title: str
    sub: str
    to: str


class SearchResponse(BaseModel):
    items: list[SearchResultItem]


@router.get("/search", response_model=SearchResponse)
def global_search(
    q: str = Query(..., min_length=1, max_length=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Fast, tenant-scoped global search for the navbar command bar."""
    term = q.strip()
    if not term:
        return {"items": []}
    pattern = f"%{term}%"
    items: list[SearchResultItem] = []

    if user.role == Role.SUPER_ADMIN:
        orgs = db.scalars(
            select(Organization)
            .where(Organization.name.ilike(pattern))
            .order_by(Organization.id.desc())
            .limit(6)
        ).all()
        for org in orgs:
            items.append(
                SearchResultItem(
                    id=f"org-{org.id}",
                    type="Organization",
                    title=org.name,
                    sub=f"Status: {org.status.value}",
                    to="/organizations",
                )
            )
        return {"items": items}

    org_id = user.organization_id
    is_customer = user.role == Role.CUSTOMER
    customer_id = user.customer_profile.id if (is_customer and user.customer_profile) else None

    if not is_customer:
        customers = db.scalars(
            select(Customer)
            .join(User, Customer.user_id == User.id)
            .options(joinedload(Customer.user))
            .where(
                Customer.organization_id == org_id,
                or_(
                    User.full_name.ilike(pattern),
                    User.email.ilike(pattern),
                    Customer.company_name.ilike(pattern),
                ),
            )
            .limit(3)
        ).all()
        for c in customers:
            items.append(
                SearchResultItem(
                    id=f"c-{c.id}",
                    type="Customer",
                    title=c.user.full_name if c.user else f"Customer #{c.id}",
                    sub=c.company_name or (c.user.email if c.user else ""),
                    to=f"/customers/{c.id}",
                )
            )

    inv_stmt = (
        select(Invoice)
        .where(
            Invoice.organization_id == org_id,
            Invoice.invoice_number.ilike(pattern),
        )
        .order_by(Invoice.id.desc())
        .limit(3)
    )
    if is_customer:
        if customer_id is None:
            inv_stmt = None
        else:
            inv_stmt = inv_stmt.where(Invoice.customer_id == customer_id)

    if inv_stmt is not None:
        for inv in db.scalars(inv_stmt).all():
            items.append(
                SearchResultItem(
                    id=f"i-{inv.id}",
                    type="Invoice",
                    title=inv.invoice_number,
                    sub=f"${inv.total} · {inv.status.value}",
                    to=f"/invoices/{inv.id}",
                )
            )

    tkt_stmt = (
        select(Ticket)
        .where(
            Ticket.organization_id == org_id,
            or_(
                Ticket.subject.ilike(pattern),
                cast(Ticket.id, String).ilike(pattern),
            ),
        )
        .order_by(Ticket.id.desc())
        .limit(3)
    )
    if is_customer:
        if customer_id is None:
            tkt_stmt = None
        else:
            tkt_stmt = tkt_stmt.where(Ticket.customer_id == customer_id)

    if tkt_stmt is not None:
        for t in db.scalars(tkt_stmt).all():
            items.append(
                SearchResultItem(
                    id=f"t-{t.id}",
                    type="Ticket",
                    title=f"#{t.id} {t.subject}",
                    sub=f"{t.priority.value} · {t.status.value}",
                    to=f"/tickets/{t.id}",
                )
            )

    return {"items": items[:8]}
