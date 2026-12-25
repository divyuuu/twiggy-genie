from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentProfile, Session
from app.services import catalogue
from app.services.schemas import Menu, SearchFilters, SearchResult

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("")
async def search(
    filters: Annotated[SearchFilters, Query()], profile: CurrentProfile, session: Session
) -> SearchResult:
    return await catalogue.search_restaurants(session, profile, filters)


@router.get("/{restaurant_id}/menu")
async def menu(restaurant_id: str, profile: CurrentProfile, session: Session) -> Menu:
    return await catalogue.get_menu(session, profile, restaurant_id)
