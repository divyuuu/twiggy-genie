from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cities import CITY_CENTRES
from app.core.config import settings
from app.core.errors import AppError
from app.guardrails.normalise import normalise_allergens, normalise_city, normalise_diet
from app.models import Profile, User
from app.services.auth import create_token
from app.services.eta import Point, distance_km
from app.services.geocoding import geocode
from app.services.schemas import EvalUserIn, ProfileIn


async def get_profile(session: AsyncSession, user: User) -> Profile:
    """Without a profile we do not know the diet or allergies, so nothing else may run."""
    profile = await session.get(Profile, user.id)
    if profile is None:
        raise AppError(
            "PROFILE_INCOMPLETE",
            "This account has no diet, allergen and address details yet.",
            "Complete the profile first.",
        )
    return profile


async def save_profile(session: AsyncSession, user: User, data: ProfileIn) -> Profile:
    values = {
        "diet": normalise_diet(data.diet),
        "allergens": normalise_allergens(data.allergens),
        "budget": data.budget,
        "city": normalise_city(data.city),
        "area": data.area,
        "pincode": data.pincode,
        "address": data.address,
    }
    old = await session.get(Profile, user.id)
    await session.commit()  # Give the connection back: geocoding can take seconds.

    (lat, lng), source = await _locate(user, old, values, data.coordinates)
    values |= {"lat": lat, "lng": lng, "location_source": source}
    # One statement, so two first saves at the same time cannot collide.
    await session.execute(
        insert(Profile)
        .values(user_id=user.id, **values)
        .on_conflict_do_update(index_elements=[Profile.user_id], set_=values)
    )
    await session.commit()
    return await session.get_one(Profile, user.id, populate_existing=True)


async def _locate(
    user: User, old: Profile | None, new: dict, browser: Point | None
) -> tuple[Point, str]:
    """Choose the user's coordinates and say where they came from."""
    centre = CITY_CENTRES[new["city"]]
    if user.is_test:
        return centre, "city_centre"

    if browser:
        point, source = browser, "browser"
    elif (
        old
        and old.location_source != "city_centre"
        and all(getattr(old, field) == new[field] for field in ("city", "area", "pincode"))
    ):
        return (old.lat, old.lng), old.location_source
    else:
        point, source = await geocode(new["area"], new["city"], new["pincode"]), "geocoded"

    if point and distance_km(point, centre) <= settings.max_km_from_city_centre:
        return point, source
    return centre, "city_centre"


async def create_eval_user(session: AsyncSession, data: EvalUserIn) -> str:
    """A fresh user for each call, always at the city centre. Returns its token."""
    city = normalise_city(data.city)
    lat, lng = CITY_CENTRES[city]
    profile = Profile(
        diet=normalise_diet(data.diet),
        allergens=normalise_allergens(data.allergens or []),
        budget=data.budget,
        city=city,
        lat=lat,
        lng=lng,
        location_source="city_centre",
    )
    user = User(is_test=True)
    session.add(user)
    await session.flush()  # Assigns user.id.
    profile.user_id = user.id
    session.add(profile)
    await session.commit()
    return create_token(user.id)
