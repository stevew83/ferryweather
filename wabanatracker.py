import streamlit as st
import pandas as pd
import requests
from datetime import datetime, timedelta
import pytz
import os

# Load api key from streamlit
API_KEY = st.secrets["api_keys"]["visual_crossing_api_key"]

if not API_KEY:
    st.error("API key not found. Please ensure it's set in Streamlit's settings.")
    st.stop()

# API Configuration
BASE_URL = "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline"

# Coordinates for the ferry docks
LOCATIONS = {
    "Bell Island": "47.6274,-52.9395",
    "Portugal Cove": "47.6196,-52.8672",
}

# Coordinates for tickle midpoint where wave height and wave period are measured
TICKLE_MIDPOINT = {
    "name": "Bell Island–Portugal Cove Tickle",
    "lat": 47.6235,
    "lon": -52.90335,
}

# Define weather icons to represent weather conditions
def wx_icon(conditions):
    if not isinstance(conditions, str):
        return ""
    c = conditions.lower()

    # Freezing rain / sleet / ice / snow
    if "freezing" in c or "ice" in c or "sleet" in c or "snow" in c:
        return "❄️"

    # Rain
    if "rain" in c or "shower" in c:
        return "🌧️"

    # Fog / mist
    if "fog" in c or "mist" in c:
        return "🌫️"

    # Cloudy / overcast
    if "cloud" in c or "overcast" in c:
        return "☁️"

    # Partly cloudy
    if "partly" in c or "partial" in c:
        return "⛅"

    # Clear / sunny
    if "clear" in c or "sun" in c:
        return "☀️"

    return ""

# --- NEW (Open-Meteo Marine API) ---
OM_BASE_URL = "https://marine-api.open-meteo.com/v1/marine"

def ferry_short(name):
    if not isinstance(name, str):
        return "—"

    n = name.strip().lower()

    # Identify base ferry
    if "beaumont" in n or "bh" in n:
        base = "BH"
    elif "legionnaire" in n or "leg" in n:
        base = "Leg"
    elif "flanders" in n:
        base = "F"
    elif "Kamutik W" in n or "k" in n:
        base = "Kam"    
    else:
        base = name.strip()[:3].title()  # fallback

    # Check for maintenance
    if "maint" in n or "maintenance" in n:
        return f"{base} M"    
    return base

@st.cache_data(ttl=30*60)
def fetch_wave_data(lat, lon, date_str):
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": "wave_height,wave_period,wave_direction",
        "timezone": "America/St_Johns",
        "start_date": date_str,
        "end_date": date_str,
    }
    response = requests.get(OM_BASE_URL, params=params, timeout=12)
    response.raise_for_status()
    return response.json()

def build_wave_lookup(wave_data):
    """Convert Open-Meteo hourly wave data into dict keyed by '01:00 PM'."""
    if not wave_data:
        return {}

    hourly = wave_data.get("hourly", {})
    times = hourly.get("time", [])
    lookup = {}

    for i, t in enumerate(times):
        try:
            dt = datetime.fromisoformat(t)
        except ValueError:
            continue

        time_key = dt.strftime("%I:%M %p")

        lookup[time_key] = {
            "wave_height": (hourly.get("wave_height") or [None])[i],
            "wave_period": (hourly.get("wave_period") or [None])[i],
            "wave_direction": (hourly.get("wave_direction") or [None])[i],
        }

    return lookup

st.write("Click for ferry updates")
st.image("Screenshot_20260611-074949.png", width=60, link="https://511nl.ca/list/ferryterminalsforlist")
# Load schedule from CSV using Pandas

# --- Schedule selection ---
SCHEDULES = {
    "Legionnaire One Vessel": "legionnaireonevessel.csv",
    "Legionnaire One Vessel - Enhanced": "legionnaire-enhanced.csv",
    "Legionnaire–Flanders": "ferry_schedule.csv"
}

# Dropdown for schedule selection
schedule_choice = st.selectbox("Select a schedule:", list(SCHEDULES.keys()))

# Load the chosen CSV
schedule_file = SCHEDULES[schedule_choice]
try:
    schedule_df = pd.read_csv(schedule_file)
    st.write(f"✅ Current schedule loaded: **{schedule_choice}**")
except FileNotFoundError:
    st.error(f"CSV file '{schedule_file}' not found.")
    st.stop()

def fetch_weather(location, date_str):
    """Fetch hourly forecast data from Visual Crossing for the specified date."""
    url = f"{BASE_URL}/{location}/{date_str}?unitGroup=metric&key={API_KEY}&include=hours"
    response = requests.get(url)
    if response.status_code == 200:
        return response.json()
    else:
        st.error(f"Failed to fetch weather data: {response.status_code}")
        return None

def round_schedule_time(schedule_time):
    """Round schedule time to the nearest hour for weather matching."""
    try:
        schedule_dt = datetime.strptime(schedule_time, "%I:%M %p")
    except ValueError:
        return schedule_time  # Return as-is for non-standard times
    if schedule_dt.minute >= 30:
        rounded_dt = schedule_dt + timedelta(minutes=(60 - schedule_dt.minute))
    else:
        rounded_dt = schedule_dt - timedelta(minutes=schedule_dt.minute)
    return rounded_dt.strftime("%I:%M %p")

def get_cardinal_direction(degrees):
    """Convert degrees to cardinal directions."""
    directions = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
    idx = round(degrees / 22.5) % 16
    return directions[idx]

# Define icons for wind levels
WIND_ICONS = {
    "strong": "💨",          # Strong wind
    "very_strong": "💨⚠️"   # Very strong wind
}



def display_wind_message(weather_data, day_label):
    """Display wind gust message for the selected day between 5 AM and 11 PM."""
    # Filter hours between 5 AM and 11 PM
    relevant_hours = [
        hour for hour in weather_data["days"][0]["hours"]
        if 5 <= datetime.strptime(hour["datetime"], "%H:%M:%S").hour <= 23
    ]
    
    # Icons for wind intensity
    WIND_ICONS = {
        "strong": "💨",          # Strong wind
        "very_strong": "💨⚠️"   # Very strong wind
    }
    
    if relevant_hours:
        max_gust = max(relevant_hours, key=lambda x: x.get("windgust", 0))
        gust_speed = max_gust.get("windgust", 0)
        gust_time = datetime.strptime(max_gust["datetime"], "%H:%M:%S").strftime("%I:%M %p")
        
        if gust_speed >= 80:
            st.warning(f"{day_label}: {WIND_ICONS['very_strong']} WARNING: Very strong winds forecast. Gusts: {gust_speed} km/h at {gust_time}.")
        elif 50 <= gust_speed < 80:
            st.info(f"{day_label}: {WIND_ICONS['strong']} Strong winds forecast. Gusts: {gust_speed} km/h at {gust_time}.")
        elif 30 <= gust_speed < 50:
            st.info(f"{day_label}: Moderate winds forecast. Gusts: {gust_speed} km/h at {gust_time}.")
    else:
        st.info(f"{day_label}: No significant wind data available between 5 AM and 11 PM.")



# Set Newfoundland timezone
newfoundland_tz = pytz.timezone("America/St_Johns")

# Current date and time in Newfoundland timezone
current_datetime = datetime.now(newfoundland_tz)
st.write(f"**Current Date and Time:** {current_datetime.strftime('%A, %b %d, %Y %I:%M %p')}")

# Add About and Links section to the sidebar
st.sidebar.title("About")
st.sidebar.info(
    """
    **This weather data is collected from Visual Crossing ([visualcrossing.com](https://www.visualcrossing.com)) and for wave data ([open-meteo.com](https://www.open-meteo.com))** 
    to provide weather forecasts for each ferry departure on the 5km Bell Island - Portugal Cove route near St. John's, Newfoundland and Labrador, Canada. 

    Wind gusts are shown in parentheses.
    Wave data is gathered from location in the center of the tickle between both docks.
    
    Wave height is shown in meters (m) 
    - Normal: < 1.0 m
    - Caution: 1.0–1.5 m
    - Rough: 1.5–2.0 m
    - Severe: ≥ 2.0 m

    Wave period means seconds (s) between waves. 
    The shorter the period between waves, the choppier the water will be (depending on wave height and wind). 
   
    Select a Day and Location
    and the weather data will update for each scheduled departure. The app contains weather for 7 days.
    
    **Disclaimer:**
    - Weather data is rounded to the nearest hour and may not be precise or up-to-the-minute. Wave data is model-based.
    - This is a general guide. Please check the marine forecast below and the Gov NL ferry schedule for official updates or changes.
    
    **This is a personal project.** It may contain errors. I may develop it further for accuracy, readability, etc.
    """
)

# Add Useful Links to the sidebar
st.sidebar.title("Useful Links")
st.sidebar.markdown("[Marine Forecast - EastCoast](https://511nl.ca/map#MarineWeather-143)")
st.sidebar.markdown("[511NL - Ferry Updates](https://511nl.ca/list/ferryterminalsforlist) Info about delays and cancellations")
st.sidebar.markdown("[GovNL Official Bell Island - Portugal Cove Schedules](https://www.gov.nl.ca/ti/ferryservices/schedules/a-bipc/)")
st.sidebar.markdown("[Bell Island Ferry Facebook Group](https://www.facebook.com/groups/232199710220394)")
st.sidebar.markdown("[NTV Live Webcam - Bell Island](https://c.streamhoster.com/embed/media/Wwsd4L/iNAKKlds0Mh/Jupx5hscErZ_5) View lineup")
st.sidebar.markdown("[Ferry map tracking](https://www.marinetraffic.com/en/ais/home/centerx:-52.901/centery:47.624/zoom:13)")

# Dropdown for day selection
days = [(current_datetime + timedelta(days=i)).strftime("%A, %b %d") for i in range(7)]
selected_day = st.selectbox("Select a day:", days)
selected_day_name = (current_datetime + timedelta(days=days.index(selected_day))).strftime("%A")
selected_date = (current_datetime + timedelta(days=days.index(selected_day))).strftime("%Y-%m-%d")

# Dropdown to select location
selected_dock = st.selectbox("Select Ferry Dock", LOCATIONS.keys())

if selected_dock:
    # Filter the schedule for the selected dock and day
    # Map day ranges to corresponding days
    def is_day_in_range(day_field, selected_day):
        if day_field == "Monday to Friday":
            return selected_day in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        return day_field == selected_day  # Match exact days (e.g., "Saturday", "Sunday")

# Filter the schedule for the selected dock and day
    filtered_schedule = schedule_df[
        (schedule_df["Location"] == selected_dock) & 
        (schedule_df["Day"].apply(lambda x: is_day_in_range(x, selected_day_name)))
]


if filtered_schedule.empty:
    st.warning("No ferry schedules found for the selected location and day.")
else:
    weather_data = fetch_weather(LOCATIONS[selected_dock], selected_date)

    if weather_data:
        st.header(f"Unofficial Ferry Schedule for {selected_day} at {selected_dock}, NL")
        display_wind_message(weather_data, selected_day)

        # --- Fetch waves once (tickle midpoint) ---
        wave_lookup = {}
        try:
            mid_lat = TICKLE_MIDPOINT["lat"]
            mid_lon = TICKLE_MIDPOINT["lon"]
            wave_data = fetch_wave_data(mid_lat, mid_lon, selected_date)
            wave_lookup = build_wave_lookup(wave_data)
        except Exception as e:
            st.warning(f"Waves unavailable: {type(e).__name__}: {e}")
            wave_lookup = {}

        # --- Build VC hour lookup keyed by '01:00 PM' ---
        vc_hour_lookup = {}
        for hour in weather_data["days"][0]["hours"]:
            key = datetime.strptime(hour["datetime"], "%H:%M:%S").strftime("%I:%M %p")
            vc_hour_lookup[key] = hour

        rows = []

        for _, row in filtered_schedule.iterrows():
            original_time = row["Time"]
            rounded_time = round_schedule_time(original_time)

            vc_hour = vc_hour_lookup.get(rounded_time)
            if not vc_hour:
                continue

            temp = vc_hour.get("temp")
            icon = wx_icon(vc_hour.get("conditions", ""))

            wx_txt = "—"
            if temp is not None:
                wx_txt = f"{int(round(temp))}°{icon}"

            wdir = get_cardinal_direction(vc_hour.get("winddir", 0) or 0)
            wspd = vc_hour.get("windspeed")
            wgst = vc_hour.get("windgust")

            wind_txt = "—"
            if wspd is not None:
                wind_txt = f"{wdir} {int(round(wspd))}"
                if wgst is not None:
                    wind_txt += f" ({int(round(wgst))})"

            wave = wave_lookup.get(rounded_time)
            waves_txt = "—"
            if wave and wave.get("wave_height") is not None:
                wh = wave["wave_height"]
                wp = wave.get("wave_period")
                waves_txt = f"{wh:.1f}m·{wp:.0f}s" if wp is not None else f"{wh:.1f}m"

            rows.append({
                "Time": original_time,
                "Ferry": ferry_short(row.get("Ferry", "")),
                "Wx": wx_txt,
                "Wind (km/h)": wind_txt,
                "Wave": waves_txt,
            })

        df = pd.DataFrame(rows)
        st.table(df)
        
st.write('"Leg" = MV Legionnaire; "BH" = MV Beaumont-Hamel; "F" = MV Flanders; "Kam" = MV Kamutik W')
st.write('"M" means maintenance period for listed vessel (not a scheduled trip)')
st.write("Wind = dir · avg (gust), km/h")
st.write("Wave = height · period")

st.image('bi-pc-compass.jpg')






































