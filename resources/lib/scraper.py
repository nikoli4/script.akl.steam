# -*- coding: utf-8 -*-
#
# Advanced Kodi Launcher scraping engine for Steam.
#
# Copyright (c) Chrisism <crizizz@gmail.com>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; version 2 of the License.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU General Public License for more details.

# --- Python standard library ---
from __future__ import unicode_literals
from __future__ import division

import logging
import json
import re
import requests

from urllib.parse import quote_plus

# --- AKL packages ---
from akl import constants, settings
from akl.utils import io, net, kodi
from akl.scrapers import Scraper
from akl.api import ROMObj


# ------------------------------------------------------------------------------------------------
# SteamScraper online scraper (metadata and assets).
#
# ------------------------------------------------------------------------------------------------
class SteamScraper(Scraper):
    # --- Class variables ------------------------------------------------------------------------
    supported_metadata_list = [
        constants.META_TITLE_ID,
        constants.META_YEAR_ID,
        constants.META_GENRE_ID,
        constants.META_DEVELOPER_ID,
        constants.META_RATING_ID,
        constants.META_PLOT_ID,
        constants.META_TAGS_ID
    ]
    supported_asset_list = [
        constants.ASSET_BOXFRONT_ID,
        constants.ASSET_FANART_ID,
        constants.ASSET_BANNER_ID,
        constants.ASSET_SNAP_ID,
        constants.ASSET_TRAILER_ID
    ]

    URL_SearchAppByName = 'https://steamcommunity.com/actions/SearchApps/{}'
    URL_GameDetails = 'https://store.steampowered.com/api/appdetails?appids={}&cc=EE&l=english&v=1'

    # --- Constructor ----------------------------------------------------------------------------
    def __init__(self):
        self.logger = logging.getLogger(__name__)
            
        # --- Cached data ---
        self.cache_candidates = {}
        self.cache_metadata = {}
        self.cache_assets = {}
        self.all_asset_cache = {}
        self._prepared_artwork = None

        cache_dir = settings.getSettingAsFilePath('scraper_cache_dir')
        self.call_count = 0
                
        super(SteamScraper, self).__init__(cache_dir)
    
    # --- Base class abstract methods ------------------------------------------------------------
    def get_name(self):
        return 'Steam Scraper'

    def get_filename(self):
        return 'steam'

    def supports_disk_cache(self):
        return True

    def supports_search_string(self):
        return True

    def supports_metadata_ID(self, metadata_ID):
        return True if metadata_ID in SteamScraper.supported_metadata_list else False

    def supports_metadata(self):
        return True

    def supports_asset_ID(self, asset_ID):
        return True if asset_ID in SteamScraper.supported_asset_list else False

    def supports_assets(self):
        return True

    def check_before_scraping(self, status_dic):
        # API key is not used for scraping
        return
        # if self.api_key:
        #     self.logger.debug('Steam API key looks OK.')
        #     return
        # self.logger.error('Steam API key not configured.')
        # self.logger.error('Disabling Steam scraper.')
        # self.scraper_disabled = True
        # status_dic['status'] = False
        # status_dic['dialog'] = kodi.KODI_MESSAGE_DIALOG
        # status_dic['msg'] = (
        #     'AKL requires your Steam API key. '
        #     'Visit https://steamcommunity.com/dev/apikey for directions about how to get your key '
        #     'and introduce the API key in AKL addon settings.'
        # )

    def get_candidates(self, search_term, rom: ROMObj, platform, status_dic):
        # If the scraper is disabled return None and do not mark error in status_dic.
        # Candidate will not be introduced in the disk cache and will be scraped again.
        if self.scraper_disabled:
            self.logger.debug('Scraper disabled. Returning empty data for candidates.')
            return None

        # Prepare data for scraping.
        # --- Get candidates ---
        self.logger.debug(f'search_term         "{search_term}"')
        self.logger.debug(f'rom identifier      "{rom.get_identifier()}"')
        candidate_list = self._search_candidates(search_term, status_dic)
        if not status_dic['status']:
            return None

        return candidate_list
    
    # This function may be called many times in the ROM Scanner. All calls to this function
    # must be cached. See comments for this function in the Scraper abstract class.

    @staticmethod
    def _validated_game_details(json_data, candidate_id):
        if not isinstance(json_data, dict):
            return None

        entry = json_data.get(str(candidate_id))

        if not isinstance(entry, dict):
            return None

        if entry.get('success') is not True:
            return None

        data = entry.get('data')

        if not isinstance(data, dict) or not data:
            return None

        if 'steam_appid' in data:
            app_id = data['steam_appid']

            if type(app_id) not in (int, str):
                return None

            if str(app_id) != str(candidate_id):
                return None

        return data

    def _get_validated_game_details(self, status_dic):
        candidate_id = self.candidate['id']

        if self._check_disk_cache(
            Scraper.CACHE_METADATA, self.cache_key
        ):
            cached = self._retrieve_from_disk_cache(
                Scraper.CACHE_METADATA, self.cache_key
            )

            data = self._validated_game_details(
                cached, candidate_id
            )

            if data is not None:
                self.logger.debug(
                    'Validated Steam metadata cache hit'
                )
                return data

            self.logger.warning(
                'Discarding invalid Steam metadata cache entry'
            )

            self._delete_from_disk_cache(
                Scraper.CACHE_METADATA, self.cache_key
            )

        url = SteamScraper.URL_GameDetails.format(candidate_id)

        response = self._retrieve_URL_as_JSON(
            url, status_dic
        )

        if not status_dic['status']:
            return None

        data = self._validated_game_details(
            response, candidate_id
        )

        if data is None:
            self._handle_error(
                status_dic,
                'Steam returned invalid or unavailable game details.'
            )
            return None

        self._dump_json_debug(
            'Steam_get_metadata.json', response
        )

        self._update_disk_cache(
            Scraper.CACHE_METADATA,
            self.cache_key,
            response
        )

        return data

    def get_metadata(self, status_dic):
        # --- If scraper is disabled return immediately and silently ---
        if self.scraper_disabled:
            self.logger.debug('Scraper disabled. Returning empty data.')
            return self._new_gamedata_dic()

        candidate_id = self.candidate['id']

        online_data = self._get_validated_game_details(status_dic)
        if online_data is None:
            return None
        gamedata = self._new_gamedata_dic()
        gamedata['title'] = self._parse_metadata_title(online_data)
        gamedata['year'] = self._parse_metadata_year(online_data)
        gamedata['genre'] = self._parse_metadata_genres(online_data)
        gamedata['developer'] = self._parse_metadata_developer(online_data)
        gamedata['plot'] = self._parse_metadata_plot(online_data)
        gamedata['rating'] = self._parse_metadata_rating(online_data)
        gamedata['tags'] = self._parse_metadata_tags(online_data)

        self.logger.debug(f"Available metadata for the current scraped title: {json.dumps(gamedata)}")
        return gamedata
 
    # This function may be called many times in the ROM Scanner. All calls to this function
    # must be cached. See comments for this function in the Scraper abstract class.
    def get_assets(self, asset_info_id: str, status_dic):
        # --- If scraper is disabled return immediately and silently ---
        if self.scraper_disabled:
            self.logger.debug('Scraper disabled. Returning empty data.')
            return []

        candidate_id = self.candidate['id']
        self.logger.debug(f'Getting assets {asset_info_id} for candidate ID "{candidate_id}"')

        online_data = self._get_validated_game_details(status_dic)
        if online_data is None:
            return None
        assets_list = []

        if asset_info_id == constants.ASSET_BOXFRONT_ID:
            # Steam library artwork uses the application ID rather than
            # an artwork URL returned by the Store appdetails API.
            app_id = str(candidate_id)

            base_url = (
                'https://shared.fastly.steamstatic.com/'
                'store_item_assets/steam/apps/{}/'
            ).format(app_id)

            for filename, display_name in [
                ('library_600x900_2x.jpg', 'Steam Library Poster 2x'),
                ('library_600x900.jpg', 'Steam Library Poster')
            ]:
                image_url = base_url + filename

                try:
                    response = requests.head(
                        image_url,
                        timeout=5,
                        allow_redirects=True
                    )
                    try:
                        available = (
                            response.status_code == 200 and
                            response.headers.get('Content-Type', '').lower().startswith('image/')
                        )
                    finally:
                        response.close()
                except requests.RequestException as exc:
                    self.logger.warning(
                        'Steam poster availability check failed: {}'.format(exc)
                    )
                    continue

                if not available:
                    self.logger.debug(
                        'Steam poster unavailable: {}'.format(filename)
                    )
                    continue

                asset_data = self._new_assetdata_dic()
                asset_data['asset_ID'] = asset_info_id
                asset_data['display_name'] = display_name
                asset_data['url_thumb'] = image_url
                asset_data['url'] = image_url
                assets_list.append(asset_data)

        if asset_info_id == constants.ASSET_TRAILER_ID:
            if 'movies' not in online_data:
                return assets_list
            if len(online_data['movies']) == 0:
                return assets_list

            for movie in online_data['movies']:
                url = ''

                # Legacy Steam trailer formats.
                if movie.get('mp4'):
                    url = movie['mp4'].get('max', '')
                elif movie.get('webm'):
                    url = movie['webm'].get('max', '')

                # Modern Steam streaming formats.
                if not url:
                    url = movie.get('hls_h264', '')

                if not url:
                    url = movie.get('dash_h264', '')

                if not url:
                    self.logger.warning(
                        'No supported trailer URL for "{}"'.format(
                            movie.get('name', 'Unknown trailer')
                        )
                    )
                    continue

                asset_data = self._new_assetdata_dic()
                asset_data['asset_ID'] = asset_info_id
                asset_data['display_name'] = movie['name']
                asset_data['url_thumb'] = self._clean_url_slashes(movie['thumbnail'])
                asset_data['url'] = self._clean_url_slashes(url)
                assets_list.append(asset_data)

        if asset_info_id == constants.ASSET_SNAP_ID:
            if 'screenshots' not in online_data:
                return assets_list
            if len(online_data['screenshots']) == 0:
                return assets_list

            for screenshot in online_data['screenshots']:
                asset_data = self._new_assetdata_dic()
                asset_data['asset_ID'] = asset_info_id
                asset_data['display_name'] = f"screenshot #{screenshot['id']}"
                asset_data['url_thumb'] = self._clean_url_slashes(screenshot['path_thumbnail'])
                asset_data['url'] = self._clean_url_slashes(screenshot['path_full'])
                assets_list.append(asset_data)

        if asset_info_id == constants.ASSET_BANNER_ID:
            if 'header_image' not in online_data:
                return assets_list
            asset_data = self._new_assetdata_dic()
            asset_data['asset_ID'] = asset_info_id
            asset_data['display_name'] = "Header image"
            asset_data['url_thumb'] = self._clean_url_slashes(online_data["header_image"])
            asset_data['url'] = self._clean_url_slashes(online_data["header_image"])
            assets_list.append(asset_data)

        if asset_info_id == constants.ASSET_FANART_ID:
            if 'background_raw' not in online_data:
                return assets_list
            asset_data = self._new_assetdata_dic()
            asset_data['asset_ID'] = asset_info_id
            asset_data['display_name'] = "Background image"
            asset_data['url_thumb'] = self._clean_url_slashes(online_data["background_raw"])
            asset_data['url'] = self._clean_url_slashes(online_data["background_raw"])
            assets_list.append(asset_data)

        self.logger.debug(f"Total assets found {len(assets_list)} for type {asset_info_id}")
        return assets_list

    def resolve_asset_URL(self, selected_asset, status_dic):
        url = selected_asset['url']
        url_log = self._clean_URL_for_log(url)

        return url, url_log

    @staticmethod
    def _detect_artwork_extension(payload):
        """Identify and validate the actual downloaded image format."""
        from akl.bulk_artwork import validate_artwork_image

        if not isinstance(payload, bytes) or not payload:
            raise ValueError("Empty Steam artwork response.")

        if payload.startswith(b"\x89PNG\r\n\x1a\n"):
            extension = "png"
        elif payload.startswith(b"\xff\xd8\xff"):
            extension = "jpg"
        elif payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
            extension = "webp"
        elif payload[:6] in (b"GIF87a", b"GIF89a"):
            extension = "gif"
        elif payload.startswith(b"BM"):
            extension = "bmp"
        else:
            raise ValueError("Unsupported Steam artwork format.")

        validate_artwork_image(payload, extension)
        return extension

    def _prepare_artwork_payload(self, image_url):
        """Retrieve one bounded image without publishing any artwork."""
        from urllib.parse import urlsplit
        from time import monotonic

        maximum_bytes = 32 * 1024 * 1024

        if not isinstance(image_url, str) or not image_url:
            raise ValueError("Invalid Steam artwork URL.")

        if any(character in image_url for character in (
                chr(13), chr(10), chr(0))):
            raise ValueError("Invalid Steam artwork URL.")

        parts = urlsplit(image_url)
        host = parts.hostname or ""

        if (
            parts.scheme != "https"
            or not (
                host == "steamstatic.com"
                or host.endswith(".steamstatic.com")
                or host == "akamaihd.net"
                or host.endswith(".akamaihd.net")
            )
            or parts.username is not None
            or parts.password is not None
            or parts.port not in (None, 443)
        ):
            raise ValueError("Unrecognized Steam artwork endpoint.")

        deadline = monotonic() + 60

        with requests.get(
            image_url,
            timeout=(10, 20),
            stream=True,
            allow_redirects=False,
        ) as response:

            if response.status_code != 200:
                raise ValueError("Steam artwork request failed.")

            content_length = response.headers.get("Content-Length")

            if content_length is not None:
                length = int(content_length)
                if length <= 0 or length > maximum_bytes:
                    raise ValueError("Invalid Steam artwork response size.")

            data = bytearray()

            for chunk in response.iter_content(chunk_size=65536):

                if monotonic() > deadline:
                    raise ValueError("Steam artwork download timed out.")

                if len(data) + len(chunk) > maximum_bytes:
                    raise ValueError("Steam artwork exceeds size limit.")

                data.extend(chunk)

            if monotonic() > deadline:
                raise ValueError("Steam artwork download timed out.")

        payload = bytes(data)
        extension = self._detect_artwork_extension(payload)

        return image_url, extension, payload

    def _take_prepared_artwork(self, image_url):
        """Consume only the payload belonging to this exact URL."""
        prepared = getattr(self, "_prepared_artwork", None)
        self._prepared_artwork = None

        if prepared is None or prepared[0] != image_url:
            return None

        return prepared

    def fetch_prepared_bulk_artwork(self, image_url, extension):
        """Consume the validated image for one authorized bulk download."""
        prepared = self._take_prepared_artwork(image_url)

        if prepared is None:
            raise ValueError("Prepared Steam artwork is unavailable.")

        if prepared[1] != extension:
            raise ValueError("Prepared Steam artwork format changed.")

        return prepared[2], 200

    def discard_prepared_bulk_artwork(self):
        """Release unused artwork after staging, skipping or cancellation."""
        self._prepared_artwork = None

    def resolve_asset_URL_extension(self, selected_asset, image_url, status_dic):
        self._prepared_artwork = None

        if selected_asset['asset_ID'] == constants.ASSET_TRAILER_ID:
            return "strm"

        try:
            prepared = self._prepare_artwork_payload(image_url)
        except (requests.RequestException, ValueError, OSError) as error:
            self.logger.warning(
                "Cannot prepare Steam artwork (%s).",
                type(error).__name__,
            )
            return ""

        self._prepared_artwork = prepared
        return prepared[1]

    @staticmethod
    def _is_streaming_trailer(image_url):
        from urllib.parse import urlsplit
        return urlsplit(image_url).path.lower().endswith(
            (".mp4", ".webm", ".m3u8", ".mpd")
        )

    @staticmethod
    def _require_destination_extension(image_local_path, extension):
        import os
        suffix = os.path.splitext(image_local_path.path_tr)[1].lower().lstrip(".")
        if suffix == "jpeg":
            suffix = "jpg"
        if suffix != extension:
            raise ValueError("Steam artwork destination format mismatch.")

    def _validated_download_payload(self, image_url, image_local_path):
        prepared = self._take_prepared_artwork(image_url)
        if prepared is None:
            if self._is_streaming_trailer(image_url):
                self._require_destination_extension(image_local_path, "strm")
                if (not image_url.startswith(("https://", "http://"))
                        or any(c in image_url for c in (chr(13), chr(10), chr(0)))):
                    raise ValueError("Invalid streaming trailer URL.")
                return None
            prepared = self._prepare_artwork_payload(image_url)
        self._require_destination_extension(image_local_path, prepared[1])
        return prepared

    def download_image(self, image_url, image_local_path: io.FileName):
        prepared = self._validated_download_payload(image_url, image_local_path)

        if prepared is not None:
            image_local_path.open("wb")
            try:
                image_local_path.write(prepared[2])
            finally:
                image_local_path.close()

            return image_local_path

        image_local_path.saveStrToFile(image_url)
        return image_local_path

    def download_image_staged(self, image_url, image_local_path):
        """Write prepared artwork or streaming trailers into staging."""
        import os

        prepared = self._validated_download_payload(image_url, image_local_path)

        if prepared is not None:
            payload = prepared[2]
            destination = image_local_path.path_tr

            if not os.path.isabs(destination):
                raise ValueError("Artwork requires a native staging path.")

            if os.path.lexists(destination):
                raise FileExistsError("Artwork staging destination exists.")

            created = False

            try:
                with open(destination, "xb") as handle:
                    created = True

                    if handle.write(payload) != len(payload):
                        raise IOError("Incomplete artwork staging write.")

                    handle.flush()
                    os.fsync(handle.fileno())

                with open(destination, "rb") as handle:
                    if handle.read() != payload:
                        raise IOError("Artwork staging verification failed.")

            except BaseException:
                if created:
                    try:
                        os.unlink(destination)
                    except OSError:
                        self.logger.warning(
                            "Artwork staging cleanup failed."
                        )
                raise

            return image_local_path

        destination = image_local_path.path_tr

        if not os.path.isabs(destination):
            raise ValueError(
                "Streaming trailer requires a native staging path."
            )

        if os.path.lexists(destination):
            raise FileExistsError(
                "Streaming trailer staging destination already exists."
            )

        if (
            not image_url.startswith(("https://", "http://"))
            or any(character in image_url for character in (chr(13), chr(10), chr(0)))
        ):
            raise ValueError("Invalid streaming trailer URL.")

        payload = image_url.encode("utf-8")
        created = False

        try:
            with open(destination, "xb") as handle:
                created = True

                if handle.write(payload) != len(payload):
                    raise IOError("Incomplete streaming trailer write.")

                handle.flush()
                os.fsync(handle.fileno())

            with open(destination, "rb") as handle:
                if handle.read() != payload:
                    raise IOError(
                        "Streaming trailer verification failed."
                    )

        except BaseException:
            if created:
                try:
                    os.unlink(destination)
                except OSError:
                    self.logger.warning(
                        "Streaming trailer staging cleanup failed."
                    )
            raise

        return image_local_path

    # --- Retrieve list of games ---
    def _search_candidates(self, search_term: str, status_dic):
        search_string_encoded = quote_plus(search_term)
        url = SteamScraper.URL_SearchAppByName.format(search_string_encoded)

        # --- Get URL data as JSON ---
        json_data = self._retrieve_URL_as_JSON(url, status_dic)
        # If status_dic mark an error there was an exception. Return None.
        if not status_dic['status']:
            return None
        
        # An empty list is a valid no-match response.
        # Null or malformed responses are retrieval errors.
        if not isinstance(json_data, list):
            self._handle_error(
                status_dic,
                'Steam returned an invalid search response.'
            )
            return None

        for item in json_data:
            if not isinstance(item, dict):
                self._handle_error(
                    status_dic,
                    'Steam returned an invalid search result.'
                )
                return None

            title = item.get('name')
            app_id = item.get('appid')

            valid_id = (
                (type(app_id) is int and app_id > 0)
                or (
                    type(app_id) is str
                    and app_id.isascii()
                    and app_id.isdecimal()
                    and app_id.strip('0') != ''
                )
            )

            if (
                not isinstance(title, str)
                or not title.strip()
                or not valid_id
            ):
                self._handle_error(
                    status_dic,
                    'Steam returned an invalid search result.'
                )
                return None

        self._dump_json_debug('Steam_get_candidates.json', json_data)

        # --- Parse game list ---
        candidate_list = []
        for item in json_data:
            title = item['name']

            candidate = self._new_candidate_dic()
            candidate['id'] = item['appid']
            candidate['display_name'] = title
            candidate['order'] = 1
            # Increase search score based on our own search.
            if title.lower() == search_term.lower():
                candidate['order'] += 2
            if title.lower().find(search_term.lower()) != -1:
                candidate['order'] += 1
            candidate_list.append(candidate)

        self.logger.debug(f'Found {len(candidate_list)} titles with last request')
        # --- Sort game list based on the score. High scored candidates go first ---
        candidate_list.sort(key=lambda result: result['order'], reverse=True)

        return candidate_list

    def _parse_metadata_title(self, game_dic):
        if 'name' in game_dic and game_dic['name'] is not None:
            title_str = game_dic['name']
        else:
            title_str = constants.DEFAULT_META_TITLE

        return title_str

    def _parse_metadata_year(self, online_data):
        if 'release_date' in online_data and 'date' in online_data['release_date'] and \
                online_data['release_date']['date'] is not None:
            date_str = str(online_data['release_date']['date']).strip()
            year_str = (
                date_str[-4:]
                if len(date_str) >= 4 and
                date_str[-4:].isdigit() and
                1000 <= int(date_str[-4:]) <= 9999
                else constants.DEFAULT_META_YEAR
            )
        else:
            year_str = constants.DEFAULT_META_YEAR
        return year_str

    def _parse_metadata_genres(self, online_data):
        if 'genres' not in online_data:
            return ''
        
        genres = [g['description'] for g in online_data['genres']]
        if not genres:
            return constants.DEFAULT_META_GENRE
        return ', '.join(genres)

    def _parse_metadata_developer(self, online_data):
        if 'developers' not in online_data:
            return ''
        return ', '.join(online_data['developers'])

    def _parse_metadata_plot(self, online_data):
        if 'detailed_description' in online_data and online_data['detailed_description'] is not None:
            plot_str = self._clean_HTML_from_text(online_data['detailed_description'])
        else:
            plot_str = constants.DEFAULT_META_PLOT

        return plot_str

    def _parse_metadata_rating(self, online_data):
        metacritic = online_data.get('metacritic')
        if not isinstance(metacritic, dict):
            return constants.DEFAULT_META_RATING

        score = metacritic.get('score')
        if type(score) is str:
            if not score.isascii() or not score.isdecimal():
                return constants.DEFAULT_META_RATING
            try:
                score = int(score)
            except ValueError:
                return constants.DEFAULT_META_RATING

        if type(score) is not int or not 0 <= score <= 100:
            return constants.DEFAULT_META_RATING

        # AKL ratings use whole numbers on a 0-10 scale.
        return (score + 5) // 10

    def _parse_metadata_tags(self, online_data: dict) -> list:
        tags = []
        if 'categories' not in online_data:
            return tags

        category_ids = [c['id'] for c in online_data['categories']]
        if 1 in category_ids:
            tags.append('multiplayer')
        if 2 in category_ids:
            tags.append('singleplayer')
        if 9 in category_ids:
            tags.append('co-op')
        if 38 in category_ids:
            tags.append('online-co-op')
        if 49 in category_ids:
            tags.append('pvp')
        if 36 in category_ids:
            tags.append('online-pvp')
        if 24 in category_ids or 37 in category_ids or 39 in category_ids:
            tags.append('splitscreen')
        if 39 in category_ids:
            tags.append('splitscreen-co-op')
        if 18 in category_ids:
            tags.append('partial-controller-support')
        if 28 in category_ids:
            tags.append('controller-supported')
        
        return tags

    # Steam URLs are safe for printing.
    # Clean URLs for safe logging.
    def _clean_URL_for_log(self, url):
        if not url:
            return url

        clean_url = url
        # apikey is followed by more arguments
        clean_url = re.sub('apikey=[^&]*&', 'apikey=***&', clean_url)
        # apikey is at the end of the string
        clean_url = re.sub('apikey=[^&]*$', 'apikey=***', clean_url)
        return clean_url

    def _clean_HTML_from_text(self, txt):
        cleaned = re.sub('<[^<]+?>', '', txt)
        return cleaned

    def _clean_url_slashes(self, url):
        return url.replace("\\", "")

    # Retrieve URL and decode JSON object.
    #
    # * When the URL is called too often, we apply a timeout
    def _retrieve_URL_as_JSON(self, url, status_dic, retry=1):
        if self.call_count > 4:
            self._wait_for_API_request(1000)
            self.call_count = 0

        json_data, http_code = net.get_URL(url, self._clean_URL_for_log(url), content_type=net.ContentType.JSON)
        self.call_count += 1

        # --- Check HTTP error codes ---
        if http_code != 200:

            if http_code == 429:
                if retry > 4:
                    self.logger.error("Too many requests after 4 tries. Quiting")
                    self._handle_error(status_dic, (
                        'Steam has received too many requests. '
                        'Stop scraping for now and repeat at a later time.'
                    ))
                    return None

                self.logger.warning(f"Steam Too many requests: {json_data}")
                kodi.notify(f"Too many requests. Waiting {5*retry} seconds.")
                self._wait_for_API_request(5000 * retry)
                retry += 1
                return self._retrieve_URL_as_JSON(url, status_dic, retry)

            self.logger.error(f'Steam HTTP error code "{http_code}"')
            self._handle_error(status_dic, f'HTTP code {http_code}')
            return None

        # If json_data is None at this point is because of an exception in net_get_URL()
        # which is not urllib2.HTTPError.
        if json_data is None:
            self._handle_error(status_dic, 'Steam: Network error in net_get_URL()')
            return None

        return json_data
