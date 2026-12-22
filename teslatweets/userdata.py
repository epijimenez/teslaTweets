import sys
import os
import json
import logging
import time

import googlemaps
from xdk import Client
from xdk.oauth1_auth import OAuth1

from teslatweets import fleet

home_dir = os.getenv('HOME')
dir_teslatweet_userdata = f"{home_dir}/.teslatweet-data"

# X config keys renamed in 3.0 to match the developer portal's OAuth 1.0a labels
TWITTER_LEGACY_KEYS = {
    "TWITTER_APP_KEY": "TWITTER_CONSUMER_KEY",
    "TWITTER_APP_SECRET": "TWITTER_CONSUMER_SECRET",
    "TWITTER_OAUTH_TOKEN": "TWITTER_ACCESS_TOKEN",
    "TWITTER_OAUTH_TOKEN_SECRET": "TWITTER_ACCESS_TOKEN_SECRET",
}

TESLA_REQUIRED_KEYS = ("TESLA_CLIENT_ID", "TESLA_REGION", "TESLA_REFRESH_TOKEN", "TESLA_USER_CAR")


def _yes(prompt):
    return input(prompt).strip().lower().startswith("y")


def _save_userdata(data):
    with open(dir_teslatweet_userdata, "w") as outfile:
        outfile.write(json.dumps(data, indent=4))
    os.chmod(dir_teslatweet_userdata, 0o600)  # file holds API secrets and tokens


def _setup_twitter():
    for _ in range(3):
        print("\nGathering X (Twitter) data...")
        print("From developer.x.com > your app > Keys & Tokens > OAuth 1.0a keys "
              "(Access Token must be 'Read and write').")
        data = {
            "TWITTER_CONSUMER_KEY": input("X Consumer Key: "),
            "TWITTER_CONSUMER_SECRET": input("X Consumer Secret: "),
            "TWITTER_ACCESS_TOKEN": input("X Access Token: "),
            "TWITTER_ACCESS_TOKEN_SECRET": input("X Access Token Secret: "),
            "TWITTER_HASHTAGS": "#TeslaTweets",
            "TWITTER_PERSONAL": input("X Username: ").strip(),
        }
        if not data["TWITTER_PERSONAL"].startswith("@"):
            data["TWITTER_PERSONAL"] = f"@{data['TWITTER_PERSONAL']}"

        print("\nVerify X data:")
        for key in ("TWITTER_CONSUMER_KEY", "TWITTER_CONSUMER_SECRET", "TWITTER_ACCESS_TOKEN",
                    "TWITTER_ACCESS_TOKEN_SECRET", "TWITTER_PERSONAL"):
            print(f"{key}: \t{data[key]}")
        if _yes("X data correct? (y/n): "):
            return data
    sys.exit("X data not confirmed. Run again to retry setup.")


def _setup_tesla():
    print("\nGathering Tesla Fleet API data...")
    print("From developer.tesla.com > your app > Credentials & APIs. The app's OAuth Grant Type must include "
          "authorization code, and partner registration must be done first (see README).")
    for _ in range(3):
        region = input(f"Tesla region ({'/'.join(fleet.REGION_BASE_URLS)}) [na]: ").strip().lower() or "na"
        client_id = input("Tesla Client ID: ").strip()
        client_secret = input("Tesla Client Secret (used once, not stored): ").strip()
        redirect_uri = input("Tesla Allowed Redirect URI (one listed under Client Details): ").strip()
        car = input("Tesla Car's Name: ")

        print("\nVerify Tesla data:")
        print(f"TESLA_REGION: \t{region}")
        print(f"TESLA_CLIENT_ID: \t{client_id}")
        print(f"TESLA_REDIRECT_URI: \t{redirect_uri}")
        print(f"TESLA_USER_CAR: \t{car}")
        if not _yes("Tesla data correct? (y/n): "):
            continue
        try:
            fleet.base_url_for(region)
            tokens = fleet.authorize_interactively(client_id, client_secret, redirect_uri, region)
        except fleet.FleetError as e:
            print(f"Tesla authorization failed: {e}")
            continue
        return {
            "TESLA_REGION": region,
            "TESLA_CLIENT_ID": client_id,
            "TESLA_USER_CAR": car,
            "TESLA_REFRESH_TOKEN": tokens["refresh_token"],
            "TESLA_ACCESS_TOKEN": tokens["access_token"],
            "TESLA_ACCESS_TOKEN_EXPIRES": time.time() + int(tokens.get("expires_in", 0)) - 60,
        }
    sys.exit("Tesla data not confirmed. Run again to retry setup.")


def _setup_google():
    for _ in range(3):
        print("\nGathering Google data...")
        key = input("Google API Key (optional, press Enter to skip): ").strip()
        if len(key) < 10:
            return {"GOOGLE_API_KEY": "GOOGLE_API_KEY"}
        print("\nVerify Google data:")
        print(f"GOOGLE_API_KEY: \t{key}")
        if _yes("Google data correct? (y/n): "):
            return {"GOOGLE_API_KEY": key}
    return {"GOOGLE_API_KEY": "GOOGLE_API_KEY"}


# checking if the user data file is available
if os.path.isfile(dir_teslatweet_userdata):
    with open(dir_teslatweet_userdata, 'r') as openfile:
        json_object = json.load(openfile)

    if any(old in json_object for old in TWITTER_LEGACY_KEYS):
        for old, new in TWITTER_LEGACY_KEYS.items():
            if old in json_object:
                json_object.setdefault(new, json_object.pop(old))
        _save_userdata(json_object)
        logging.warning(f"Renamed X keys in {dir_teslatweet_userdata} to match the developer portal.")

    if json_object.get("TWITTER_CONSUMER_KEY") in ("TWITTER_CONSUMER_KEY", "TWITTER_APP_KEY"):
        raise Exception(f"User data has default values. Please update {dir_teslatweet_userdata}")

    # Migrate user data from the legacy Owner API (TeslaPy) setup: those refresh tokens were issued
    # to Tesla's own app and don't work with Fleet API, so Tesla must be re-authorized.
    if any(not json_object.get(k) for k in TESLA_REQUIRED_KEYS):
        if "TESLA_USER_EMAIL" in json_object:
            logging.warning("Tesla settings are from the legacy Owner API and must be updated for the Fleet API.")
        else:
            logging.warning("Tesla isn't authorized yet (no refresh token), so the Tesla login is needed.")
        if not _yes("\nRun Tesla Fleet API setup now? (y/n): "):
            sys.exit()
        json_object.pop("TESLA_USER_EMAIL", None)
        json_object.update(_setup_tesla())
        _save_userdata(json_object)
        print(f"\nUser data updated at {dir_teslatweet_userdata}.")
else:
    # creating the user data file so the user can add their data
    logging.warning(f"Need to configure user data in {dir_teslatweet_userdata}")
    print("> Get X (Twitter) data from: https://developer.x.com")
    print("> Get Tesla data from: https://developer.tesla.com (Fleet API app)")
    print("> Get Google data from (optional): https://console.cloud.google.com")

    if not _yes("\nRun first time boot setup now? (y/n): "):
        sys.exit()

    print("Running first time boot to gather user data")
    json_object = {}
    json_object.update(_setup_twitter())
    json_object.update(_setup_tesla())
    json_object.update(_setup_google())
    _save_userdata(json_object)
    print(f"\nUser data file created at {dir_teslatweet_userdata}. Please run again.")
    sys.exit()

TWITTER_CONSUMER_KEY = json_object["TWITTER_CONSUMER_KEY"]
TWITTER_CONSUMER_SECRET = json_object["TWITTER_CONSUMER_SECRET"]
TWITTER_ACCESS_TOKEN = json_object["TWITTER_ACCESS_TOKEN"]
TWITTER_ACCESS_TOKEN_SECRET = json_object["TWITTER_ACCESS_TOKEN_SECRET"]
TWITTER_HASHTAGS = json_object["TWITTER_HASHTAGS"]
TWITTER_PERSONAL = json_object["TWITTER_PERSONAL"]
TESLA_USER_CAR = json_object["TESLA_USER_CAR"]
GOOGLE_API_KEY = json_object.get("GOOGLE_API_KEY", "GOOGLE_API_KEY")


def _persist_tesla_tokens(refresh_token, access_token, expires_at):
    """Tesla refresh tokens are single-use; write the rotated one back so the next run can authenticate."""
    json_object["TESLA_REFRESH_TOKEN"] = refresh_token
    json_object["TESLA_ACCESS_TOKEN"] = access_token
    json_object["TESLA_ACCESS_TOKEN_EXPIRES"] = expires_at
    _save_userdata(json_object)


class UserAccount:
    def __init__(self):
        self._twitter = None
        self._tesla = None
        self._google = None
        self._twitter_extras_hashtags = None
        self._twitter_extras_ping_account = None

    @property
    def twitter(self):
        """
        Set up your X account (https://developer.x.com)
        :return:
        """
        if self._twitter is None:
            try:
                oauth1 = OAuth1(
                    api_key=TWITTER_CONSUMER_KEY,
                    api_secret=TWITTER_CONSUMER_SECRET,
                    access_token=TWITTER_ACCESS_TOKEN,
                    access_token_secret=TWITTER_ACCESS_TOKEN_SECRET,
                    callback="http://localhost"
                )

                self._twitter = Client(auth=oauth1)
            except Exception as e:
                logging.error(f"Unable to setup Twitter account [{e}]")
                sys.exit()

        return self._twitter

    @property
    def twitter_extras_ping_account(self):
        if self._twitter_extras_ping_account is None:
            self._twitter_extras_ping_account = TWITTER_PERSONAL
        return self._twitter_extras_ping_account

    @property
    def twitter_extras_hashtags(self):
        if self._twitter_extras_hashtags is None:
            self._twitter_extras_hashtags = TWITTER_HASHTAGS
        return self._twitter_extras_hashtags

    @property
    def tesla(self):
        """
        Tesla Fleet API client bound to the configured car.
        :return: (FleetClient, vehicle_tag) or None if the car can't be found
        """
        if self._tesla is None:
            client = fleet.FleetClient(
                client_id=json_object["TESLA_CLIENT_ID"],
                refresh_token=json_object["TESLA_REFRESH_TOKEN"],
                region=json_object["TESLA_REGION"],
                access_token=json_object.get("TESLA_ACCESS_TOKEN"),
                access_token_expires=json_object.get("TESLA_ACCESS_TOKEN_EXPIRES", 0),
                on_tokens_updated=_persist_tesla_tokens,
            )
            try:
                vehicle = client.find_vehicle(TESLA_USER_CAR)
            except (fleet.FleetError, OSError) as e:
                logging.error(f"Unable to setup Tesla account [{e}]")
                return None
            if vehicle is None:
                logging.error(f"Unable to find to Tesla car [{TESLA_USER_CAR}]")
                return None
            self._tesla = (client, vehicle.get("vin") or vehicle["id"])
        return self._tesla

    @property
    def google(self):
        """
        Set up your Google account (https://console.cloud.google.com)
        :return:
        """
        if self._google is None:
            if GOOGLE_API_KEY == "GOOGLE_API_KEY":
                logging.error(f"No Google Account provided in {dir_teslatweet_userdata}")
                return None
            try:
                self._google = googlemaps.Client(key=GOOGLE_API_KEY)
            except Exception as e:
                logging.error(f"Unable to setup Google account [{e}]")
                self._google = None

        return self._google
