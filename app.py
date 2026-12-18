from typing import Any

import httpx
import datetime
from mcp.server.fastmcp import FastMCP

# Initialize FastMCP server
mcp = FastMCP("metaodi-tools", host="0.0.0.0", port=8000)

# Constants
OPENERZ_API = "https://openerz.metaodi.ch/api"
TECDOTTIR_API = "https://tecdottir.metaodi.ch"
USER_AGENT = "metaodi-mcp-app/1.0"


async def make_request(url: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Make a request to the OpenERZ API with proper error handling."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    params = params or {}
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(
                url, params=params, headers=headers, timeout=30.0
            )
            response.raise_for_status()
            return response.json()
        except Exception:
            return None


def format_calendar_entry(entry: dict) -> str:
    """Format an OpenERZ calendar entry into a readable string."""
    lines = [
        f"Date: {entry.get('date', 'Unknown')}",
        f"Waste Type: {entry.get('waste_type', 'Unknown')}",
    ]
    if entry.get("area"):
        lines.append(f"Area: {entry['area']}")
    if entry.get("station"):
        lines.append(f"Station: {entry['station']}")
    if entry.get("description"):
        lines.append(f"Description: {entry['description']}")
    return "\n".join(lines)

async def get_waste_collection_data(region: str, waste_type: str | None = None, area: str | None = None) -> str:
    """Get next waste collection for a region and waste type.

    Args:
        region: The region to get waste collection information for
        waste_type: The type of waste to get collection information for
    """
    # Validate region against server-provided list (if available)
    regions_url = f"{OPENERZ_API}/parameter/regions"
    regions_data = await make_request(regions_url)

    if not regions_data or region not in regions_data.get("result", []):
        return f"Region '{region}' is not valid. Use the 'list_waste_regions' tool to see valid values."

    # Try to fetch calendar entries for the region
    calendar_url = f"{OPENERZ_API}/calendar"

    calendar_params = {
        "limit": 10,
        "region": region,
        "sort": "date",
        "start": datetime.datetime.now().date().isoformat(),
    }
    if waste_type:
        calendar_params["types"] = waste_type
    if area:
        calendar_params["area"] = area
    
    data = await make_request(calendar_url, calendar_params)

    if not data:
        return "Unable to fetch waste collection data for this region."

    # Normalize possible response shapes to a list of entries
    entries = data.get("result", [])

    if not entries:
        return "No upcoming waste collection entries found for this region."
    
    areas = set(e.get("area") for e in entries if e.get("area"))
    if len(areas) > 1 and not area:
        return f"Multiple areas ({', '.join(areas)}) found for region '{region}'. Please specify an area using the 'area' parameter. Use the 'list_waste_areas' tool to see valid values."

    formatted = [format_calendar_entry(e) for e in entries[:10]]
    return "\n---\n".join(formatted)

@mcp.tool()
async def get_next_waste_collection_for_type(waste_type: str, region: str, area: str | None = None) -> str:
    """Get next waste collection for a region for a specific waste type.

    Args:
        waste_type: The type of waste to get collection information for (e.g., "paper", "cardboard")
        region: The region to get waste collection information for
        area: The area within the region to get waste collection information for
    """
    # Validate waste type against server-provided list (if available)
    types_url = f"{OPENERZ_API}/parameter/types"
    types_params = {"region": region}
    types_data = await make_request(types_url, params=types_params)

    if not types_data or waste_type not in types_data.get("result", []):
        return f"Waste type '{waste_type}' is not valid for region '{region}'. Use the 'list_waste_types' tool to see valid values."
    return await get_waste_collection_data(region, waste_type=waste_type, area=area)

@mcp.tool()
async def get_next_waste_collection(region: str, area: str | None = None) -> str:
    """Get next waste collection for a region.

    Args:
        region: The region to get waste collection information for
    """
    return await get_waste_collection_data(region, waste_type=None, area=area)


@mcp.tool()
async def list_waste_regions(canton: str | None = None) -> str:
    """List valid region identifiers from the OpenERZ API (municipalities all over Switzerland).

    Returns one line per region with its id, name, canton and available waste types,
    so callers can provide a valid `region` value to `get_next_waste_collection`.

    Args:
        canton: Optional two-letter canton abbreviation to filter by (e.g. "ZH", "BE")
    """
    data = await make_request(f"{OPENERZ_API}/regions")
    if not data:
        return "Unable to fetch regions from OpenERZ API."

    regions = data.get("result", [])
    if canton:
        regions = [r for r in regions if str(r.get("canton", "")).upper() == canton.upper()]
        if not regions:
            return f"No regions found for canton '{canton}'."

    lines = []
    for r in regions:
        line = f"- {r.get('region')}: {r.get('name', r.get('region'))}"
        if r.get("canton"):
            line += f" ({r['canton']})"
        if r.get("types"):
            line += f" — types: {', '.join(r['types'])}"
        lines.append(line)
    return "\n".join(lines)


@mcp.tool()
async def list_waste_areas(region: str) -> str:
    """List valid areas identifiers for a certain region from the OpenERZ API.

    This tool queries the API and returns a human-readable list of area names or zip codes (depending on the region)
    so callers can provide a valid `area` value to `get_next_waste_collection`.
    """
    url = f"{OPENERZ_API}/parameter/areas"
    params = {"region": region}
    data = await make_request(url, params=params)
    if not data:
        return f"Unable to fetch areas for region {region} from OpenERZ API."

    areas = list(e.get("area") for e in data["result"] if e.get("area"))
    return "\n".join(sorted(areas))

@mcp.tool()
async def list_waste_types(region: str) -> str:
    """List valid waste types for a certain region from the OpenERZ API.

    This tool queries the API and returns a human-readable list of waste type names
    so callers can provide a valid `waste_type` value to `get_next_waste_collection_for_type`.
    """
    url = f"{OPENERZ_API}/parameter/types"
    params = {"region": region}
    data = await make_request(url, params=params)
    if not data:
        return f"Unable to fetch waste types for region {region} from OpenERZ API."

    waste_types = data["result"]
    return "\n".join(waste_types)


# Tecdottir (Weather & Air Quality) Tools

# (label, field) pairs in display order, see https://tecdottir.metaodi.ch/docs/
WEATHER_FIELDS = [
    ("Temperature (Air)", "air_temperature"),
    ("Temperature (Water, Lake of Zurich)", "water_temperature"),
    ("Humidity", "humidity"),
    ("Dew Point", "dew_point"),
    ("Pressure (QFE)", "barometric_pressure_qfe"),
    ("Wind Speed (avg 10 min)", "wind_speed_avg_10min"),
    ("Wind Force (avg 10 min)", "wind_force_avg_10min"),
    ("Wind Direction", "wind_direction"),
    ("Wind Gust (max 10 min)", "wind_gust_max_10min"),
    ("Windchill", "windchill"),
    ("Precipitation", "precipitation"),
    ("Global Radiation", "global_radiation"),
    ("Water Level", "water_level"),
]

AIRQUALITY_FIELDS = [
    ("NO2", "no2"),
    ("NO", "no"),
    ("NOx", "nox"),
    ("O3", "o3"),
    ("PM10", "pm10"),
    ("PM2.5", "pm25"),
    ("CO", "co"),
    ("SO2", "so2"),
]


def format_value(val: Any) -> str | None:
    """Format a tecdottir value object ({value, unit, status}), None if not measured."""
    if not isinstance(val, dict) or val.get("value") is None:
        return None
    text = f"{val['value']} {val.get('unit', '')}".strip()
    status = val.get("status")
    if status and status != "ok":
        text += f" ({status})"
    return text


def format_measurement(entry: dict) -> str:
    """Format a tecdottir measurement entry (weather or air quality) into a readable string."""
    values = entry.get("values", {})
    fields = AIRQUALITY_FIELDS if entry.get("type") == "airquality" else WEATHER_FIELDS
    timestamp = values.get("timestamp_cet", {}).get("value", "Unknown")
    lines = [f"Station: {entry.get('station', 'Unknown')}", f"Timestamp: {timestamp}"]
    for label, field in fields:
        formatted = format_value(values.get(field))
        if formatted is not None:
            lines.append(f"{label}: {formatted}")
    return "\n".join(lines)


async def fetch_stations(station_type: str | None = None) -> list[dict] | None:
    params = {"type": station_type} if station_type else None
    data = await make_request(f"{TECDOTTIR_API}/stations", params=params)
    if not data:
        return None
    return data.get("result", [])


async def get_tecdottir_measurements(
    station_type: str,
    station: str | None,
    start_date: str | None,
    end_date: str | None,
    limit: int,
    sort: str | None,
) -> str:
    stations = await fetch_stations(station_type)
    if stations is None:
        return "Unable to fetch stations from Tecdottir API."
    slugs = [s.get("slug") for s in stations]
    if station and station not in slugs:
        return (
            f"Station '{station}' is not a valid {station_type} station. "
            f"Valid values: {', '.join(slugs)}. Use the 'list_weather_stations' tool for details."
        )

    endpoint = "weather" if station_type == "weather" else "airquality"
    url = f"{TECDOTTIR_API}/{endpoint}" + (f"/{station}" if station else "")
    params: dict[str, Any] = {
        "limit": max(1, min(limit, 1000)),
        "sort": sort or "timestamp_cet desc",
    }
    if start_date:
        params["startDate"] = start_date
    if end_date:
        params["endDate"] = end_date

    data = await make_request(url, params=params)
    if not data:
        return f"Unable to fetch {station_type} measurements from Tecdottir API (check the date format and sort parameter)."

    measurements = data.get("result", [])
    if not measurements:
        return f"No {station_type} measurements found for the given criteria."

    header = f"Showing {len(measurements)} of {data.get('total_count', len(measurements))} matching measurements."
    formatted = [format_measurement(m) for m in measurements]
    return header + "\n\n" + "\n---\n".join(formatted)


@mcp.tool()
async def list_weather_stations() -> str:
    """List all available Tecdottir stations in Zurich (weather and air quality stations).

    Weather stations can be used with `get_weather_measurements`,
    air quality stations with `get_air_quality_measurements`.
    """
    stations = await fetch_stations()
    if stations is None:
        return "Unable to fetch stations from Tecdottir API."
    if not stations:
        return "No stations available."

    return "\n".join(
        f"- {s.get('title', s.get('slug', 'Unknown'))} (id: {s.get('slug', 'Unknown')}, type: {s.get('type', 'unknown')})"
        for s in stations
    )


@mcp.tool()
async def get_weather_measurements(
    station: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 10,
    sort: str | None = None,
) -> str:
    """Get weather measurements (10 minute values since 2007) from the Tecdottir weather stations at Lake Zurich.

    Both stations measure air/water temperature, wind, pressure, dew point and humidity.
    Precipitation, global radiation and water level are only measured at `mythenquai`.

    Args:
        station: Weather station id (`tiefenbrunnen` or `mythenquai`), omit to get both stations
        start_date: Optional start date (local date, inclusive) in format YYYY-MM-DD
        end_date: Optional end date (local date, exclusive) in format YYYY-MM-DD
        limit: Maximum number of measurements to return (default: 10, max: 1000)
        sort: Optional sort order, e.g. "air_temperature desc" (default: "timestamp_cet desc", latest first)
    """
    return await get_tecdottir_measurements("weather", station, start_date, end_date, limit, sort)


@mcp.tool()
async def get_air_quality_measurements(
    station: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 10,
    sort: str | None = None,
) -> str:
    """Get hourly air quality measurements (NO2, O3, PM10, PM2.5, ... since 1983) of the city of Zurich from Tecdottir.

    Not every station measures every pollutant.

    Args:
        station: Air quality station id (`stampfenbachstrasse`, `schimmelstrasse`, `rosengartenstrasse`
            or `heubeeribueel`), omit to get all stations
        start_date: Optional start date (local date, inclusive) in format YYYY-MM-DD
        end_date: Optional end date (local date, exclusive) in format YYYY-MM-DD
        limit: Maximum number of measurements to return (default: 10, max: 1000)
        sort: Optional sort order, e.g. "no2 desc" (default: "timestamp_cet desc", latest first)
    """
    return await get_tecdottir_measurements("airquality", station, start_date, end_date, limit, sort)


def main():
    # Initialize and run the server
    mcp.run(transport="streamable-http")


# Resource: List all available tools
@mcp.resource("tools://available-tools")
def get_available_tools() -> str:
    """Returns documentation of all available tools grouped by category."""
    return """
# Available Tools

## OpenERZ (Waste Collection)
- get_next_waste_collection(region, area?) — Get next waste collection schedule
- get_next_waste_collection_for_type(waste_type, region, area?) — Get collection for specific waste type
- list_waste_regions(canton?) — List available regions (optionally filtered by canton)
- list_waste_areas(region) — List areas for a region
- list_waste_types(region) — List waste types for a region

## Tecdottir (Weather & Air Quality)
- list_weather_stations() — List available weather and air quality stations in Zurich
- get_weather_measurements(station?, start_date?, end_date?, limit?, sort?) — Get weather data
- get_air_quality_measurements(station?, start_date?, end_date?, limit?, sort?) — Get air quality data
"""


if __name__ == "__main__":
    main()
