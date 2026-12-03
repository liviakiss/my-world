from functools import lru_cache

from app.catalogue.base import CatalogueAdapter, ReleaseChecker
from app.catalogue.http import create_client
from app.catalogue.igdb import IgdbAdapter
from app.catalogue.open_library import OpenLibraryAdapter
from app.catalogue.tmdb import TmdbAdapter
from app.config import settings
from app.models import DataSource, MediaType


class Catalogue:
    def __init__(self, adapters: dict[MediaType, CatalogueAdapter]) -> None:
        self._adapters = adapters

    def adapter_for(self, media_type: MediaType) -> CatalogueAdapter | None:
        return self._adapters.get(media_type)


@lru_cache
def get_catalogue() -> Catalogue:
    client = create_client(settings.catalogue_user_agent)
    open_library = OpenLibraryAdapter(client)
    adapters: dict[MediaType, CatalogueAdapter] = {
        MediaType.BOOK: open_library,
        MediaType.MANGA: open_library,
    }
    if settings.tmdb_api_token is not None:
        tmdb = TmdbAdapter(client, settings.tmdb_api_token.get_secret_value())
        adapters.update({MediaType.MOVIE: tmdb, MediaType.TV: tmdb, MediaType.ANIME: tmdb})
    if settings.igdb_client_id and settings.igdb_client_secret is not None:
        adapters[MediaType.GAME] = IgdbAdapter(
            client, settings.igdb_client_id, settings.igdb_client_secret.get_secret_value()
        )
    return Catalogue(adapters)


def get_release_checkers() -> dict[DataSource, ReleaseChecker]:
    if settings.tmdb_api_token is None:
        return {}
    client = create_client(settings.catalogue_user_agent)
    return {DataSource.TMDB: TmdbAdapter(client, settings.tmdb_api_token.get_secret_value())}
