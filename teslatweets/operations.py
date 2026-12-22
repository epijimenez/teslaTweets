import os
import time
import csv
from datetime import datetime
from teslatweets.userdata import UserAccount
from teslatweets.fleet import FleetError
from xdk.posts.models import CreateRequest
from geopy.exc import GeopyError
import logging

"""
GLOBAL VARIABLES
"""
LOG_PATH = os.getenv('HOME') + '/logs'
LOG_FILE = LOG_PATH + '/TeslaLog.csv'

YEAR_DAY = 0  # time.localtime().tm_yday
UserAccount = UserAccount()

# Fleet API bills per request, so vehicle data is fetched once per run and shared by every check.
_VEHICLE_DATA = None


def wakeup_car():
    """Wake the car once and cache its vehicle data for this run."""
    global _VEHICLE_DATA
    if UserAccount.tesla is None:
        write_log('error', "Unable to contact Tesla car (see earlier error).")
        return False
    client, vehicle_tag = UserAccount.tesla
    try:
        if not client.wake_up(vehicle_tag):
            write_log('error', f"Unable to wake {vehicle_tag}.")
            return False
        _VEHICLE_DATA = client.vehicle_data(vehicle_tag)
    except (FleetError, OSError) as e:
        write_log('error', f"Unable to contact {vehicle_tag}. Error: {e}")
        return False
    if _VEHICLE_DATA.get("in_service"):
        write_log('log', "Vehicle in service.")
        return False
    return True


def vehicle_data():
    if _VEHICLE_DATA is None:
        raise FleetError("No vehicle data for this run")
    return _VEHICLE_DATA


def monitor_odometer():
    write_log('log', "Checking odometer...")

    if read_log('milestone') is None:
        write_log('error', "No milestone in log. Recording current mileage")
        MILES_MILESTONE = 0
    else:
        MILES_MILESTONE = int(read_log('milestone'))

    try:
        odometer = int(vehicle_data()["vehicle_state"]["odometer"])
    except Exception as e:
        write_log('error', f"Unable to get odometer reading. Error: {e}")
        return False

    if odometer:
        odometer_r = int(round((odometer - 500), -3))
        write_log('log', f"Checked odometer: {odometer}")
        if MILES_MILESTONE == 0:
            write_log('milestone', str(odometer_r + 1000))
            return False
        if odometer >= MILES_MILESTONE:
            if tweet(f"Let's go! Today I passed {odometer_r:,} miles!"):
                write_log('milestone', str(odometer_r + 1000))
                return True
    return False


def monitor_charging():
    write_log('log', "Checking charging state...")

    if read_log('charge') is None:
        prev_charge_state = "Disconnected"
    else:
        prev_charge_state = str(read_log('charge'))

    try:
        current_charge_state = vehicle_data()["charge_state"]["charging_state"]
        miles = vehicle_data()["charge_state"]["ideal_battery_range"]
        percentage = vehicle_data()["charge_state"]["usable_battery_level"]
    except Exception as e:
        write_log('error', f"Unable to get charging state reading. Error: {e}")
        return False

    if current_charge_state:
        write_log('log', f"Checked charging status: {current_charge_state} | {percentage}%")
        if (current_charge_state == "Complete") and (prev_charge_state != "Complete") and (percentage >= 75):
            if tweet(f"Charged up to {percentage}%! Ready to go with {miles:,} miles available."):
                write_log('charge', current_charge_state)
                return True
        elif (current_charge_state == "Charging") and (prev_charge_state != "Charging"):
            if tweet(f"Currently charging my battery... Charged to {percentage}%."):
                write_log('charge', current_charge_state)
                return True
        elif (current_charge_state != "Complete") and (current_charge_state != "Charging") and (
                prev_charge_state != "Disconnected"):
            write_log('charge', current_charge_state)
    return False


def monitor_temp():
    global YEAR_DAY

    try:
        outside_temp_c = vehicle_data()["climate_state"]["outside_temp"]
    except Exception as e:
        write_log('error', f"Unable to get temperature reading. Error: {e}")
        return False

    if outside_temp_c is not None:
        outside_temp_f = (((outside_temp_c * 9) / 5) + 32)

        write_log('log', f"[X] Checked temperature: {outside_temp_c}C")

        if (outside_temp_f < 40) and (YEAR_DAY != int(time.strftime("%j"))):
            if tweet(f"It's really cold... It's currently {int(outside_temp_f)}F / {int(outside_temp_c)}C. "
                     f"Bring a jacket."):
                YEAR_DAY = int(time.strftime("%j"))
                return True
        elif (outside_temp_f < 60) and (YEAR_DAY != int(time.strftime("%j"))):
            if tweet(f"Baby is cold outside... It's currently {int(outside_temp_f)}F / {int(outside_temp_c)}C. "
                     f"Stay warm."):
                YEAR_DAY = int(time.strftime("%j"))
                return True
        elif (outside_temp_f > 100) and (YEAR_DAY != int(time.strftime("%j"))):
            if tweet(f"Wow, calm down there sun! It's currently {int(outside_temp_f)}F / {int(outside_temp_c)}C. "
                     f"Drink water."):
                YEAR_DAY = int(time.strftime("%j"))
                return True
        elif (outside_temp_f > 90) and (YEAR_DAY != int(time.strftime("%j"))):
            if tweet(f"It's getting hot in here... It's currently {int(outside_temp_f)}F / {int(outside_temp_c)}C."):
                YEAR_DAY = int(time.strftime("%j"))
                return True

    return False


# Added maintenance changes to the manual for TeslaSoftware Version 2019.36.1
def monitor_maintenance():
    write_log('log', "Checking maintenance...")
    maintenance_schedule = {'tire_rotation': 6250, 'brake_fluid': 20000, 'battery_coolant': 50000,
                            'ac_desiccant': 75000}

    try:
        odometer = int(vehicle_data()["vehicle_state"]["odometer"])
    except Exception as e:
        write_log('error', f"Unable to get odometer for maintenance. Error: {e}")
        return False

    if read_log('maintenance_tr') is None:
        write_log('error', "No tire maintenance in log. Starting new.")
        write_log('maintenance_tr', 0)
        last_tire_rotation = 0
    else:
        last_tire_rotation = int(read_log('maintenance_tr'))

    if read_log('maintenance_bf') is None:
        write_log('error', "No brake fluid maintenance in log. Starting new.")
        write_log('maintenance_bf', 0)
        last_brake_fluid = 0
    else:
        last_brake_fluid = int(read_log('maintenance_bf'))

    if read_log('maintenance_bc') is None:
        write_log('error', "No battery coolant maintenance in log. Starting new.")
        write_log('maintenance_bc', 0)
        last_battery_coolant = 0
    else:
        last_battery_coolant = int(read_log('maintenance_bc'))

    if read_log('maintenance_ac') is None:
        write_log('error', "No AC Desiccant Bag in log. Starting new.")
        write_log('maintenance_ac', 0)
        last_ac_desiccant = 0
    else:
        last_ac_desiccant = int(read_log('maintenance_ac'))

    last_tire_rotation_delta = odometer - last_tire_rotation
    last_brake_fluid_delta = odometer - last_brake_fluid
    last_battery_coolant_delta = odometer - last_battery_coolant
    last_ac_desiccant_delta = odometer - last_ac_desiccant

    tweet_sent = False
    logChecks = ""

    if odometer:
        if last_tire_rotation_delta >= maintenance_schedule['tire_rotation']:
            write_log('maintenance_tr', odometer)
            logChecks += "[X]TireRotation "
            if tweet(
                    f"Hey {UserAccount.twitter_extras_ping_account} ! Time to do tire rotation! {int(last_tire_rotation_delta):,} miles "
                    f"have already passed since last service."):
                tweet_sent = True
        else:
            logChecks += "[ ]TireRotation "
        if last_brake_fluid_delta >= maintenance_schedule['brake_fluid']:
            write_log('maintenance_bf', odometer)
            logChecks += "[X]BrakeFluid "
            if tweet(f"Hey {UserAccount.twitter_extras_ping_account} ! Time to check that brakes (pads and fluid)! "
                     f"Also, change the air filter! {int(last_brake_fluid_delta):,} miles have "
                     "already passed."):
                tweet_sent = True
        else:
            logChecks += "[ ]BrakeFluid "
        if last_battery_coolant_delta >= maintenance_schedule['battery_coolant']:
            write_log('maintenance_bc', odometer)
            logChecks += "[X]BatteryCoolant "
            if tweet(f"WOW! {UserAccount.twitter_extras_ping_account} time to check the battery coolant!! "
                     f"{int(last_battery_coolant_delta):,} miles have already passed since last service."):
                tweet_sent = True
        else:
            logChecks += "[ ]BatteryCoolant "
        if last_ac_desiccant_delta >= maintenance_schedule['ac_desiccant']:
            write_log('maintenance_ac', odometer)
            logChecks += "[X]ACDesiccantBag "
            if tweet(f"Hey! {UserAccount.twitter_extras_ping_account} time to replace A/C desiccant bag!! "
                     f"{int(last_ac_desiccant_delta):,} miles have already passed since last service."):
                tweet_sent = True
        else:
            logChecks += "[ ]ACDesiccantBag "
        write_log('log', f"Maintenance needed: {logChecks}")

    if tweet_sent:
        return True

    return False


def get_location():
    # drive_state only includes coordinates when location_data is requested (see fleet.VEHICLE_DATA_ENDPOINTS)
    drive_state = vehicle_data()["drive_state"]
    latitude = round(drive_state["latitude"], 4)
    longitude = round(drive_state["longitude"], 4)

    return latitude, longitude


def road_trip():
    try:
        g_latitude, g_longitude = get_location()
    except (FleetError, KeyError, TypeError) as e:
        write_log('error', f"Unable to get location. Error: {e}")
        return False
    try:
        # zoom=10 asks for city-level detail; language keeps names in English
        location = UserAccount.geocoder.reverse((g_latitude, g_longitude), zoom=10, language="en",
                                                addressdetails=True)
    except GeopyError as e:
        write_log('error', f"Unable to reverse geocode location. Error: {e}")
        return False
    if location is None:
        return False

    address = location.raw.get('address', {})
    geo_city = next((address[k] for k in ('city', 'town', 'village', 'hamlet', 'municipality', 'county')
                     if address.get(k)), None)
    # ISO3166-2-lvl4 looks like "US-CA"; use the short code when present, else the full state name
    iso_state = address.get('ISO3166-2-lvl4', '')
    geo_state = iso_state.split('-', 1)[1] if '-' in iso_state else address.get('state')
    if not geo_city or not geo_state:
        write_log('error', f"Incomplete address for location: {address}")
        return False

    if tweet(f"We on a road trip! I'm around {geo_city}, {geo_state}. Still on the road..."):
        return True
    return False


def tweet(message="Opps... No message to broadcast for now! Have a good day!"):
    # TODO: Bring back location. X API v2 only accepts a geo place_id (not raw coordinates);
    # For more info: https://stackoverflow.com/questions/75817366/how-to-post-a-tweet-with-geo-data-using-twitter-api-v2-0
    for x in range(1, 4):
        try:
            UserAccount.twitter.posts.create(CreateRequest(text=message))
            write_log('log', f"Tweet: {message}")
            return True
        except Exception as e:
            if 'duplicate' in str(e).lower():
                write_log('error', f"Twitter posting. Tries ({x}). Error: Duplicate Tweet")
                return False
            write_log('error', f"Twitter posting. Tries ({x}). Error: {e}")
            if x < 3:
                time.sleep(5 * x)
    return False


def read_log(lookup=None):
    validData = ['create', 'milestone', 'maintenance_tr', 'maintenance_bf', 'maintenance_bc', 'maintenance_ac',
                 'charge', 'error', 'log']
    if lookup in validData:
        try:
            with open(LOG_FILE, 'r') as csv_file:
                for row in reversed(list(csv.reader(csv_file))):
                    if lookup in row:
                        return (row[-1])
        except IOError:
            # Create the file if it does not exist
            if not os.path.isfile(LOG_FILE):
                write_log('create')
            return False
    else:
        return False


def write_log(writeup=None, data=None):
    curr_date = datetime.now().strftime("%Y-%m-%d")
    curr_time = datetime.now().strftime("%H:%M:%S")

    validData = ['create', 'milestone', 'maintenance_tr', 'maintenance_bf', 'maintenance_bc', 'maintenance_ac',
                 'charge', 'error', 'log']
    if writeup in validData:
        try:
            if writeup == 'create':
                with open(LOG_FILE, 'a') as csv_file:
                    fieldnames = ['date', 'time', 'type', 'message']
                    writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
                    writer.writeheader()
                    return True
            else:
                # Create the file if it does not exists
                if not os.path.isfile(LOG_FILE):
                    write_log('create')
                with open(LOG_FILE, 'a') as csv_file:
                    fieldnames = ['date', 'time', 'type', 'message']
                    writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
                    writer.writerow({'date': curr_date, 'time': curr_time, 'type': writeup, 'message': data})
                    return True
        except Exception as e:
            print(f"error: {e}")
            return False
    else:
        return False


def teslatweets():
    os.makedirs(LOG_PATH, exist_ok=True)

    if not wakeup_car():
        write_log('log', "Finished! Car unavailable, skipped checks.")
        return

    logTweets = ""

    if monitor_odometer():
        logTweets += "[X]odometer "
    else:
        logTweets += "[ ]odometer "

    if monitor_charging():
        logTweets += "[X]charging "
    else:
        logTweets += "[ ]charging "

    if monitor_maintenance():
        logTweets += "[X]maintenance "
    else:
        logTweets += "[ ]maintenance "

    # Add timeframe (start date, end date) of Road Trip to tweet out road trip information
    # if int(time.strftime("%j")) == 240 or int(time.strftime("%j")) == 241:
    # 	if road_trip():
    # 		logTweets += "[X]roadtrip "
    # 	else:
    # 		logTweets += "[ ]roadtrip "

    write_log('log', f"Finished! Tweets: {logTweets}")
