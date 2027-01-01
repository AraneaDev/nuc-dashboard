"""
Weather, prices and headlines from the internet. An empty answer means that the source gave none.
"""

import calendar
import logging
from datetime import date, timedelta
from typing import Any

import requests

from config import ConfigManager

from . import news
from .coins import coins

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 10
COINGECKO = "https://api.coingecko.com/api/v3"
CRYPTO_NEWS = "https://cointelegraph.com/rss"
IMPERIAL = {'temperature_unit': 'fahrenheit', 'windspeed_unit': 'mph'}
CURRENCY = 'eur'                     # What every page shows prices in


def _get_json(what: str, url: str, **params) -> dict[str, Any]:
    """what: for the log."""
    try:
        response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        if response.status_code == 200:
            return response.json()
        logger.warning(f"No {what}: the site gave code {response.status_code}")
    except (requests.RequestException, ValueError) as e:
        logger.error(f"Error fetching {what}: {e}")
    return {}


def place_of(config) -> tuple[float, float] | None:
    """Where the weather is for: latitude and longitude; None until someone chose."""
    latitude, longitude = (config.get_nested('location', key) for key in ('latitude', 'longitude'))
    return None if latitude is None or longitude is None else (latitude, longitude)


def find_places(words: str) -> list[dict[str, Any]]:
    """Places with this name, the best known first: name, where (region and country), latitude and longitude."""
    found = _get_json("places", "https://geocoding-api.open-meteo.com/v1/search", name=words.strip(), count=6, language='en', format='json')
    return [{'name': p['name'], 'where': ", ".join(dict.fromkeys(filter(None, (p.get('admin1'), p.get('country'))))),
             'latitude': round(p['latitude'], 4), 'longitude': round(p['longitude'], 4)}
            for p in found.get('results') or [] if {'name', 'latitude', 'longitude'} <= p.keys()]


class InfoManager:
    """Asks each time; ExternalDataService decides when."""

    def __init__(self):
        self.config = ConfigManager()

    def get_news(self) -> list[dict[str, Any]]:
        """World, tech and AI stories, taking turns."""
        try:
            return news.fetch(self.config.get_nested('news', 'feeds'))
        except Exception as e:      # Anything can be in a feed
            logger.error(f"Error fetching news: {e}")
            return []

    def get_crypto_news(self) -> list[dict[str, Any]]:
        """The newest ten headlines about crypto."""
        try:
            answer = requests.get(CRYPTO_NEWS, headers=news.HEADERS, timeout=REQUEST_TIMEOUT)
            answer.raise_for_status()
            import feedparser  # Takes a while to load, and the screen doesn't wait for it
            return [self._crypto_story(entry) for entry in feedparser.parse(answer.content).entries[:10]]
        except (requests.RequestException, AttributeError, KeyError) as e:
            logger.error(f"Error fetching crypto news: {e}")
            return []

    @staticmethod
    def _crypto_story(entry) -> dict[str, Any]:
        when = entry.get('published_parsed') or entry.get('updated_parsed')
        return {'title': news.clean(entry.title), 'summary': news.clean(entry.get('summary')), 'image_url': news.picture(entry),
                'link': entry.link, 'published': calendar.timegm(when) if when else None}

    def get_crypto_prices(self) -> dict[str, Any]:
        """Per coin: eur, eur_24h_change, eur_24h_vol and eur_market_cap."""
        return _get_json("crypto prices", f"{COINGECKO}/simple/price", ids=",".join(coins(self.config.get_nested('crypto', 'coins'))), vs_currencies=CURRENCY,
                         include_24hr_change='true', include_market_cap='true', include_24hr_vol='true')

    def get_crypto_history(self, coin_id: str, days: int = 1) -> list[float]:
        """Prices, oldest first."""
        found = _get_json(f"history of {coin_id}", f"{COINGECKO}/coins/{coin_id}/market_chart", vs_currency=CURRENCY, days=days)
        return [price for _when, price in found.get('prices') or []]

    def get_fx_rates(self) -> dict[str, float]:
        """What a euro is worth: {'usd': …}."""
        rate = (_get_json("exchange rates", "https://api.exchangerate-api.com/v4/latest/EUR").get('rates') or {}).get('USD')
        return {'usd': rate} if rate else {}

    def get_fx_history(self, days: int = 180) -> list[dict[str, Any]]:
        """The euro in dollars, as {'date', 'rate'}, oldest first."""
        today = date.today()
        found = _get_json("history of the euro", f"https://api.frankfurter.app/{today - timedelta(days=days)}..{today}", to='USD')
        return [{'date': day, 'rate': rates['USD']} for day, rates in sorted((found.get('rates') or {}).items())]

    def get_weather(self) -> dict[str, Any]:
        """Now, by the hour and for five days, as Open-Meteo gives it. Nothing until someone chose a place."""
        place = place_of(self.config)
        if not place:
            return {}
        latitude, longitude = place
        units = IMPERIAL if self.config.get_nested('location', 'units') == 'imperial' else {}
        return _get_json(
            "weather", "https://api.open-meteo.com/v1/forecast", latitude=latitude, longitude=longitude, current_weather='true',
            daily="weathercode,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max",
            hourly="temperature_2m,relative_humidity_2m,apparent_temperature,surface_pressure,precipitation_probability",
            forecast_days=5, timezone='auto', **units)
