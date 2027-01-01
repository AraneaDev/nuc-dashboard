"""
The forecast in detail: now, the next 24 hours and the days ahead.
"""

from datetime import datetime

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.base import TouchDialog
from ui.board.hours import HourChart
from ui.board.kit import HighLow, WeatherIcon, day_temps, degrees, lbl, weather_icon, weather_text, wind_text

from .parts import Readable, figures


def _at(values, i, suffix=""):
    """values[i] as text, or a dash."""
    value = values[i] if values and i < len(values) else None
    return "–" if value is None else f"{value:.0f}{suffix}"


class WeatherDetailDialog(Readable, TouchDialog):
    """data: Open-Meteo's answer. Its hours start at midnight today, so the hour of the day is the place in the list."""
    def __init__(self, data, parent=None):
        super().__init__(parent, self.WIDEST, title="Forecast", area="Weather")
        self.data = data
        now, hourly, daily = (data.get(k) or {} for k in ('current_weather', 'hourly', 'daily'))
        hour = datetime.now().hour

        across = QHBoxLayout()
        across.setSpacing(56)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(14)
        right.setSpacing(0)
        across.addLayout(left, 11)
        across.addLayout(right, 10)
        self.body_layout.addLayout(across)

        top = QHBoxLayout()
        top.setSpacing(18)
        icon = WeatherIcon(84)
        icon.set_icon(weather_icon(now.get('weathercode'), night=now.get('is_day') == 0))
        top.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        temp = now.get('temperature')
        top.addWidget(lbl("–°" if temp is None else degrees(temp), "hero"))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addStretch()
        text.addWidget(lbl(weather_text(now.get('weathercode')), "title"))
        if now.get('windspeed') is not None:
            text.addWidget(lbl(wind_text(data), "meta"))
        text.addStretch()
        top.addLayout(text, 1)
        left.addLayout(top)
        left.addSpacing(8)

        left.addLayout(figures((
            ("Feels like", _at(hourly.get('apparent_temperature'), hour, "°")),
            ("Humidity", _at(hourly.get('relative_humidity_2m'), hour, "%")),
            ("Pressure", _at(hourly.get('surface_pressure'), hour, " hPa")),
            ("Rain this hour", _at(hourly.get('precipitation_probability'), hour, "%")),
        ), columns=2))
        left.addStretch()
        left.addWidget(lbl("Next 24 hours", "section"))
        chart = HourChart()
        chart.setFixedHeight(160)
        chart.set_hours((hourly.get('temperature_2m') or [])[hour:hour + 25],
                        (hourly.get('precipitation_probability') or [])[hour:hour + 25], hour)
        left.addWidget(chart)

        codes = daily.get('weathercode') or []
        for i, day in enumerate(daily.get('time') or []):
            box = QWidget()
            box.setObjectName("Line")
            box.setFixedHeight(68)
            row = QHBoxLayout(box)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(16)
            name = lbl("Today" if i == 0 else datetime.fromisoformat(day).strftime("%A"), "title")
            row.addWidget(name, 1)
            code = codes[i] if i < len(codes) else None
            icon = WeatherIcon(38)
            icon.set_icon(weather_icon(code))
            row.addWidget(icon)
            rain = lbl(_at(daily.get('precipitation_probability_max'), i, "% rain"), "body", "ice")
            temps = HighLow("value", 14)
            temps.setText(day_temps(daily, i))
            for label, width in ((rain, 120), (temps, 144)):
                label.setFixedWidth(width)
                label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                row.addWidget(label)
            right.addWidget(box)
        right.addStretch()
